import json
import re

import pytest

from shorts_agent import doctor, llm, settings
from shorts_agent.config import REPO, is_placeholder

# every key of the .env.example the project ships with
USED_KEYS = ["GEMINI_API_KEY", "PROVIDER_GROQ_KEY", "PROVIDER_GROQ2_KEY", "PROVIDER_OPENROUTER_KEY",
             "PROVIDER_CLOUDFLARE_KEY", "TAVILY_API_KEY", "SMTP_APP_PASSWORD"]
ENV_VARS = USED_KEYS + ["PROVIDER_GROQ_URL", "PROVIDER_GROQ2_URL", "PROVIDER_OPENROUTER_URL", "PROVIDER_CLOUDFLARE_URL", "GEMINI_MODEL"] + \
           [f"GEMINI_MODEL_{c}" for c in settings.CHAINS]


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ENV_VARS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(settings, "ENV", tmp_path / ".env")
    monkeypatch.setattr(llm, "_client", None)
    return tmp_path / ".env"


def fields():
    return {f["key"]: f for f in settings.read()["fields"]}


def test_every_key_the_program_uses_is_in_the_settings(env):
    f = fields()
    for k in USED_KEYS:
        assert k in f and f[k]["kind"] == "secret", k
    assert all(f[k]["group"] == "keys" for k in USED_KEYS if k != "SMTP_APP_PASSWORD") and f["SMTP_APP_PASSWORD"]["group"] == "email"
    assert f["CLOUDFLARE_ACCOUNT_ID"]["group"] == "keys" and all(f[k]["test"] for k in USED_KEYS if k != "SMTP_APP_PASSWORD")


def test_a_provider_added_to_env_example_must_get_a_settings_field():
    example = REPO / ".env.example"
    if not example.exists():
        pytest.skip("no .env.example in this folder")
    keys = {m.group(1) for m in re.finditer(r"^(PROVIDER_[A-Z0-9]+_KEY|TAVILY_API_KEY|GEMINI_API_KEY)=", example.read_text(encoding="utf-8"), re.M)}
    assert keys <= {f["key"] for f in settings.read()["fields"]}, keys - {f["key"] for f in settings.read()["fields"]}


def test_the_text_of_env_example_is_not_a_key(env, monkeypatch):
    for v in ("", "add_your_key_here", "add_password", "YOUR_ACCOUNT", "https://x/accounts/YOUR_ACCOUNT/ai/v1", "https://api.cloudflare.com/client/v4/accounts/account/ai/v1"):
        assert is_placeholder(v)
    assert not is_placeholder("gsk_abc123")
    monkeypatch.setenv("PROVIDER_GROQ_KEY", "add_your_key_here")
    monkeypatch.setenv("PROVIDER_CLOUDFLARE_URL", "https://api.cloudflare.com/client/v4/accounts/account/ai/v1")     # as in .env.example
    f = fields()
    assert f["PROVIDER_GROQ_KEY"]["set"] is False and f["CLOUDFLARE_ACCOUNT_ID"]["value"] == ""
    assert doctor.provider_ready("groq:openai/gpt-oss-20b")[0] is False


def test_saving_a_key_also_saves_the_standard_url_and_never_shows_the_key(env, monkeypatch):
    assert settings.update({"PROVIDER_GROQ_KEY": "gsk_secret", "PROVIDER_OPENROUTER_KEY": "sk-or-1", "TAVILY_API_KEY": "tvly-1"}) == []
    text = env.read_text(encoding="utf-8")
    assert "PROVIDER_GROQ_KEY=gsk_secret" in text and "PROVIDER_GROQ_URL=https://api.groq.com/openai/v1" in text
    assert "PROVIDER_OPENROUTER_URL=https://openrouter.ai/api/v1" in text and "TAVILY_API_KEY=tvly-1" in text and "PROVIDER_CLOUDFLARE" not in text
    f = fields()
    assert f["PROVIDER_GROQ_KEY"]["set"] and f["PROVIDER_GROQ_KEY"]["value"] == "" and "gsk_secret" not in json.dumps(settings.read())
    assert doctor.provider_ready("groq:openai/gpt-oss-20b")[0] is True


def test_a_url_you_set_yourself_is_not_replaced(env, monkeypatch):
    monkeypatch.setenv("PROVIDER_GROQ_URL", "https://my-proxy.example/v1")
    settings.update({"PROVIDER_GROQ_KEY": "gsk_x"})
    assert "PROVIDER_GROQ_URL" not in env.read_text(encoding="utf-8")                  # nothing to add: the URL is already there
    assert settings.os.environ["PROVIDER_GROQ_URL"] == "https://my-proxy.example/v1"


def test_the_cloudflare_account_id_becomes_the_url_and_is_not_an_env_key(env):
    acc = "a" * 32
    assert settings.update({"PROVIDER_CLOUDFLARE_KEY": "cf-token", "CLOUDFLARE_ACCOUNT_ID": acc}) == []
    text = env.read_text(encoding="utf-8")
    assert f"PROVIDER_CLOUDFLARE_URL=https://api.cloudflare.com/client/v4/accounts/{acc}/ai/v1" in text and "CLOUDFLARE_ACCOUNT_ID" not in text
    assert fields()["CLOUDFLARE_ACCOUNT_ID"]["value"] == acc
    assert settings.update({"CLOUDFLARE_ACCOUNT_ID": "bad id!"})[0].startswith("CLOUDFLARE_ACCOUNT_ID")


def test_an_empty_secret_keeps_the_saved_key(env, monkeypatch):
    settings.update({"TAVILY_API_KEY": "tvly-1"})
    settings.update({"TAVILY_API_KEY": ""})
    assert "TAVILY_API_KEY=tvly-1" in env.read_text(encoding="utf-8") and settings.os.environ["TAVILY_API_KEY"] == "tvly-1"


def test_the_test_button_pings_a_model_of_that_provider(env, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "groq:openai/gpt-oss-120b,openrouter:some/free-model,gemini-3.5-flash-lite")
    pinged = []
    monkeypatch.setattr(llm, "ping", lambda spec: pinged.append(spec) or (True, "OK"))
    assert settings.test_key("openrouter") == (True, "openrouter:some/free-model: OK")
    assert settings.test_key("gemini")[0] and pinged == ["openrouter:some/free-model", "gemini-3.5-flash-lite"]
    ok, msg = settings.test_key("cloudflare")
    assert not ok and "no cloudflare model is in your model lists" in msg


def test_the_tavily_test(env, monkeypatch):
    assert settings.test_key("tavily") == (False, "not set")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-1")
    import httpx
    seen = {}

    def post(url, headers=None, json=None, timeout=None):
        seen["auth"] = headers["Authorization"]
        return httpx.Response(401, text="bad key")

    monkeypatch.setattr(httpx, "post", post)
    ok, msg = settings.test_key("tavily")
    assert not ok and "HTTP 401" in msg and seen["auth"] == "Bearer tvly-1"
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, json={"results": []}))
    assert settings.test_key("tavily") == (True, "works")


def test_a_provider_you_skipped_has_no_field_and_the_four_you_use_do(env):
    keys = set(fields())
    assert "PROVIDER_SAMBANOVA_KEY" not in keys
    assert {"PROVIDER_GROQ_KEY", "PROVIDER_GROQ2_KEY", "PROVIDER_OPENROUTER_KEY", "PROVIDER_CLOUDFLARE_KEY"} <= keys
