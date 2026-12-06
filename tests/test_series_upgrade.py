import json

import pytest

from shorts_agent import filmboard as F, series, uploader
from shorts_agent.config import REPO

CORE = REPO / "engine" / "styles" / "film" / "example" / "src" / "core"


# ───────────── the words of a line decide how the people act ─────────────
@pytest.mark.parametrize("text,expect", [
    ("Hundreds of people danced in the streets for days.", {"legs": "dance", "mood": "dizzy"}),
    ("The crowd fled the city as fast as it could.", {"legs": "run", "mood": "shock"}),
    ("A procession walked to the shrine.", {"legs": "walk"}),
    ("Dozens of victims died of exhaustion.", {"mood": "sad"}),
    ("One theory blamed poisoned grain.", {"mood": "think"}),
    ("The council met in the town hall.", {}),
])
def test_acting_cues(text, expect):
    assert series.acting_cues(text) == expect


def card(**kw):
    return {"cast": ["ana", "bo"], "reveals": [], "beats": [], "callouts": [], "object": "scroll", "mood": "think", "effect": "none", "fx": "none", **kw}


def test_a_dancing_line_makes_everybody_dance_with_free_arms():
    texts = ["They danced.", "The crowd danced on."]
    shots = series.scene_shots(card(), [0, 1], 0, "street", "cut", 0, texts)
    people = [a for s in shots for a in s["actors"]]
    assert people and all(a["legs"] == "dance" and a["mood"] == "dizzy" and a["arms"] == "down" and a["x0"] == a["x1"] for a in people)


def test_a_running_line_makes_everybody_run_the_same_way():
    shots = series.scene_shots(card(), [0], 0, "street", "cut", 0, ["The crowd fled the city."])
    runners = shots[0]["actors"]
    assert len(runners) == 2 and all(a["legs"] == "run" and abs(a["x1"] - a["x0"]) >= 12 and a["arms"] == "down" for a in runners)
    assert len({a["x1"] > a["x0"] for a in runners}) == 1 and all(a["face"] == ("r" if a["x1"] > a["x0"] else "l") for a in runners)


def test_without_a_cue_the_old_staging_is_kept():
    shots = series.scene_shots(card(), [0, 1, 2], 0, "street", "cut", 0, ["It was a quiet town.", "Nobody spoke.", "The mayor waited."])
    assert all(a["legs"] in ("stand", "walk") for s in shots for a in s["actors"]) and not any(a["legs"] in ("dance", "run") for s in shots for a in s["actors"])


def test_the_chapter_name_is_shown_on_the_first_word_of_the_chapter():
    shots = series.scene_shots(card(chapter_title="The Procession"), [0, 1], 1, "street", "cut", 0, ["Then the march began.", "People followed."])
    assert shots[0]["callouts"][0]["text"] == "THE PROCESSION" and shots[0]["callouts"][0]["word"] == "Then"
    assert not shots[1]["callouts"]


# ───────────── a chapter that cannot be written does not lose the episode ─────────────
BIBLE = {"title": "The Plague", "logline": "x", "place": "Strasbourg", "date": "1518", "key_object": "scroll", "sets": [{"id": "street", "kind": "street", "time": "day", "sign": "", "deck": False, "dress": []}],
         "cast": [{"role": "a dancer", "look": {"id": "dancer"}}, {"role": "a doctor", "look": {"id": "doctor"}}], "minutes": 7, "topic": "The dancing plague of 1518",
         "episodes": [{"title": "Dance", "summary": "s", "reveals": [], "cliffhanger": "Why?", "evidence": ["E1"]}],
         "evidence": [{"id": "E1", "title": "Plague", "text": "People danced.", "url": "https://x/p", "source": "Wikipedia"}]}


def episode(tmp_path, monkeypatch, fail):
    monkeypatch.setattr(series, "bible_of", lambda job: BIBLE)
    monkeypatch.setattr(series, "plan_chapters", lambda b, n, ev, k: [{"title": f"Chapter {i}", "purpose": "p", "evidence": ["E1"]} for i in range(7)])
    monkeypatch.setattr(series, "episode_evidence", lambda *a, **k: {})
    monkeypatch.setattr(series, "ensure_hook", lambda *a, **k: None)
    monkeypatch.setattr(series, "prepare", lambda project: None)

    def chapter(b, n, ci, k, card, ev, prev, recap, nxt, words, blob, used):
        if ci in fail:
            raise RuntimeError("could not be written from its evidence")
        return [{"text": f"Line {ci} number {j} says something true.", "evidence": ["E1"], "numbers": []} for j in range(4)]

    monkeypatch.setattr(series, "write_chapter", chapter)
    series.write_episode({"ep_no": 1, "series_id": 1}, tmp_path)
    return json.loads((tmp_path / "script.json").read_text(encoding="utf-8"))


def test_one_chapter_that_fails_is_left_out_and_the_rest_of_the_episode_is_made(tmp_path, monkeypatch):
    sj = episode(tmp_path, monkeypatch, {3})
    assert [c["ch"] for c in sj["chapters"]] == [0, 1, 2, 4, 5, 6] and sorted({l["ch"] for l in sj["lines"]}) == [0, 1, 2, 4, 5, 6]
    assert sj["chapters"][0]["title"] == "Chapter 0"


@pytest.mark.parametrize("fail,why", [({0}, "cold open"), ({6}, "cliffhanger"), ({1, 2, 3}, "too many")])
def test_the_cold_open_the_cliffhanger_and_a_mostly_empty_episode_still_fail(tmp_path, monkeypatch, fail, why):
    with pytest.raises(RuntimeError):
        episode(tmp_path, monkeypatch, fail)


# ───────────── the YouTube description of an episode ─────────────
def project_with_times(tmp_path, starts, chs):
    lines = [{"text": f"Line {i}.", "ch": c} for i, c in enumerate(chs)]
    s = {"title": "The Plague: Episode 1", "lines": lines, "sources": [], "series": {"id": 1, "title": "The Plague", "logline": "A city danced.", "ep": 1, "eps": 3, "ep_title": "Dance", "next_title": "Ergot"},
         "chapters": [{"ch": c, "title": t} for c, t in ((0, "Cold open"), (1, "The Heat"), (2, "The Procession"), (3, "The Cause"))]}
    (tmp_path / "script.json").write_text(json.dumps(s))
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "lines.json").write_text(json.dumps({"lines": [{"i": i, "start": t, "end": t + 3} for i, t in enumerate(starts)]}))
    return tmp_path


def test_an_episode_gets_youtube_chapters_and_no_shorts_tag(tmp_path):
    p = project_with_times(tmp_path, [0.3, 40, 95.5, 140, 200, 250, 300, 380], [0, 0, 1, 1, 2, 2, 3, 3])
    m = uploader.build_metadata(p)
    assert "Chapters:\n0:00 Cold open\n1:35 The Heat\n3:20 The Procession\n5:00 The Cause" in m["description"]
    assert "Episode 1 of 3. Next: Ergot." in m["description"] and "shorts" not in m["tags"] and m["title"].startswith("The Plague | Episode 1")


def test_chapters_closer_than_ten_seconds_or_fewer_than_three_are_left_out(tmp_path):
    p = project_with_times(tmp_path, [0.3, 3, 6, 9, 12, 15, 18, 21], [0, 0, 1, 1, 2, 2, 3, 3])
    assert "Chapters:" not in uploader.build_metadata(p)["description"]
    assert uploader.chapter_lines(tmp_path / "nowhere", {"lines": []}) == ""


# ───────────── the engine ─────────────
def test_the_engine_has_fog_and_people_who_swing_their_arms_and_react():
    assert "'fog'" in (CORE / "fx.js").read_text(encoding="utf-8") and "fog" in F.FXS
    film = (CORE / "film.js").read_text(encoding="utf-8")
    assert "swings the arms against the legs" in film and "react to the narrator" in film and "a.legs === 'run' ? 'run' : 'walk'" in film
