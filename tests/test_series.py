import json
import os
import re

from shorts_agent import filmboard as F
from shorts_agent import series as S
from shorts_agent import store, styles
from tests.test_film import timing


def look(i):
    return {"id": i, "body": "#7FC8E8", "pattern": "plain", "patCol": "#6B422B", "hat": "none", "hatCol": "#8C5A3A", "neck": "none", "neckCol": "#F26B5B",
            "extra": [], "hair": "#2B2118", "hairStyle": "short", "skin": "#E0A97A", "dress": False, "kid": False}


EV = [{"id": f"E{i}", "title": f"Page {i % 3}", "source": "Wikipedia", "url": f"u{i % 3}",
       "text": f"The ship Mary Celeste was found drifting in 1872 with nobody aboard. Fact {i}."} for i in range(1, 13)]
SETS = [{"id": "deck", "kind": "sea", "time": "day", "sign": "", "deck": True, "dress": []}, {"id": "office", "kind": "room", "time": "day", "sign": "", "deck": False, "dress": []}]
BIBLE = {"title": "The Empty Deck", "logline": "A ship found drifting.", "place": "Atlantic", "date": "1872", "key_object": "lifeboat", "sets": SETS,
         "cast": [{"role": "the captain", "look": look("captain")}, {"role": "the mate", "look": look("mate")}, {"role": "an inspector", "look": look("inspector")}],
         "episodes": [{"title": f"Part {i}", "summary": "s", "reveals": ["r1", "r2"], "cliffhanger": "Where did they go?", "evidence": ["E1", "E2", "E3", "E4"]} for i in (1, 2, 3)],
         "evidence": EV, "minutes": 7, "topic": "The Mary Celeste Abandonment (1872)"}


def test_the_plan_is_repaired():
    plan = S.SeriesPlan.model_validate({
        "title": "Test", "logline": "x", "place": "Sea", "date": "1872", "key_object": "boat",
        "sets": [{"id": "Deck!", "kind": "sea", "time": "day", "sign": "", "deck": True, "dress": []}, {"id": "b", "kind": "room", "time": "night", "sign": "Cabin", "deck": False, "dress": []}],
        "cast": [{"role": "captain", "look": look("Captain Bob")}, {"role": "x", "look": look("host")}, {"role": "mate", "look": look("mate")},
                 {"role": "the investigator", "look": look("i")}],
        "episodes": [{"title": "One", "summary": "s", "reveals": [], "cliffhanger": "c", "evidence": ["E1", "E99"]},
                     {"title": "Two", "summary": "s", "reveals": [], "cliffhanger": "c", "evidence": []}]})
    assert S.fix_plan(plan, EV, 2) == []
    assert plan.key_object == "lifeboat" and [m.look.id for m in plan.cast] == ["captain_bob", "mate", "investigator"]
    assert [s.id for s in plan.sets] == ["deck", "cabin"]
    assert "E99" not in plan.episodes[0].evidence and all(len(e.evidence) >= 12 for e in plan.episodes)


def test_a_series_becomes_episode_jobs(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "jobs.db")
    plan = S.SeriesPlan.model_validate({"title": "The Empty Deck", "logline": "l", "place": "Atlantic", "date": "1872", "key_object": "lifeboat", "sets": SETS,
                                        "cast": [{"role": "a", "look": look("alpha")}, {"role": "b", "look": look("bravo")}],
                                        "episodes": [{"title": f"E{i}", "summary": "s", "reveals": [], "cliffhanger": "c", "evidence": ["E1"]} for i in (1, 2)]})
    S.fix_plan(plan, EV, 2)
    monkeypatch.setattr(S, "gather", lambda topic: EV)
    monkeypatch.setattr(S, "make_plan", lambda topic, items, eps: plan)
    sid = S.create_series("The Mary Celeste Abandonment (1872)", 2)
    rows = [dict(r) for r in store.db().execute("SELECT * FROM jobs WHERE series_id=? ORDER BY ep_no", (sid,))]
    assert [(r["ep_no"], r["kind"], r["status"]) for r in rows] == [(1, "episode", "queued"), (2, "episode", "queued")]
    assert S.overview()[0]["episodes"][1]["job"]["id"] == rows[1]["id"]
    assert S.remove(sid) == 2 and S.overview() == []


def scene(first, last, **kw):
    d = {"first": first, "last": last, "set": "deck", "time": "", "cast": ["captain", "mate"], "object": "boat", "mood": "worried", "reveals": [], "beats": [],
         "callouts": [], "effect": "none", "fx": "none"}
    d.update(kw)
    return d


def test_scenes_with_chapter_relative_line_numbers_are_fixed():
    cards = S.clean_scenes([scene(0, 2), scene(3, 5, set="office", time="night")], BIBLE, 10, 16, 1, 3)       # the chapter spans lines 10..15
    assert [(c["first"], c["last"]) for c in cards] == [(10, 12), (13, 15)]
    assert cards[1]["set_id"] == "office" and cards[1]["time"] == "night" and cards[0]["object"] == "lifeboat"


def test_scenes_always_cover_the_whole_chapter():
    cards = S.clean_scenes([], BIBLE, 0, 15, 0, 3)                                    # the AI failed: even default scenes
    assert cards[0]["first"] == 0 and cards[-1]["last"] == 14 and len(cards) >= 2
    assert all(a["last"] + 1 == b["first"] for a, b in zip(cards, cards[1:]))
    cards = S.clean_scenes([scene(2, 3), scene(3, 9)], BIBLE, 0, 10, 0, 3)             # a scene that starts too close to the previous one is dropped
    assert len(cards) == 1 and (cards[0]["first"], cards[0]["last"]) == (0, 9)


def test_scene_cards_become_a_valid_film():
    n = 18
    script = {"title": "The Empty Deck: Episode 1", "lines": [{"text": f"line {i}", "ch": i // 6} for i in range(n)]}
    raw = [scene(6, 8, time="night", effect="dutch", fx="rain", cast=["captain", "nobody", "mate"],
                 reveals=[{"line": 7, "word": "stone", "object": "compass", "move": "rise"}, {"line": 99, "word": "x", "object": "compass", "move": "rise"}],
                 beats=[{"line": 8, "word": "stone", "mood": "shock"}], callouts=[{"line": 7, "word": "stone", "text": "1872"}]),
           scene(9, 11, set="office")]
    mid = S.clean_scenes(raw, BIBLE, 6, 12, 1, 3)
    assert len(mid) == 2 and mid[0]["object"] == "lifeboat" and mid[0]["cast"] == ["captain", "mate"] and len(mid[0]["reveals"]) == 1
    chapters = [(0, list(range(0, 6)), S.clean_scenes([], BIBLE, 0, 6, 0, 3)), (1, list(range(6, 12)), mid), (2, list(range(12, 18)), S.clean_scenes([], BIBLE, 12, 18, 2, 3))]
    draft = S.compile_draft(BIBLE, script, chapters, 2, 1, "CONTINUED")
    story, problems, warns = F.build(draft, timing(n=n), hook={"text": "PART ONE", "end_question": "NEXT: PART TWO"}, appear="first_last")
    assert problems == [], problems
    body = [s for s in story["shots"] if s["set"] != "study"]
    assert len(body) >= 12 and all(a["who"] in ("captain", "mate", "inspector") for s in body for a in s["actors"])
    assert {"deck", "deck_night", "office"} <= set(story["sets"]) and "lifeboat" in story["custom"] and "compass" in story["custom"]
    assert len({(s["framing"], s["camera"]) for s in body}) >= 6

def test_a_long_scene_mixes_two_people_one_person_and_the_object():
    card = S.default_card(BIBLE, 0, 3)
    card.update(first=0, last=9)
    shots = S.scene_shots(card, list(range(10)), 0, "deck", "cut", 0)
    assert any(not s["actors"] for s in shots) and any(len(s["actors"]) == 2 for s in shots) and any(len(s["actors"]) == 1 for s in shots)

def test_the_episode_settings_are_restored(monkeypatch):
    monkeypatch.delenv("VOICE_MAX_SECONDS", raising=False)
    monkeypatch.delenv("VOICE_ENGINE", raising=False)
    monkeypatch.setenv("QA_MIN_DUR", "20")
    with S.episode_env():
        assert os.environ["VOICE_MAX_SECONDS"] == "0" and os.environ["QA_MIN_DUR"] == "190" and os.environ["VOICE_ENGINE"] == "kokoro"
    assert "VOICE_MAX_SECONDS" not in os.environ and os.environ["QA_MIN_DUR"] == "20" and "VOICE_ENGINE" not in os.environ


def test_an_episode_is_written_chapter_by_chapter(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "get_series", lambda sid: {"bible": json.dumps(BIBLE)})
    monkeypatch.setattr(S, "prepare", lambda project: None)
    monkeypatch.setattr(S, "collect_evidence", lambda *a, **k: [])
    monkeypatch.setattr("shorts_agent.script_agent.pick_hook", lambda *a, **k: None)
    styles.set_active("mysteries")

    def fake(prompt, schema, system=None, temperature=0.0, task="x", images=None):
        if schema is S.ChapterList:
            return S.ChapterList(chapters=[S.Chapter(title=f"C{i}", purpose="p", evidence=["E1", "E2"]) for i in range(5)])
        ci = int(re.search(r"CHAPTER (\d+) of", prompt).group(1))
        return S.ChapterText(lines=[S.CLine(text=f"The ship drifted with nobody aboard, chapter {ci} number {j}.", evidence=["E1"], numbers=[]) for j in range(6)]
                             + [S.CLine(text="The mystery endures and fascinates tourists everywhere.", evidence=["E1"], numbers=[])])

    monkeypatch.setattr(S, "generate_structured", fake)
    S.write_episode({"id": 1, "series_id": 1, "ep_no": 2}, tmp_path)
    script = json.loads((tmp_path / "script.json").read_text())
    research = json.loads((tmp_path / "research.json").read_text())
    assert len(script["lines"]) == 30 and {l["ch"] for l in script["lines"]} == {0, 1, 2, 3, 4}            # the filler line of every chapter is gone
    assert len(research["lines"]) == 30 and all(l["pool"] for l in research["lines"])
    assert script["series"]["ep"] == 2 and script["series"]["next_title"] == "Part 3"
    assert script["hook"]["end_question"] == "NEXT: PART 3" and "number three" in script["lines"][3]["text"]

def test_map_and_card_sets_become_fields():
    plan = S.SeriesPlan.model_validate({
        "title": "T", "logline": "x", "place": "Sea", "date": "1872", "key_object": "lifeboat",
        "sets": [{"id": "chart", "kind": "map", "time": "day", "sign": "", "deck": False, "dress": []}, {"id": "title", "kind": "card", "time": "night", "sign": "", "deck": False, "dress": []}],
        "cast": [{"role": "a", "look": look("alpha")}, {"role": "b", "look": look("bravo")}],
        "episodes": [{"title": "One", "summary": "s", "reveals": [], "cliffhanger": "c", "evidence": ["E1"]}, {"title": "Two", "summary": "s", "reveals": [], "cliffhanger": "c", "evidence": ["E2"]}]})
    S.fix_plan(plan, EV, 2)
    assert [s.kind for s in plan.sets] == ["field", "field"]