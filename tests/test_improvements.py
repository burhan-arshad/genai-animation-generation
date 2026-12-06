import json
import os
import re

import pytest

from shorts_agent import analytics as A, autopilot, hooks, niche, pipeline, quality, runner, store, styles, topics
from shorts_agent import gemini_voice as gv
from tests.test_learning import row

PLACE = "The causeway links Oak Island to the mainland."


# ───────────── hooks ─────────────
def test_a_place_description_is_not_a_hook():
    assert hooks.hook_ok(PLACE) == "describes a place, not a moment"
    assert hooks.hook_ok("Five villages named after Raynham.") == "describes a place, not a moment"
    assert hooks.hook_ok("The ship was empty. Nobody knew why.") == ""
    lines = [PLACE, "Nobody has reached the bottom.", "But the pit flooded.", "Then they dug again.", "Until the money ran out.", "But the pit won.", "Nobody found it. The pit remains."]
    assert any("describes a place or a distance" in p for p in hooks.check(lines))
    assert not any("describes a place" in p for p in hooks.check(["The table was set. Nobody was aboard."] + lines[1:]))


def test_the_hook_scorer_marks_down_places_addresses_and_no_tension():
    good = hooks.score_hook("The table was set. Nobody was aboard.", "The coffee was still warm.")
    assert hooks.score_hook(PLACE, "") < good
    assert hooks.score_hook("A demon rattled a house on Chase Street", "") < hooks.score_hook("A demon rattled a house on a quiet road", "")
    assert hooks.score_hook("The old stone stood quietly there", "It was heavy.") < hooks.score_hook("The old stone was never found", "It was heavy.")
    assert "Never open by describing a place" in hooks.RULES


# ───────────── the features of a video survive a cleanup ─────────────
@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "jobs.db")
    monkeypatch.setattr(A, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(quality, "PROJECTS_ROOT", tmp_path / "projects")
    return tmp_path


def make_job(db, topic="The Cardiff Giant", status="uploaded", words=70):
    jid = store.add_job(topic, "mysteries", status)
    job = store.get_job(jid)
    p = db / "projects" / job["slug"]
    (p / "data").mkdir(parents=True)
    lines = [{"text": "Nobody saw the giant arrive. It was gone by morning."}] + [{"text": " ".join(["word"] * (words // 6))} for _ in range(6)]
    (p / "script.json").write_text(json.dumps({"title": topic, "lines": lines}))
    (p / "story.json").write_text(json.dumps({"duration": 40, "shots": [{"set": "room", "framing": "close", "props": [{"move": "drift"}], "callouts": [1], "camera": "push"}]}))
    return store.get_job(jid), p


def test_the_features_are_saved_and_used_after_the_project_folder_is_gone(db):
    import shutil
    job, p = make_job(db)
    live = A.features(job)
    assert live["words"] > 0 and live["has_features"] == 1
    assert A.snapshot(job) is True
    shutil.rmtree(p)                                            # a cleanup
    after = A.features(store.get_job(job["id"]))
    assert after["words"] == live["words"] and after["hook_line"] == live["hook_line"] and after["has_features"] == 1
    gone, p2 = make_job(db, "No snapshot")
    shutil.rmtree(p2)
    assert A.features(gone)["has_features"] == 0 and A.features(gone)["words"] == 0


def test_every_uploaded_video_without_a_snapshot_gets_one(db):
    a, _ = make_job(db, "A")
    b, _ = make_job(db, "B")
    ready, _ = make_job(db, "C", status="ready")
    assert A.snapshot_missing() == 2 and A.snapshot_missing() == 0
    assert store.get_job(a["id"])["feat"] and store.get_job(b["id"])["feat"] and not store.get_job(ready["id"])["feat"]


def test_a_video_without_features_is_left_out_of_the_hook_and_animation_comparisons():
    rows = [row(i, 80, 900, kind="hoax", has_features=1, moving_props=6) for i in range(4)] + \
           [row(i + 10, 40, 100, kind="vanished", has_features=0, moving_props=0, hook_words=0, avg_shot_s=0, duration=0, callouts=0) for i in range(4)]
    A.with_perf(rows)
    ins = A.insights(rows)
    by = {g["key"]: g for g in ins["groups"]}
    assert ins["unfeatured"] == 4 and ins["scored"] == 8
    assert [v["n"] for v in by["moving"]["values"]] == [4] and [v["n"] for v in by["kind"]["values"]] == [4, 4]      # the kind and the time still use all 8


# ───────────── a voice that fell back to Kokoro is not published ─────────────
def run_voice(tmp_path, monkeypatch, synth):
    monkeypatch.setattr(gv, "wanted", lambda: True)
    monkeypatch.setattr(gv, "synthesize", synth)
    monkeypatch.setattr(runner, "run_stage", lambda *a, **k: 0.0)
    import shorts_agent.brand as brand
    monkeypatch.setattr(brand, "apply_voice_fx", lambda project: None)
    runner.run_pipeline(tmp_path, "final", only=["voice"])
    return tmp_path / "data" / "voice_fallback.txt"


def test_the_runner_marks_a_video_whose_gemini_voice_failed(tmp_path, monkeypatch):
    def boom(project):
        raise RuntimeError("no voice model can be used right now: quota")
    marker = run_voice(tmp_path, monkeypatch, boom)
    assert marker.exists() and "no voice model can be used right now" in marker.read_text(encoding="utf-8")
    assert run_voice(tmp_path, monkeypatch, lambda project: 1.0) == marker and not marker.exists()      # a good voice clears the mark


def test_the_assistant_holds_a_video_with_the_fallback_voice(db, monkeypatch):
    job, p = make_job(db, "Held", status="ready")
    (p / "data" / "voice_fallback.txt").write_text("RuntimeError: quota", encoding="utf-8")
    cfg = {f[0]: f[3] for f in autopilot.FIELDS}
    cfg["mode"] = "private"
    assert cfg["hold_voice"] == "1" and quality.voice_fallback(job) == "RuntimeError: quota"
    monkeypatch.setattr(autopilot.uploader, "upload_ready", lambda *a, **k: pytest.fail("a fallback-voice video must not be uploaded"))
    notes: list[str] = []
    assert autopilot.publish_ready(cfg, notes) == "ok"
    j = store.get_job(job["id"])
    assert j["status"] == "ready" and j["note"].startswith("hold: the Gemini voice failed") and "Held job" in notes[0]


def test_the_voice_hold_can_be_switched_off(db, monkeypatch):
    job, p = make_job(db, "Allowed", status="ready")
    (p / "data" / "voice_fallback.txt").write_text("x", encoding="utf-8")
    cfg = {f[0]: f[3] for f in autopilot.FIELDS}
    cfg.update(mode="private", hold_voice="0", hold_below="0")
    called = []
    monkeypatch.setattr(autopilot.uploader, "upload_ready", lambda *a, **k: called.append(1) or [])
    autopilot.publish_ready(cfg, [])
    assert called == [1]


# ───────────── the length test ─────────────
def test_every_second_video_is_a_short_one_while_the_length_test_is_on(monkeypatch):
    monkeypatch.delenv("LENGTH_TEST", raising=False)
    assert pipeline.length_arm({"id": 2}) == ""
    monkeypatch.setenv("LENGTH_TEST", "1")
    assert [pipeline.length_arm({"id": i}) for i in (1, 2, 3, 4)] == ["", "short", "", "short"]
    assert pipeline.length_arm({"id": 2, "kind": "episode"}) == ""


def test_a_short_video_is_written_with_the_short_word_range_only(monkeypatch):
    styles.set_active("mysteries")
    normal = styles.active()
    seen = {}
    monkeypatch.setenv("LENGTH_TEST", "1")
    monkeypatch.setattr(pipeline, "_advance", lambda job: seen.setdefault(job["id"], (os.getenv("SCRIPT_SHORT"), styles.active().min_words, styles.active().max_words)) and "scripted")
    pipeline.advance({"id": 2})
    pipeline.advance({"id": 3})
    assert seen[2] == ("1", 66, 80) and seen[3] == (None, normal.min_words, normal.max_words) and os.getenv("SCRIPT_SHORT") is None
    monkeypatch.setenv("SHORT_WORDS", "60-72")
    monkeypatch.setenv("SCRIPT_SHORT", "1")
    assert (styles.active().min_words, styles.active().max_words) == (60, 72)
    monkeypatch.setenv("SHORT_WORDS", "nonsense")
    assert (styles.active().min_words, styles.active().max_words) == (66, 80)


def test_the_length_test_settings_are_in_the_assistant():
    f = {x[0]: x for x in autopilot.FIELDS}
    assert f["length_test"][3] == "1" and f["length_test"][6] == "LENGTH_TEST" and f["short_words"][3] == "66-80" and f["short_words"][6] == "SHORT_WORDS"


# ───────────── topics ─────────────
CFG = niche.load("mysteries")["topics"]
BLOCK = re.compile(CFG["block_regex"], re.I)


def items(extra=""):
    t = ("The case was investigated and a theory was explained in 1912, 1913, 1914 and 1915. Experts examined it and discovered more. " + extra) * 5
    return [{"text": t[:700], "url": f"https://x/{k}", "title": "t"} for k in range(5)]


@pytest.fixture
def topic_env(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(topics, "evidence_ok", lambda topic, its: (True, ""))
    topics.VISUAL.clear()


def idea(name):
    return topics.Idea(topic=name, year=1917, region="England", angle="a hoax")


def test_a_topic_needs_a_picture_or_an_object_to_show(topic_env, monkeypatch):
    monkeypatch.setattr(topics, "wikipedia_facts", lambda t: items())
    assert topics.reject_reason(idea("An argument (1917)"), CFG, BLOCK, []) == "no famous picture or object in the research"
    monkeypatch.setattr(topics, "wikipedia_facts", lambda t: items("A famous photograph of the statue."))
    assert topics.reject_reason(idea("Cottingley (1917)"), CFG, BLOCK, []) is None and topics.VISUAL["Cottingley (1917)"] == 5


def test_hate_propaganda_is_blocked_even_as_a_debunking():
    for t in ("The Protocols of the Elders of Zion hoax, 1903", "An antisemitic forgery, 1920", "A propaganda hoax, 1930", "A blood libel hoax, 1900"):
        assert BLOCK.search(t), t
    for t in ("The Cardiff Giant, 1869", "The Chateau mystery, 1900", "The Piltdown Man hoax, 1912"):
        assert not BLOCK.search(t), t


def test_the_topic_with_the_strongest_picture_is_chosen(topic_env, monkeypatch, db):
    ideas = [idea("Abstract case (1917)"), idea("Photo case (1917)"), idea("Statue case (1917)")]
    hits = {"Abstract case (1917)": 2, "Photo case (1917)": 3, "Statue case (1917)": 5}

    def reject(i, cfg, block, used):
        topics.VISUAL[i.topic] = hits[i.topic]
        return None

    for fn in ("seed_candidates", "search_candidates", "feed_candidates"):
        monkeypatch.setattr(topics, fn, lambda *a, **k: [])
    monkeypatch.setattr(topics, "reject_reason", reject)
    monkeypatch.setattr(topics, "generate_structured", lambda *a, **k: topics.IdeaList(ideas=ideas))
    assert [i.topic for i in topics.suggest(1, "mysteries")] == ["Statue case (1917)"]
    assert [i.topic for i in topics.suggest(2, "mysteries")] == ["Statue case (1917)", "Photo case (1917)"]


# ───────────── demand: what people read today ─────────────
def test_the_daily_readers_of_the_article_are_averaged_and_asked_once(monkeypatch):
    import httpx
    from shorts_agent import demand
    demand.CACHE.clear()
    monkeypatch.delenv("TOPIC_DEMAND", raising=False)
    asked = []

    def get(url, headers=None, timeout=None):
        asked.append((url, headers["User-Agent"]))
        return httpx.Response(200, json={"items": [{"views": 100}, {"views": 300}, {"views": 200}]})

    monkeypatch.setattr(demand.httpx, "get", get)
    assert demand.pageviews("The Cardiff Giant") == 200 and demand.pageviews("The Cardiff Giant") == 200
    assert len(asked) == 1 and "/per-article/en.wikipedia/all-access/user/The_Cardiff_Giant/daily/" in asked[0][0] and asked[0][1].startswith("shorts-agent/1.0")
    monkeypatch.setattr(demand.httpx, "get", lambda *a, **k: httpx.Response(404, json={}))
    assert demand.pageviews("No such article") == 0

    def boom(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(demand.httpx, "get", boom)
    assert demand.pageviews("Offline case") == 0
    monkeypatch.setenv("TOPIC_DEMAND", "0")
    assert demand.pageviews("The Cardiff Giant 2") == 0 and demand.score(3, 0) == 3 and demand.score(0, 99) == pytest.approx(4.0)


def test_among_equal_pictures_the_topic_people_read_is_chosen(topic_env, monkeypatch, db):
    from shorts_agent import demand
    ideas = [idea("Quiet case (1917)"), idea("Famous case (1917)")]
    views = {"Quiet case (1917)": 20, "Famous case (1917)": 4000}

    def reject(i, cfg, block, used):
        topics.VISUAL[i.topic] = 4
        topics.DEMAND[i.topic] = views[i.topic]
        return None

    for fn in ("seed_candidates", "search_candidates", "feed_candidates"):
        monkeypatch.setattr(topics, fn, lambda *a, **k: [])
    monkeypatch.setattr(topics, "reject_reason", reject)
    monkeypatch.setattr(topics, "generate_structured", lambda *a, **k: topics.IdeaList(ideas=ideas))
    assert [i.topic for i in topics.suggest(1, "mysteries")] == ["Famous case (1917)"]
    assert demand.score(4, 4000) > demand.score(4, 20)


def test_the_article_of_the_research_is_the_one_whose_readers_are_counted(topic_env, monkeypatch):
    from shorts_agent import demand
    seen = []
    monkeypatch.setattr(demand, "pageviews", lambda title, days=30: seen.append(title) or 777)
    its = items("A famous photograph of the statue.")
    its[0]["source"], its[0]["title"] = "Britannica", "Not this"
    for k, it in enumerate(its[1:], 1):
        it["source"], it["title"] = "Wikipedia", f"Cottingley Fairies {k}"
    monkeypatch.setattr(topics, "wikipedia_facts", lambda t: its)
    assert topics.reject_reason(idea("Cottingley (1917)"), CFG, BLOCK, []) is None
    assert seen == ["Cottingley Fairies 1"] and topics.DEMAND["Cottingley (1917)"] == 777
