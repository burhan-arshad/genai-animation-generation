import importlib.util
import json
import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from shorts_agent import api, director, gemini_voice as gv, lang, runner, translate, uploader
from shorts_agent.config import REPO
from tests.test_voice_hooks import fake_pcm

UR = ["اٹھارہ سو انہتر میں کنویں سے ایک دیو ملا.", "لیکن وہ ایک مذاق تھا، اور سب کچھ ایک بحث سے شروع ہوا."]
EN = ["In eighteen sixty-nine a giant was found in a well.", "But it was a joke, and it started with an argument."]


def script(tmp_path, lines=EN):
    (tmp_path / "data").mkdir(exist_ok=True)
    S = {"title": "The Stone Giant", "lines": [{"text": t} for t in lines], "sources": ["a", "b"],
         "hook": {"type": "x", "text": "A GIANT IN A WELL?", "end_type": "q", "candidates": [], "end_question": "WOULD YOU HAVE PAID?"}}
    (tmp_path / "script.json").write_text(json.dumps(S))
    return S


def fake_llm(answers):
    calls = []

    def gen(prompt, schema, system=None, temperature=0.8, task="script", images=None):
        calls.append(prompt)
        return answers[min(len(calls) - 1, len(answers) - 1)]
    return gen, calls


GOOD = translate.Translated(lines=UR, title="پتھر کا دیو", hook_text="کنویں میں دیو؟", end_question="کیا آپ پیسے دیتے؟")


def test_translate_keeps_the_english_and_is_plain_ascii(tmp_path, monkeypatch):
    original = script(tmp_path)
    gen, calls = fake_llm([GOOD])
    monkeypatch.setattr(translate, "generate_structured", gen)
    monkeypatch.setattr(translate.styles, "active", lambda: SimpleNamespace(caps_mode="auto"))
    assert translate.translate_project(tmp_path, "ur") is True
    raw = (tmp_path / "script.json").read_text()
    assert raw.isascii()                                                    # every reader works, whatever the Windows default encoding
    S = json.loads(raw)
    assert [l["text_en"] for l in S["lines"]] == EN and [l["text"] for l in S["lines"]] == [translate.clean(t) for t in UR]
    assert S["language"] == "ur" and S["title"] == "The Stone Giant" and S["title_local"] == "پتھر کا دیو"
    assert S["hook"]["text_en"] == "A GIANT IN A WELL?" and S["hook"]["text"] == "کنویں میں دیو?" and S["hook"]["end_question"] == "کیا آپ پیسے دیتے?"
    assert translate.translate_project(tmp_path, "ur") is False and len(calls) == 1       # a second call does nothing
    assert translate.restore_english(tmp_path) is True
    assert json.loads((tmp_path / "script.json").read_text()) == original and translate.restore_english(tmp_path) is False


def test_english_channel_never_translates(tmp_path, monkeypatch):
    script(tmp_path)
    gen, calls = fake_llm([GOOD])
    monkeypatch.setattr(translate, "generate_structured", gen)
    assert translate.translate_project(tmp_path, "en") is False and not calls


def test_a_translation_with_digits_or_latin_letters_is_asked_again(tmp_path, monkeypatch):
    script(tmp_path)
    bad = translate.Translated(lines=["سن 1869 میں ایک دیو ملا.", "لیکن وہ joke تھا."], title="t", hook_text="h", end_question="q")
    gen, calls = fake_llm([bad, GOOD])
    monkeypatch.setattr(translate, "generate_structured", gen)
    monkeypatch.setattr(translate.styles, "active", lambda: SimpleNamespace(caps_mode="auto"))
    translate.translate_project(tmp_path, "ur")
    assert len(calls) == 2 and "PROBLEMS WITH YOUR LAST ANSWER" in calls[1] and "no digits" in calls[1]


def test_the_wrong_number_of_lines_is_never_accepted(tmp_path, monkeypatch):
    script(tmp_path)
    short = translate.Translated(lines=UR[:1], title="t", hook_text="h", end_question="q")
    gen, calls = fake_llm([short])
    monkeypatch.setattr(translate, "generate_structured", gen)
    monkeypatch.setattr(translate.styles, "active", lambda: SimpleNamespace(caps_mode="auto"))
    with pytest.raises(RuntimeError, match="one line for every English line"):
        translate.translate_project(tmp_path, "ur")
    assert len(calls) == translate.TRIES and "text_en" not in (tmp_path / "script.json").read_text()


def test_native_punctuation_becomes_ascii():
    assert translate.clean("ملا۔ کیا؟ ہاں، ٹھیک") == "ملا. کیا? ہاں, ٹھیک"
    assert translate.clean("मिला। क्या") == "मिला. क्या"


def load_words():
    spec = importlib.util.spec_from_file_location("words_script", REPO / "engine" / "scripts" / "words.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_words_are_matched_in_urdu_and_hindi():
    w = load_words()
    assert w.norm("انہتر.") == w.norm("انہتر") and w.norm("كيا") == w.norm("کیا") and w.norm("का।") == w.norm("का") and w.norm("Hull's") == "hulls"
    heard = [("اٹھارہ", 0.0, 0.5), ("سو", 0.5, 0.8), ("انہتر.", 0.8, 1.4)]
    assert w.align(["اٹھارہ", "سو", "انہتر"], heard, 0.0, 1.4) == [(0.0, 0.5), (0.5, 0.8), (0.8, 1.4)]


def test_a_storyboard_anchor_in_urdu_finds_its_word():
    tm = director.Timing([{"start": 0, "end": 2}], [{"w": "اٹھارہ", "line": 0, "s": 0.2, "e": 0.6}, {"w": "دیو", "line": 0, "s": 1.1, "e": 1.5}], 2)
    assert tm.find("دیو،", 0, 2) == 1.1


def test_the_voice_is_told_the_language_and_the_script_must_match_the_channel(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "script.json").write_text(json.dumps({"title": "t", "language": "ur", "lines": [{"text": t} for t in UR]}))
    prompts = []
    monkeypatch.setattr(gv, "tts_call", lambda m, p, v: prompts.append(p) or fake_pcm(len(p.split("Transcript:")[-1].split()) / 2.8))
    monkeypatch.setattr(gv.llm, "_log", lambda *a, **k: None)
    monkeypatch.setattr(gv.llm, "_used_today", lambda s: 0)
    monkeypatch.setattr(gv, "make_plan", lambda script, direct, intensity: (gv.default_plan([l["text"] for l in script["lines"]]), False))
    monkeypatch.setattr(gv, "settings", lambda: {"engine": "gemini", "voice": "Puck", "persona": gv.DEFAULT_PERSONA, "intensity": "normal", "direct": True})
    monkeypatch.setattr(lang, "code", lambda: "en")
    with pytest.raises(RuntimeError, match="take the video back to the fact-check step"):
        gv.synthesize(tmp_path)
    monkeypatch.setattr(lang, "code", lambda: "ur")
    gv.synthesize(tmp_path)
    assert prompts and all("Urdu" in p and "UR" not in p.split("Transcript:")[-1] for p in prompts)
    assert any("اٹھارہ" in p.split("Transcript:")[-1] for p in prompts)


def test_an_english_script_prompt_has_no_language_line():
    assert "The transcript is in" not in gv.prompt_for("p", "d", "Hello there.")
    assert gv.prompt_for("p", "d", "Hello there.", language="Hindi").count("The transcript is in Hindi") == 1


def test_urdu_and_hindi_never_fall_back_to_kokoro(tmp_path, monkeypatch):
    monkeypatch.setattr(lang, "code", lambda: "hi")
    monkeypatch.setattr(gv, "wanted", lambda: False)
    with pytest.raises(RuntimeError, match="need the Gemini voice"):
        runner.run_pipeline(tmp_path, "final", only=["voice"])


@pytest.mark.parametrize("voice,msg", [({"language": "xx"}, "voice.language"), ({"language": "ur", "engine": "kokoro"}, "need the Gemini voice")])
def test_the_dashboard_refuses_a_bad_language(voice, msg):
    b = json.loads(json.dumps(api.brand.load()))
    b["voice"].update(voice)
    with pytest.raises(HTTPException) as e:
        api.put_brand(api.Text(text=json.dumps(b)))
    assert e.value.status_code == 400 and msg in e.value.detail


def test_the_upload_uses_the_local_title_and_language(tmp_path):
    S = {"title": "The Stone Giant", "title_local": "پتھر کا دیو", "language": "ur", "lines": [{"text": UR[0]}], "sources": ["a"]}
    (tmp_path / "script.json").write_text(json.dumps(S))
    m = uploader.build_metadata(tmp_path)
    assert m["title"] == "پتھر کا دیو" and m["defaultAudioLanguage"] == "ur" and UR[0] in m["description"]
    S2 = {"title": "The Stone Giant", "lines": [{"text": EN[0]}], "sources": ["a"]}
    (tmp_path / "script.json").write_text(json.dumps(S2))
    m = uploader.build_metadata(tmp_path)
    assert m["title"] == "The Stone Giant" and "defaultAudioLanguage" not in m


def test_the_samples_are_per_language():
    assert gv.sample_path("Puck", "en").name == "gemini_Puck.wav" and gv.sample_path("Puck", "ur").name == "gemini_Puck_ur.wav"
    assert set(lang.SAMPLES) == {"ur", "hi"} and all(t.count(".") >= 2 for t in lang.SAMPLES.values())


def test_a_channel_switched_back_to_english_gets_its_english_script_back(tmp_path, monkeypatch):
    original = script(tmp_path)
    gen, calls = fake_llm([GOOD])
    monkeypatch.setattr(translate, "generate_structured", gen)
    monkeypatch.setattr(translate.styles, "active", lambda: SimpleNamespace(caps_mode="auto"))
    translate.translate_project(tmp_path, "ur")
    assert lang.script_code(tmp_path) == "ur"
    assert translate.translate_project(tmp_path, "en") is True and lang.script_code(tmp_path) == "en"
    assert json.loads((tmp_path / "script.json").read_text()) == original and len(calls) == 1


def test_a_translated_script_never_falls_back_to_kokoro(tmp_path, monkeypatch):
    (tmp_path / "script.json").write_text(json.dumps({"title": "t", "language": "ur", "lines": [{"text": UR[0]}]}))
    monkeypatch.setattr(lang, "code", lambda: "en")                       # the channel was switched back to English meanwhile
    monkeypatch.setattr(gv, "wanted", lambda: True)

    def boom(project):
        raise RuntimeError("the channel language is English but this script is Urdu")

    monkeypatch.setattr(gv, "synthesize", boom)
    monkeypatch.setattr(runner, "run_stage", lambda *a, **k: pytest.fail("the Kokoro stage must not run for an Urdu script"))
    with pytest.raises(RuntimeError, match="this script is Urdu"):
        runner.run_pipeline(tmp_path, "final", only=["voice"])
    monkeypatch.setattr(gv, "wanted", lambda: False)
    with pytest.raises(RuntimeError, match="Urdu videos need the Gemini voice"):
        runner.run_pipeline(tmp_path, "final", only=["voice"])


def test_blocked_voice_models_are_named_with_their_reason(monkeypatch):
    import time
    monkeypatch.delenv("GEMINI_TTS_MODELS", raising=False)
    monkeypatch.delenv("GEMINI_TTS_MODEL", raising=False)
    monkeypatch.setattr(gv.llm, "_blocked_until", lambda spec: time.time() + 3600)
    monkeypatch.setattr(gv, "block_info", lambda spec: "day: quota exceeded")
    monkeypatch.setattr(gv, "tts_call", lambda *a: pytest.fail("a blocked model must not be called"))
    with pytest.raises(RuntimeError) as e:
        gv.synth("a", "b", "Puck", 3.0)
    msg = str(e.value)
    assert "no voice model can be used right now" in msg and "gemini-3.1-flash-tts-preview is blocked until" in msg and "gemini-2.5-flash-preview-tts is blocked until" in msg and "day: quota exceeded" in msg


# ───────────── Urdu and Hindi series ─────────────
WORDS = ["اول", "دوم", "سوم", "چہارم", "پنجم"]


def fake_chunks(calls):
    def gen(prompt, schema, system=None, temperature=0.8, task="script", images=None):
        calls.append(prompt)
        if schema is translate.Titles:
            n = len([l for l in prompt.splitlines() if l[:1].isdigit()])
            return translate.Titles(items=[f"باب {WORDS[i]}" for i in range(n)])
        n = len([l for l in prompt.split("ENGLISH LINES:")[1].splitlines() if l[:1].isdigit() and ": " in l])
        return translate.Translated(lines=[f"سطر {WORDS[i % 5]}." for i in range(n)], title="عنوان", hook_text="دعویٰ", end_question="سوال")
    return gen


def test_a_long_episode_is_translated_in_chunks_with_the_chapter_names(tmp_path, monkeypatch):
    lines = [{"text": f"English line number {i}.", "ch": i // 20} for i in range(100)]
    S = {"title": "The Plague: Episode 1", "lines": lines, "chapters": [{"ch": c, "title": t} for c, t in enumerate(["Cold Open", "The Heat", "The Cause", "Ergot", "The End"])],
         "hook": {"type": "series", "text": "DANCE", "end_type": "cliffhanger", "candidates": [], "end_question": "NEXT: ERGOT"}}
    (tmp_path / "data").mkdir()
    (tmp_path / "script.json").write_text(json.dumps(S))
    calls = []
    monkeypatch.setattr(translate, "generate_structured", fake_chunks(calls))
    monkeypatch.setattr(translate.styles, "active", lambda: SimpleNamespace(caps_mode="auto"))
    assert translate.translate_project(tmp_path, "ur") is True
    out = json.loads((tmp_path / "script.json").read_text())
    assert len(calls) == 5 and len(out["lines"]) == 100 and all(l["text_en"].startswith("English line") for l in out["lines"])        # 30 + 30 + 30 + 10 lines, then the chapter names
    assert "PREVIOUS LINES" not in calls[0] and "PREVIOUS LINES" in calls[1] and "PREVIOUS LINES" in calls[3]
    assert [c["title"] for c in out["chapters"]] == [f"باب {w}" for w in WORDS] and out["chapters"][0]["title_en"] == "Cold Open"
    assert translate.restore_english(tmp_path) is True
    back = json.loads((tmp_path / "script.json").read_text())
    assert back["chapters"][1]["title"] == "The Heat" and "title_en" not in back["chapters"][1] and back["lines"][0]["text"] == "English line number 0."


def test_a_short_script_is_one_call_and_a_tiny_tail_is_not_a_chunk():
    calls = []
    import shorts_agent.translate as T
    orig = T.generate_structured
    T.generate_structured = fake_chunks(calls)
    try:
        T.translate_many([f"Line {i}." for i in range(38)], "t", "h", "q", "ur")
        assert len(calls) == 1
        calls.clear()
        T.translate_many([f"Line {i}." for i in range(64)], "t", "h", "q", "ur")                # 30 + 34: the tail of 4 joins the last chunk
        assert len(calls) == 2
    finally:
        T.generate_structured = orig


def test_the_series_is_no_longer_blocked_for_urdu_and_hindi():
    from shorts_agent import pipeline
    assert "series episodes are English only" not in (REPO / "shorts_agent" / "pipeline.py").read_text(encoding="utf-8") and hasattr(pipeline, "advance")


def test_an_urdu_episode_always_uses_the_gemini_voice(monkeypatch):
    from shorts_agent import series
    monkeypatch.setenv("SERIES_VOICE", "kokoro")
    monkeypatch.setattr(lang, "code", lambda: "en")
    with series.episode_env():
        assert os.environ["VOICE_ENGINE"] == "kokoro"
    monkeypatch.setattr(lang, "code", lambda: "ur")
    with series.episode_env():
        assert os.environ["VOICE_ENGINE"] == "gemini" and os.environ["STAGE_TIMEOUT_SCALE"] == "4"


def test_the_acting_of_an_urdu_episode_follows_the_english_of_the_line():
    from shorts_agent import series
    card = {"cast": ["ana", "bo"], "reveals": [], "beats": [], "callouts": [], "object": "scroll", "mood": "think", "effect": "none", "fx": "none"}
    shots = series.scene_shots(card, [0], 0, "street", "cut", 0, ["لوگ ناچتے رہے."], ["The people danced on."])
    assert all(a["legs"] == "dance" for a in shots[0]["actors"])


def test_the_voice_is_wanted_with_any_gemini_key(monkeypatch):
    for n in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "VOICE_ENGINE"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(gv, "settings", lambda: {"engine": "gemini"})
    assert gv.wanted() is False
    monkeypatch.setenv("GEMINI_API_KEY_2", "key-b")
    assert gv.wanted() is True
