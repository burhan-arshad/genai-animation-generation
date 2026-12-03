import importlib.util
import json
import re

import pytest

from shorts_agent import gemini_voice as gv
from shorts_agent.config import REPO
from shorts_agent.speech_text import speakable
from tests.test_voice_hooks import LINES, fake_pcm


@pytest.mark.parametrize("src,out", [
    ("a ten-foot giant", "a ten foot giant"),
    ("In eighteen sixty-nine, workers dug a well", "In eighteen sixty nine, workers dug a well"),
    ("He waited - and then he ran", "He waited, and then he ran"),
    ("Wait \u2014 what?", "Wait, what?"),
    ("Wait\u2014what?", "Wait, what?"),
    ("Hull & Barnum", "Hull and Barnum"),
    ("He said (quietly) go", "He said, quietly, go"),
    ("- a leading hyphen", "a leading hyphen"),
    ("It cost *a lot* of money", "It cost a lot of money"),
    ("nothing to change here.", "nothing to change here."),
    ("Hull's plan worked.", "Hull's plan worked."),
])
def test_speakable(src, out):
    assert speakable(src) == out


def test_nothing_that_a_voice_reads_out_is_left():
    nasty = "A - B \u2014 C -- D * E _ F # G ~ H | I / J \\ K < L > M = N + O @ P [Q] {R} `S` \"T\" see https://x.org/a-b now... really?!"
    out = speakable(nasty)
    assert not re.search(r"[-\u2013\u2014*_#~|/\\<>=+@\[\]{}`\"]", out) and "http" not in out and "..." not in out
    assert out.endswith("really?!") and "  " not in out


def test_the_hyphen_never_reaches_the_gemini_voice(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "script.json").write_text(json.dumps({"title": "t", "lead": 0.3, "gap": 0.18, "outro": 1.2, "lines": [{"text": t} for t in LINES]}))
    prompts = []

    def fake_tts(model, prompt, voice):
        prompts.append((model, prompt))
        return fake_pcm(len(prompt.split("Transcript:")[-1].split()) / 2.8)

    monkeypatch.setattr(gv, "tts_call", fake_tts)
    monkeypatch.setattr(gv.llm, "_log", lambda *a, **k: None)
    monkeypatch.setattr(gv.llm, "_used_today", lambda s: 0)
    monkeypatch.setattr(gv, "make_plan", lambda script, direct, intensity: (gv.default_plan([l["text"] for l in script["lines"]]), False))
    monkeypatch.setattr(gv, "settings", lambda: {"engine": "gemini", "voice": "Puck", "persona": gv.DEFAULT_PERSONA, "intensity": "normal", "direct": True})
    gv.synthesize(tmp_path)
    assert prompts and all("-" not in p.split("Transcript:")[-1] for _, p in prompts)
    assert "ten foot" in " ".join(p for _, p in prompts)


def test_tags_go_only_to_a_gemini_3_1_model(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "script.json").write_text(json.dumps({"title": "t", "lines": [{"text": t} for t in LINES]}))
    seen = {}
    monkeypatch.setattr(gv, "tts_call", lambda model, prompt, voice: seen.setdefault(model, prompt) and fake_pcm(len(prompt.split("Transcript:")[-1].split()) / 2.8))
    monkeypatch.setattr(gv.llm, "_log", lambda *a, **k: None)
    monkeypatch.setattr(gv.llm, "_used_today", lambda s: 0)
    monkeypatch.setattr(gv, "make_plan", lambda script, direct, intensity: (gv.default_plan([l["text"] for l in script["lines"]]), False))
    monkeypatch.setattr(gv, "settings", lambda: {"engine": "gemini", "voice": "Puck", "persona": gv.DEFAULT_PERSONA, "intensity": "normal", "direct": True})
    for models in ("gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"):
        seen.clear()
        monkeypatch.setenv("GEMINI_TTS_MODELS", models)
        gv.synthesize(tmp_path)
        assert ("[" in seen[models].split("Transcript:")[-1]) == ("3.1" in models)
    monkeypatch.setenv("GEMINI_TTS_MODELS", "gemini-3.1-flash-tts-preview")
    monkeypatch.setenv("VOICE_TAGS", "0")
    seen.clear()
    gv.synthesize(tmp_path)
    assert "[" not in seen["gemini-3.1-flash-tts-preview"].split("Transcript:")[-1]


def test_a_tag_is_written_only_where_the_direction_changes():
    plan = gv.VoicePlan(lines=[gv.LineDirection(i=i, emotion=e, energy="medium", pace=p, note="n")
                               for i, (e, p) in enumerate([("curious", "normal"), ("curious", "normal"), ("shocked", "fast"), ("shocked", "fast"), ("warm", "slow")])])
    out = gv.tagged(plan, [0, 1, 2, 3, 4], ["a.", "b.", "c.", "d.", "e."])
    assert out == "[curious] a. b. [shocked] [fast] c. d. [warmly] [slowly] e."


def test_kokoro_script_cleans_the_text_the_same_way():
    pytest.importorskip("scipy")
    pytest.importorskip("numpy")
    spec = importlib.util.spec_from_file_location("kokoro_voice", REPO / "engine" / "scripts" / "voice.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for t in ("a ten-foot giant", "Wait \u2014 what?", "He waited - and then... ran", "A * B / C & D (E)", "In eighteen sixty-nine, workers dug", "Cardiff \u00b7 giant\u2122 \u2022 40\u00b0 \u2192 6"):
        assert mod.speakable(t) == speakable(t)


def test_any_symbol_an_ai_invents_is_silent():
    assert speakable("Cardiff \u00b7 1869 \u2022 giant\u2122 \u00ae 40\u00b0 \u00a7 5 \u2192 6 \u2260 7 ~ 8 | 9") == "Cardiff 1869 giant 40 5 6 7 8 9"
    assert speakable("ten-foot \u2013 giant, really? Yes!") == "ten foot, giant, really? Yes!"
    assert speakable("Hull's plan") == "Hull's plan"
    out = speakable("\u0627\u0679\u06be\u0627\u0631\u06c1 \u0633\u0648\u060c \u0627\u0646\u06c1\u062a\u0631.")
    assert "\u0627\u0679\u06be\u0627\u0631\u06c1" in out and "\u0627\u0646\u06c1\u062a\u0631" in out                      # Urdu letters are kept
    assert "\u092a\u0924\u094d\u0925\u0930" in speakable("\u092a\u0924\u094d\u0925\u0930 \u0915\u093e.")                  # Hindi vowel signs and joined letters are kept


def test_the_series_writes_lines_without_symbols_a_voice_would_read(monkeypatch):
    from shorts_agent import series
    ev = {"E1": {"id": "E1", "title": "Cardiff Giant", "text": "In 1869 workers near Cardiff found a giant of stone while they dug a well on the farm.", "url": "u", "source": "w"}}
    b = {"title": "The Giant", "logline": "a stone giant", "episodes": [{"title": "Found", "summary": "s", "reveals": [], "cliffhanger": "c", "evidence": ["E1"]}]}
    card = {"title": "Dig", "purpose": "the find", "evidence": ["E1"]}
    lines = [series.CLine(text=t, evidence=["E1"], numbers=[]) for t in (
        "Workers near Cardiff dug a well \u2014 and found a ten-foot giant of stone.", "A giant of stone, found while they dug (a well) on the farm.",
        "Near Cardiff, the workers found a giant: stone, ten-foot, huge.", "Workers dug a well on the farm & found a giant of stone near Cardiff.")]
    monkeypatch.setattr(series, "generate_structured", lambda *a, **k: series.ChapterText(lines=lines))
    out = series.write_chapter(b, 1, 1, 3, card, ev, [], "", "", 40, "workers near cardiff dug a well farm found giant stone ten foot huge", set())
    assert out and all(re.fullmatch(r"[A-Za-z0-9 .,!?']+", g["text"]) for g in out), [g["text"] for g in out]


def test_the_text_given_to_the_voice_is_saved(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "script.json").write_text(json.dumps({"title": "t", "lead": 0.3, "gap": 0.18, "outro": 1.2, "lines": [{"text": t} for t in LINES]}))
    monkeypatch.setattr(gv, "tts_call", lambda m, p, v: fake_pcm(len(p.split("Transcript:")[-1].split()) / 2.8))
    monkeypatch.setattr(gv.llm, "_log", lambda *a, **k: None)
    monkeypatch.setattr(gv.llm, "_used_today", lambda s: 0)
    monkeypatch.setattr(gv, "make_plan", lambda script, direct, intensity: (gv.default_plan([l["text"] for l in script["lines"]]), False))
    monkeypatch.setattr(gv, "settings", lambda: {"engine": "gemini", "voice": "Puck", "persona": gv.DEFAULT_PERSONA, "intensity": "normal", "direct": True})
    gv.synthesize(tmp_path)
    spoken = (tmp_path / "data" / "spoken.txt").read_text(encoding="utf-8")
    assert "ten foot" in spoken and "-" not in spoken
