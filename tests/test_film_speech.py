import json
import shutil
import subprocess

import pytest

from shorts_agent.config import REPO

TIMING = REPO / "engine" / "styles" / "film" / "example" / "src" / "core" / "timing.js"
WORDS = [{"w": "And", "line": 0, "s": 1.0, "e": 1.2}, {"w": "ridiculous.", "line": 0, "s": 1.3, "e": 1.9}, {"w": "cigar", "line": 1, "s": 3.0, "e": 3.3}]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def run(tmp_path, words, times):
    (tmp_path / "timing.mjs").write_text(TIMING.read_text(encoding="utf-8"), encoding="utf-8")
    js = ("import { T, speech } from './timing.mjs'; T.words = %s; console.log(JSON.stringify(%s.map((t) => speech(t))));" % (json.dumps(words), json.dumps(times)))
    (tmp_path / "run.mjs").write_text(js, encoding="utf-8")
    return json.loads(subprocess.run(["node", "run.mjs"], cwd=tmp_path, capture_output=True, text=True, check=True).stdout)


def test_the_mouth_follows_the_real_words(tmp_path):
    before, inside, gap, stressed_late = run(tmp_path, WORDS, [0.5, 1.1, 2.5, 3.15])
    assert before["open"] == 0 and before["accent"] == 0 and before["energy"] == 0
    assert inside["open"] > 0.2                       # open while a word is spoken
    assert gap["open"] == 0 and gap["accent"] == 0     # closed between the words
    assert stressed_late["open"] > 0.2


def test_a_stressed_word_gives_a_nod_and_a_gesture_that_fade(tmp_path):
    on, later, far = run(tmp_path, WORDS, [1.45, 1.9, 2.9])
    assert on["accent"] > 0.3 and on["energy"] > later["energy"] > far["energy"]
    assert on["accent"] > later["accent"] and far["accent"] == 0
    assert all(0 <= r["mix"] <= 1 and 0 <= r["open"] <= 1 and r["accent"] <= 1.8 for r in (on, later, far))


def test_without_word_timing_there_is_no_speech(tmp_path):
    assert run(tmp_path, [], [1.0]) == [None]


def test_the_mouth_shape_follows_the_vowel_of_the_word(tmp_path):
    words = [{"w": "cigar", "line": 0, "s": 3.0, "e": 3.6}, {"w": "moon", "line": 0, "s": 4.0, "e": 4.5}]
    first, second, start_m, later_m, gap = run(tmp_path, words, [3.1, 3.5, 4.02, 4.3, 3.8])
    assert first["vis"] == "E" and second["vis"] == "A"                       # c-i-gar: wide and flat, then wide open
    assert start_m["vis"] == "M" and later_m["vis"] == "O"                    # m: lips closed, then the round oo
    assert gap["vis"] == ""
