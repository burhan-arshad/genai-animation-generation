"""The second object library (objectlib2.py) and the object-name matching (objects.py): wrong objects were the problem, so these are checked."""
from shorts_agent import filmboard as F
from shorts_agent import objectlib2, objects

LIB = set(F.PROPS) | set(F.EXTRA_PROPS)
SHAPES = {"rect", "circle", "ellipse", "poly", "line", "text"}


def test_every_new_object_is_in_the_film_and_well_formed():
    assert len(objectlib2.NEW_PROPS) >= 50
    for name, bp in objectlib2.NEW_PROPS.items():
        assert name in F.EXTRA_PROPS and bp["span"] > 0 and bp["parts"]
        for q in bp["parts"]:
            assert q["shape"] in SHAPES
            if q["shape"] == "poly":
                assert len(q["pts"]) >= 3
            if q["shape"] == "line":
                assert len(q["pts"]) >= 2 and q["w"] > 0
            if q["shape"] != "text":                                          # inside the engine's box (98 high, 58 each side), a little room for strokes
                assert -62 <= q["x"] <= 62 and -4 <= q["y"] <= 104


def test_the_drawings_are_good_enough_for_the_quality_check():
    for name, bp in objectlib2.NEW_PROPS.items():
        score, why = objects.blueprint_quality(bp)
        assert score >= objects.MIN_QUALITY, (name, score, why)


def test_a_name_is_never_turned_into_a_similar_looking_wrong_object():
    for word in ("crater", "planet"):                                         # they used to become a crate and an airplane
        assert objects.resolve(word, LIB) is None, word
    assert objects.resolve("lock", LIB)[0] == "padlock"                       # and a lock was a clock


def test_the_new_objects_are_found_by_the_words_of_a_story():
    for word, obj in {"iceberg": "iceberg", "sledge": "sled", "dog sled": "sled", "submarine": "submarine", "uboat": "submarine", "vault": "safe", "airship": "blimp",
                      "rucksack": "backpack", "manacles": "handcuffs", "crystal ball": "crystal_ball", "ship wheel": "helm", "expedition tent": "camp_tent"}.items():
        r = objects.resolve(word, LIB)
        assert r and r[0] == obj, (word, r)


def test_the_words_of_mystery_stories_find_their_objects():
    want = {"ghost": "ghost", "spirit": "ghost", "bones": "bones", "skeleton": "bones", "dagger": "dagger", "knife": "dagger", "tv": "television", "mummy": "mummy", "wreck": "shipwreck",
            "lock": "padlock", "binoculars": "binoculars", "flask": "flask", "everest": "mountain", "meteorite": "meteor", "stonehenge": "stone_circle", "tape recorder": "tape_recorder",
            "police badge": "badge", "haunted house": "haunted_house", "bike": "bicycle", "dossier": "folder", "sword": "sword", "campfire": "fire", "skull": "skull", "lifebelt": "lifebuoy",
            "parachute": "parachute", "mine cart": "mine_cart", "phaistos disc": "disc", "runestone": "runestone", "telegraph": "telegraph_key", "megaphone": "megaphone"}
    for word, obj in want.items():
        r = objects.resolve(word, LIB)
        assert r and r[0] == obj, (word, r)


def test_the_old_objects_still_resolve():
    for word, obj in {"shoes": "shoe", "aeroplane": "airplane", "galleon": "ship", "cottage": "house", "journal": "diary"}.items():
        r = objects.resolve(word, LIB)
        assert r and r[0] == obj, (word, r)
