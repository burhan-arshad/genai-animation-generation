import shutil
import subprocess

import pytest

from shorts_agent.config import REPO

CORE = REPO / "engine" / "styles" / "film" / "example" / "src" / "core"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@pytest.mark.parametrize("name", ["film", "people", "props", "worlds", "timing"])
def test_the_film_modules_parse(tmp_path, name):
    f = tmp_path / f"{name}.mjs"
    f.write_text((CORE / f"{name}.js").read_text(encoding="utf-8"), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_every_prop_is_finished_except_the_soft_ones():
    props = (CORE / "props.js").read_text(encoding="utf-8")
    assert props.count("finished(g, name, o, custom, (c)") == 2          # the built-in props and the custom blueprints both go through it
    flat = props.split("const FLAT = new Set([")[1].split("]")[0]
    for soft in ("fire", "smoke", "sparkle", "water", "crowd"):
        assert f"'{soft}'" in flat
    moving = props.split("const MOVING = new Set([")[1].split("]")[0]
    for m in ("tree", "pine", "clock", "flag", "ship", "train"):
        assert f"'{m}'" in moving                                                          # drawn from the clock: never cached as a picture


def test_the_sets_have_ground_detail_lights_and_a_decorated_study():
    w = (CORE / "worlds.js").read_text(encoding="utf-8")
    for fn in ("groundDetail", "glowLayer", "studyDetail", "roomExtras", "wires", "farShip", "foregroundLow"):
        assert f"function {fn}(" in w, fn
    assert "add(studyDetail(groundY))" in w and "add(glowLayer(pal, time, groundY, 'street'))" in w


def test_dancing_is_a_pose_of_the_engine_and_of_the_storyboard():
    people = (CORE / "people.js").read_text(encoding="utf-8")
    film = (CORE / "film.js").read_text(encoding="utf-8")
    assert "legs === 'dance'" in people and "a.legs === 'dance'" in film
    from shorts_agent import filmboard as F
    assert "run, dance" in (REPO / "shorts_agent" / "filmboard.py").read_text(encoding="utf-8") and F._pick("dance", ["stand", "sit", "walk", "run", "dance"], "stand") == "dance"


def _actor(who, x):
    a = __import__("shorts_agent.filmboard", fromlist=["x"])._actor(who, x)
    a["arms"] = {"l": "down", "r": "down"}
    return a


def test_the_same_line_up_in_shot_after_shot_is_staged_again():
    from shorts_agent import filmboard as F
    shots = [F._shot(i, "", "town", "wide", "static", 50, actors=[_actor(w, x) for w, x in zip("abcd", (24, 42, 60, 78))]) for i in range(6)]
    other = F._shot(6, "", "town", "wide", "static", 50, actors=[_actor("a", 50)])
    assert F.vary_staging(shots + [other]) == 5
    assert [a["x0"] for a in shots[0]["actors"]] == [24, 42, 60, 78]                       # the first shot of a run is left as the AI made it
    for s in shots[1:]:
        xs = [a["x0"] for a in s["actors"]]
        assert xs != [24, 42, 60, 78] and xs == sorted(xs) and all(b - a >= 12 for a, b in zip(xs, xs[1:])) and 5 <= min(xs) and max(xs) <= 95      # nobody walks into a neighbour
    assert any(a["legs"] == "walk" and a["x1"] != a["x0"] for s in shots for a in s["actors"])
    assert any(a["arms"]["r"] != "down" for s in shots[1:] for a in s["actors"])
    assert other["actors"][0]["x0"] == 50                                                    # a different line-up is not touched


def test_a_custom_object_is_drawn_from_a_recipe():
    text = (REPO / "shorts_agent" / "filmboard.py").read_text(encoding="utf-8")
    assert "HOW TO DRAW ONE" in text and "a shoe = a poly sole" in text


def test_there_are_new_objects_a_forest_and_a_graveyard():
    from shorts_agent import filmboard as F
    for n in ("skull", "newspaper", "radio", "phone", "camera", "gravestone", "footprints", "hat", "mask", "diary", "pocketwatch", "microscope"):
        assert n in F.EXTRA_PROPS and F.canon(n) == n
    assert F.canon("telephone") == "phone" and F.canon("top hat") == "hat" and F.canon("tombstone") == "gravestone" and F.canon("newspaper") == "newspaper"
    for n in ("skull", "camera", "pocketwatch", "microscope"):                     # drawn inside the 100 unit box of the engine
        assert F._top(F.EXTRA_PROPS[n]["parts"]) <= 100
    assert "forest" in F.SET_KINDS and "graveyard" in F.SET_KINDS
    w = (CORE / "worlds.js").read_text(encoding="utf-8")
    assert "'forest', 'graveyard'" in w and "function treeBand(" in w and "function graves(" in w and "function mistLayer(" in w


def test_the_mouth_has_shapes_for_the_vowels():
    assert "vis: sp ? sp.vis : ''" in (CORE / "film.js").read_text(encoding="utf-8")
    p = (CORE / "people.js").read_text(encoding="utf-8")
    assert "st.vis === 'O'" in p and "st.vis !== 'M'" in p
