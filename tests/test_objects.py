import pytest

from shorts_agent import filmboard as F, objects
from tests.test_film import good_draft, timing

LIB = F.library()


@pytest.mark.parametrize("name,expect", [
    ("dancing shoes", "shoe"), ("Shoes", "shoe"), ("biplane", "airplane"), ("aeroplane", "airplane"), ("the old telegram", "letter"), ("ergot", "wheat"),
    ("Loch Ness monster", "sea_monster"), ("top hat", "hat"), ("magnifying glass", "magnifier"), ("wanted poster", "poster"), ("pocket watch", "pocketwatch"),
    ("radio telescope", "dish"), ("satellite dish", "dish"), ("church", "church"), ("cathedral", "church"), ("tombstone", "gravestone"), ("mail sack", "suitcase"),
    ("a mysterious golden crown", "crown"), ("lanterns", "lantern"), ("pyramids", "pyramid"), ("sailing ship", "ship"), ("treasure map", "treasure_map"), ("fingerprints", "fingerprint"),
])
def test_a_name_finds_the_object_that_is_meant(name, expect):
    assert objects.resolve(name, LIB)[0] == expect


@pytest.mark.parametrize("name", ["dragon", "justice", "ghost", "", "zxq widget", "the"])
def test_a_name_that_means_nothing_in_the_library_finds_nothing(name):
    assert objects.resolve(name, LIB) is None


def test_only_objects_of_the_library_are_returned():
    assert objects.resolve("shoes", LIB - {"shoe"}) is None and objects.resolve("shoes", LIB)[0] == "shoe"


def test_the_word_list_and_the_library_agree():
    assert set(objects.SYN) <= set(LIB)
    missing = sorted(LIB - set(objects.SYN))
    assert not missing, f"no words for: {missing}"
    for k in objects.SYN:
        assert objects.resolve(k, LIB)[0] == k, k


def test_canon_uses_the_resolver():
    assert F.canon("dancing shoes") == "shoe" and F.canon("tower") == "tower" and F.canon("map") == "treasure_map" and F.canon("flurb") == "flurb" and F.canon("house") == "house"


# ───────────── drawings by the AI ─────────────
def part(shape, x, y, w, h, color, pts=()):
    return {"shape": shape, "x": x, "y": y, "w": w, "h": h, "rot": 0, "color": color, "text": "", "pts": [list(p) for p in pts]}


SHOES_BLOBS = {"name": "dancing_shoes", "span": 300, "parts": [part("ellipse", -22, 20, 36, 18, "#6B3A22"), part("rect", -22, 34, 10, 8, "#E8D9A8"), part("ellipse", 22, 20, 36, 18, "#6B3A22"), part("rect", 22, 34, 10, 8, "#E8D9A8")]}
LOOSE_OVALS = {"name": "thing", "span": 300, "parts": [part("ellipse", -40, 20, 20, 14, "#8C5A3A"), part("ellipse", 40, 90, 20, 14, "#C8952F"), part("ellipse", -30, 60, 16, 12, "#4E8A55"),
                                                       part("circle", 30, 30, 14, 14, "#C8283A"), part("ellipse", 0, 110, 18, 12, "#3A5FA8"), part("ellipse", 10, 5, 12, 9, "#2B2A33")]}
GOOD = {"name": "gramophone", "span": 300, "parts": [part("rect", 0, 10, 60, 10, "#6B422B"), part("rect", 0, 30, 12, 30, "#C8952F"), part("circle", 0, 50, 30, 30, "#2B2A33"), part("rect", 0, 62, 50, 6, "#C8952F"),
                                                    part("poly", 0, 0, 1, 1, "#E2B33C", [(-20, 62), (20, 62), (30, 100), (-30, 100)]), part("rect", 0, 28, 40, 24, "#8C5A3A")]}


def test_the_drawings_of_the_library_are_all_good_enough():
    for name, bp in F.EXTRA_PROPS.items():
        if name == "footprints":                      # a pattern of prints on the ground, not an object: the gate is for the drawings of the AI
            continue
        q, why = objects.blueprint_quality(bp)
        assert q >= objects.MIN_QUALITY, f"{name}: {q} ({why})"


def test_a_drawing_with_loose_ovals_is_rejected_and_a_drawing_of_connected_shapes_is_accepted():
    assert objects.blueprint_quality(SHOES_BLOBS)[0] < objects.MIN_QUALITY and "loose" in objects.blueprint_quality(SHOES_BLOBS)[1]
    q, why = objects.blueprint_quality(LOOSE_OVALS)
    assert q < objects.MIN_QUALITY and "only ovals" in why
    assert objects.blueprint_quality(GOOD)[0] >= objects.MIN_QUALITY


def test_one_colour_and_a_tiny_drawing_score_low():
    one = {"parts": [dict(p, color="#8C5A3A") for p in GOOD["parts"]]}
    assert "one colour" in objects.blueprint_quality(one)[1]
    tiny = {"parts": [part("rect", 0, 5, 10, 8, "#8C5A3A"), part("rect", 0, 10, 8, 6, "#C8952F"), part("rect", 2, 8, 6, 6, "#2B2A33"), part("rect", 0, 7, 9, 5, "#E8D9A8"), part("rect", 1, 6, 5, 5, "#C8283A")]}
    assert "tiny" in objects.blueprint_quality(tiny)[1]


# ───────────── in the film ─────────────
def test_a_bad_drawing_is_replaced_by_the_object_that_is_meant():
    d = good_draft(custom_props=[SHOES_BLOBS])
    d.shots[0].props[0].name = "dancing_shoes"
    story, problems, warns = F.build(d, timing())
    assert "dancing_shoes" not in story["custom"] and any(p["name"] == "shoe" for s in story["shots"] for p in s["props"])
    assert any("dancing_shoes" in w and "looked wrong" in w and "'shoe' is used instead" in w for w in warns)


def test_a_bad_drawing_of_something_unknown_becomes_a_sign_with_its_name():
    bad = dict(LOOSE_OVALS, name="zxq_widget")
    d = good_draft(custom_props=[bad])
    d.shots[0].props[0].name = "zxq_widget"
    story, problems, warns = F.build(d, timing())
    props = [p for s in story["shots"] for p in s["props"]]
    assert "zxq_widget" not in story["custom"] and any(p["name"] == "signpost" and p["text"] == "ZXQ WIDGET" for p in props)
    assert any("a sign with its name is used instead" in w for w in warns)


def test_a_good_drawing_is_kept_and_a_name_in_a_shot_is_resolved():
    d = good_draft(custom_props=[GOOD])
    d.shots[0].props[0].name = "gramophone"
    d.shots[1].props[0].name = "Dancing Shoes"
    story, _, warns = F.build(d, timing())
    names = {p["name"] for s in story["shots"] for p in s["props"]}
    assert "gramophone" in story["custom"] and {"gramophone", "shoe"} <= names and not any("looked wrong" in w for w in warns)


def test_the_ai_is_told_to_use_the_library_first():
    import inspect
    src = inspect.getsource(F)
    assert "BEFORE YOU DRAW" in src and "never more than 2 in a film" in src


def test_the_library_has_the_new_objects_and_the_ai_is_shown_all_of_them():
    from shorts_agent import objectlib
    assert len(objectlib.NEW_PROPS) >= 38 and set(objectlib.NEW_PROPS) <= LIB and len(F.EXTRA_PROPS) >= 60
    for n, bp in objectlib.NEW_PROPS.items():                                    # inside the engine's box, as the blueprint rules of the film demand
        assert bp["span"] >= 20 and all(abs(p["x"]) <= 60 for p in bp["parts"] if p["shape"] != "poly") and objectlib.top(bp["parts"]) <= 100, n
