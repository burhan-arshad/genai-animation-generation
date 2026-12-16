"""Layout guard: the geometry repairs for the film storyboard, and the engine's text placement (JS), checked without rendering."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from shorts_agent import layout_guard as LG

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "engine" / "styles" / "film" / "example"
CORE = EX / "src" / "core"
SEA = {"sea": {"kind": "sea", "deck": False}, "ship": {"kind": "sea", "deck": True}, "land": {"kind": "field", "deck": False}}


def person(who, x0, x1=None, d=1, **kw):
    return {"who": who, "x0": x0, "x1": x0 if x1 is None else x1, "d": d, "face": "r", "mood": "neutral", "arms": {"l": "down", "r": "down"},
            "legs": "stand", "talk": False, "held": {}, "beats": [], **kw}


def shot(actors=(), props=(), callouts=(), set="land", at=0.0, end=4.0, id="S01"):
    return {"id": id, "set": set, "at": at, "end": end, "actors": list(actors), "props": list(props), "callouts": list(callouts)}


# ---- text cut at a word ----
def test_hook_is_cut_at_a_word_not_inside_one():
    assert LG.cut_words("EREBUS VANISHED, COMPASS STAYED", 30) == "EREBUS VANISHED, COMPASS"
    assert LG.cut_words("DID THE COMPASS LIE ABOUT IT?", 26) == "DID THE COMPASS LIE ABOUT"
    assert LG.cut_words("A 10-FOOT STONE MAN?", 30) == "A 10-FOOT STONE MAN?"       # short enough: untouched
    assert LG.cut_words("SUPERCALIFRAGILISTIC", 10) == "SUPERCALIF"             # one long word: cut hard
    assert LG.cut_words("", 30) == "" and LG.cut_words(None, 30) == ""
    assert not LG.cut_words("ONE, TWO, THREE, FOUR, FIVE, SIX", 14).endswith(",")


# ---- people ----
def test_people_standing_on_each_other_are_moved_apart_and_inside_the_frame():
    s = shot([person("a", 50), person("b", 53), person("c", 56)])
    LG.guard([s], SEA)
    xs = sorted(a["x0"] for a in s["actors"])
    assert all(b - a >= LG.GAP_SAME - 0.2 for a, b in zip(xs, xs[1:]))
    assert all(LG.EDGE_LO <= x <= LG.EDGE_HI for x in xs)
    assert not LG.audit([s])


def test_a_person_at_the_edge_is_brought_inside():
    s = shot([person("a", 97), person("b", 3)])
    LG.guard([s], SEA)
    assert all(LG.EDGE_LO <= a["x1"] <= LG.EDGE_HI for a in s["actors"])


def test_an_entrance_may_start_outside_but_ends_inside():
    s = shot([person("a", -20, 40)])
    LG.guard([s], SEA)
    assert s["actors"][0]["x0"] < 0 and s["actors"][0]["x1"] == 40


def test_a_person_who_stands_still_stays_at_one_place():
    s = shot([person("a", 50), person("b", 52, 80)])
    LG.guard([s], SEA)
    a = s["actors"][0]
    assert a["x0"] == a["x1"]


def test_the_host_is_left_alone():
    s = shot([person("hero", -14, 32)])
    LG.guard([s], SEA)
    assert (s["actors"][0]["x0"], s["actors"][0]["x1"]) == (-14, 32)


def test_a_crowd_of_people_is_cut_down_to_the_ones_that_act():
    s = shot([person("a", 20), person("b", 40), person("c", 60, talk=True), person("d", 80, beats=[{"t": 1}]), person("e", 90)])
    LG.guard([s], SEA)
    who = {a["who"] for a in s["actors"]}
    assert len(who) == 3 and {"c", "d"} <= who


def test_a_dancing_group_may_have_four():
    s = shot([person(w, x, legs="dance") for w, x in zip("abcd", (20, 40, 60, 80))])
    LG.guard([s], SEA)
    assert len(s["actors"]) == 4


# ---- ships ----
def test_people_stand_on_the_ship_not_in_the_water():
    s = shot([person("a", 30), person("b", 50), person("c", 70)], [{"name": "ship", "x": 50, "d": 0, "s": 1.0, "move": "none"}], set="sea")
    LG.guard([s], SEA)
    ship = s["props"][0]
    assert ship["d"] == 1 and all(a["d"] == 1 and a["dy"] < 0 for a in s["actors"])
    assert ship["s"] >= LG.SHIP_MIN_S                                  # big enough for its masts to show above the heads
    assert all(x["s"] <= LG.CREW_S for x in s["actors"])               # and the crew is smaller than the ship is big
    half = LG.SHIP_SIZE[0] * ship["s"] * LG.SHIP_HALF / LG.STAGE_PX
    assert all(abs(a["x1"] - ship["x"]) <= half for a in s["actors"])      # all of them are over the hull


def test_objects_in_the_hull_span_stand_on_the_deck_and_the_ship_is_drawn_first():
    s = shot([person("a", 40), person("b", 60)], [{"name": "letter", "x": 50, "d": 1, "s": 1.0}, {"name": "ship", "x": 50, "d": 0, "s": 1.0}, {"name": "iceberg", "x": 92, "d": 0, "s": 1.0}], set="sea")
    LG.guard([s], SEA)
    names = [p["name"] for p in s["props"]]
    letter = next(p for p in s["props"] if p["name"] == "letter")
    assert names[0] == "ship" and letter["dy"] < 0 and "dy" not in next(p for p in s["props"] if p["name"] == "iceberg")


def test_a_ship_on_a_deck_set_or_on_land_is_not_touched():
    for st in ("ship", "land"):
        s = shot([person("a", 40)], [{"name": "ship", "x": 50, "d": 0, "s": 1.0}], set=st)
        LG.guard([s], SEA)
        assert "dy" not in s["actors"][0] and s["props"][0]["d"] == 0


# ---- objects ----
def test_a_small_object_does_not_sit_on_a_person():
    s = shot([person("a", 50)], [{"name": "crate", "x": 50, "d": 1, "s": 1.0}])
    LG.guard([s], SEA)
    p = s["props"][0]
    assert abs(p["x"] - 50) > 8 or p["d"] == 0


def test_big_scenery_goes_behind_the_people():
    s = shot([person("a", 50)], [{"name": "house", "x": 50, "d": 1, "s": 1.0}])
    LG.guard([s], SEA)
    assert s["props"][0]["d"] == 0


# ---- text ----
def test_a_solved_stamp_on_an_open_case_becomes_unsolved():
    c = {"text": "SOLVED", "style": "stamp", "t": 1.0, "dur": 1.5}
    s = shot(callouts=[c])
    notes = LG.guard([s], SEA, "No one knows what happened. The mystery remains.")
    assert c["text"] == "UNSOLVED" and any("UNSOLVED" in n for n in notes)


def test_a_solved_stamp_stays_when_the_story_was_solved_or_says_nothing():
    for text in ("He confessed. The case was solved in 1870.", "A plain story."):
        c = {"text": "SOLVED", "style": "stamp", "t": 1.0, "dur": 1.5}
        LG.guard([shot(callouts=[c])], SEA, text)
        assert c["text"] == "SOLVED"


def test_a_callout_that_cannot_be_read_is_dropped():
    s = shot(callouts=[{"text": "1848", "style": "label", "t": 1.0, "dur": 2.4}, {"text": "LATE", "style": "label", "t": 3.8, "dur": 2.4}], end=4.0)
    LG.guard([s], SEA)
    assert [c["text"] for c in s["callouts"]] == ["1848"]


# ---- the python numbers must match the engine's ----
def test_sizes_match_the_engine():
    props_js = (CORE / "props.js").read_text(encoding="utf-8")
    block = re.search(r"export const PROP_SIZE = \{(.*?)\};", props_js, re.S).group(1)
    js = {k: (int(a), int(b)) for k, a, b in re.findall(r"(\w+): \[(\d+), (\d+)\]", block)}
    assert {k: LG.PROP_SIZE[k] for k in js} == js
    film = (CORE / "film.js").read_text(encoding="utf-8")
    assert re.search(r"const DEPTH = \[0\.86, 1, 1\.15\];", film) and LG.DEPTH == (0.86, 1.0, 1.15)
    assert "wx = (pct) => 600 + pct * 12" in film and LG.STAGE_PX == 12


# ---- the engine: text placement and the audit (needs node; no browser) ----
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_example_film_has_no_layout_problems():
    r = subprocess.run(["node", "tools/layout_audit.mjs"], cwd=EX, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_text_is_moved_off_a_face():
    code = """
import { personBoxes, pickShift, fitX, overlaps, shiftBox } from './src/core/layout.js';
const face = personBoxes(600, 1400, 3, { x: 600, y: 1000, z: 1 }, 1080, 1920);
const box = { x0: 200, x1: 880, y0: face.head.y0 - 40, y1: face.head.y0 + 90 };
const dy = pickShift(box, [{ box: face.upper, w: 3 }, { box: face.head, w: 8 }]);
if (overlaps(shiftBox(box, 0, dy), face.head)) throw new Error('still on the face');
if (fitX({ x0: 700, x1: 1200 }, 1080) >= 0) throw new Error('a box outside the right edge must move left');
console.log('ok');
"""
    r = subprocess.run(["node", "--input-type=module", "-e", code], cwd=EX, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr
