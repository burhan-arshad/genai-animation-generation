import base64
import json
import types as pytypes

import httpx
import pytest

from shorts_agent import gemini_voice as gv, llm

NAMES = ["GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4", "GEMINI_API_KEY_5", "DAILY_LIMITS", "RPM_LIMITS", "DEFAULT_DAILY_LIMIT", "DEFAULT_RPM_LIMIT"]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for n in NAMES:
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setitem(llm._rot, "n", 0)
    llm.reset_clients()


def test_every_key_that_is_set_is_used_once_and_the_text_of_env_example_is_not_a_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key-a")
    monkeypatch.setenv("GEMINI_API_KEY_2", "add_your_key_here")
    monkeypatch.setenv("GEMINI_API_KEY_3", "key-c")
    monkeypatch.setenv("GEMINI_API_KEY_4", "key-a")
    assert llm.gemini_keys() == ["key-a", "key-c"]
    assert [llm.rotated_keys() for _ in range(3)] == [["key-a", "key-c"], ["key-c", "key-a"], ["key-a", "key-c"]]
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GEMINI_API_KEY_3")
    monkeypatch.delenv("GEMINI_API_KEY_4")
    assert llm.rotated_keys() == []


def test_the_free_limits_of_all_the_keys_add_up_but_only_for_gemini_models(monkeypatch):
    monkeypatch.setenv("DEFAULT_DAILY_LIMIT", "20")
    monkeypatch.setenv("DEFAULT_RPM_LIMIT", "3")
    monkeypatch.setenv("GEMINI_API_KEY", "key-a")
    assert llm._daily_limit("gemini-2.5-flash-preview-tts") == 20
    monkeypatch.setenv("GEMINI_API_KEY_2", "key-b")
    monkeypatch.setenv("GEMINI_API_KEY_3", "key-c")
    assert llm._daily_limit("gemini-2.5-flash-preview-tts") == 60 and llm._rpm_limit("gemini-3.1-flash-tts-preview") == 9
    assert llm._daily_limit("groq:openai/gpt-oss-20b") == 20 and llm._rpm_limit("groq:openai/gpt-oss-20b") == 3


def audio():
    pcm = b"\x00\x01" * 2400
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(pcm).decode(), "mimeType": "audio/L16;codec=pcm;rate=24000"}}]}}]})


def test_a_key_that_is_out_of_quota_hands_the_voice_call_to_the_next(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key-a")
    monkeypatch.setenv("GEMINI_API_KEY_2", "key-b")
    tried = []

    def post(url, headers=None, json=None, timeout=None):
        tried.append(headers["x-goog-api-key"])
        return httpx.Response(429, text="quota") if headers["x-goog-api-key"] == "key-a" else audio()

    monkeypatch.setattr(gv.httpx, "post", post)
    assert len(gv.tts_call("gemini-2.5-flash-preview-tts", "Say hi", "Puck")) == 4800 and tried == ["key-a", "key-b"]
    tried.clear()
    assert len(gv.tts_call("gemini-2.5-flash-preview-tts", "Say hi", "Puck")) == 4800 and tried == ["key-b"]        # the next call starts with the next key


def test_when_every_key_is_out_of_quota_the_error_is_raised_and_other_errors_do_not_try_the_next_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key-a")
    monkeypatch.setenv("GEMINI_API_KEY_2", "key-b")
    monkeypatch.setattr(gv.httpx, "post", lambda *a, **k: httpx.Response(429, text="quota"))
    with pytest.raises(llm.ProviderError) as e:
        gv.tts_call("m", "x", "Puck")
    assert e.value.status == 429 if hasattr(e.value, "status") else True
    tried = []
    monkeypatch.setattr(gv.httpx, "post", lambda url, headers=None, **k: tried.append(headers["x-goog-api-key"]) or httpx.Response(400, text="bad"))
    llm._rot["n"] = 0
    with pytest.raises(llm.ProviderError):
        gv.tts_call("m", "x", "Puck")
    assert len(tried) == 1


def test_the_text_model_also_falls_back_to_the_next_key(monkeypatch):
    from google import genai
    monkeypatch.setenv("GEMINI_API_KEY", "key-a")
    monkeypatch.setenv("GEMINI_API_KEY_2", "key-b")
    used = []

    class Err(Exception):
        code = 429

    class Client:
        def __init__(self, api_key=None, http_options=None):
            self.key = api_key
            self.models = self

        def generate_content(self, model=None, contents=None, config=None):
            used.append(self.key)
            if self.key == "key-a":
                raise Err("RESOURCE_EXHAUSTED")
            return pytypes.SimpleNamespace(text="hello", usage_metadata=pytypes.SimpleNamespace(prompt_token_count=3, candidates_token_count=2),
                                           candidates=[pytypes.SimpleNamespace(finish_reason="STOP")])

    monkeypatch.setattr(genai, "Client", Client)
    req = {"grounded": False, "schema": None, "system": "s", "temperature": 0.1, "max_tokens": 50, "prompt": "hi", "images": []}
    assert llm._gemini("gemini-3.5-flash-lite", req)[0] == "hello" and used == ["key-a", "key-b"]
    used.clear()
    monkeypatch.setattr(Client, "generate_content", lambda self, **k: (_ for _ in ()).throw(ValueError("boom")))
    with pytest.raises(ValueError):                                                   # not a quota error: no switch
        llm._gemini("gemini-3.5-flash-lite", req)


def test_the_settings_page_has_more_gemini_keys():
    from shorts_agent import settings
    f = {x["key"]: x for x in settings.read()["fields"]}
    assert f["GEMINI_API_KEY_2"]["kind"] == "secret" and f["GEMINI_API_KEY_2"]["test"] == "gemini" and f["GEMINI_API_KEY_3"]["group"] == "keys"
    assert json.dumps(f["GEMINI_API_KEY_2"]).count("sk-") == 0
