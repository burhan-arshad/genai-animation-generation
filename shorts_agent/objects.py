
"""Which drawn object is meant, and is a drawing by the AI good enough to be shown.

The storyboard AI names objects ("dancing shoes", "the old telegram", "a biplane") and may draw its own when the list has none. Two things made strange objects:
  1. a name that is not in the list was dropped, or turned into something unrelated;
  2. a drawing by the AI (loose ovals, no main shape) was shown without any check.
resolve() finds the drawn object that stands for a name (shoes -> shoe, aeroplane -> airplane, 'ergot' -> wheat); blueprint_quality() scores a drawing by the AI and
the film uses a drawn object (or a labelled sign) instead of a drawing that scores too low.
"""
from __future__ import annotations

import difflib
import re

# object -> the words that mean it (the head noun of a name is looked up here). Only objects that exist in the film's library are ever returned.
SYN: dict[str, str] = {
    "house": "house home cottage cabin hut residence mansion apartment dwelling farmhouse bungalow manor villa lodge",
    "shop": "shop store market stall boutique bakery pub tavern inn cafe restaurant saloon",
    "barn": "barn stable shed warehouse granary silo",
    "tent": "tent marquee camp",
    "tree": "tree oak elm maple willow orchard birch",
    "pine": "pine fir spruce evergreen conifer",
    "bush": "bush shrub hedge thicket",
    "fence": "fence railing barrier palisade",
    "lamp": "lamp streetlamp streetlight lamppost gaslight",
    "signpost": "signpost",
    "sign": "sign signboard plaque banner nameplate billboard placard",
    "poster": "poster flyer leaflet handbill notice",
    "crate": "crate box carton parcel package cargo container trunk case",
    "barrel": "barrel cask keg drum tub vat",
    "table": "table counter bench workbench",
    "desk": "desk lectern",
    "chair": "chair stool seat throne armchair",
    "bookshelf": "bookshelf shelf shelves bookcase cabinet cupboard wardrobe",
    "book": "book tome volume textbook bible almanac ledger",
    "openbook": "openbook",
    "diary": "diary journal notebook logbook",
    "scroll": "scroll parchment manuscript codex papyrus certificate document",
    "letter": "letter envelope mail message note telegram memo postcard cable",
    "coin": "coin penny dollar token medal medallion",
    "coins": "coins money cash change",
    "key": "key",
    "bell": "bell",
    "bucket": "bucket pail",
    "shovel": "shovel spade",
    "hammer": "hammer mallet gavel",
    "chisel": "chisel",
    "ladder": "ladder",
    "lightbulb": "lightbulb bulb idea",
    "globe": "globe world",
    "clock": "clock timer",
    "telescope": "telescope binoculars spyglass",
    "podium": "podium stage platform pulpit",
    "flag": "flag pennant standard",
    "ticket": "ticket pass stub",
    "stone_block": "stone boulder rock slab",
    "stone_giant": "giant colossus",
    "pit": "pit hole trench",
    "mound": "mound barrow tumulus",
    "wagon": "wagon cart carriage coach buggy",
    "ship": "ship boat vessel steamer galleon schooner yacht ferry liner brig",
    "train": "train locomotive engine railway",
    "rails": "rails tracks railroad",
    "fire": "fire flame blaze bonfire campfire",
    "smoke": "smoke fume steam",
    "water": "water river lake sea pond",
    "crowd": "crowd mob audience villagers townspeople dancers",
    "rubble": "rubble ruins debris wreckage",
    "sparkle": "sparkle glitter",
    "lifeboat": "lifeboat dinghy raft rowboat canoe",
    "lantern": "lantern",
    "compass": "compass",
    "chest": "chest treasure strongbox coffer",
    "door": "door doorway entrance",
    "painting": "painting portrait artwork canvas frame",
    "magnifier": "magnifier magnifying lens clue",
    "tablet": "tablet stele inscription",
    "candle": "candle",
    "rope": "rope cord",
    "suitcase": "suitcase luggage bag briefcase satchel sack handbag valise pouch",
    "question_mark": "question mystery unknown",
    "hourglass": "hourglass",
    "photograph": "photograph photo snapshot picture",
    "mirror": "mirror",
    "pit_shaft": "shaft mine well",
    "cave": "cave cavern grotto tunnel",
    "lighthouse": "lighthouse beacon",
    "skull": "skull",
    "newspaper": "newspaper paper headline press article magazine",
    "radio": "radio wireless",
    "phone": "phone telephone",
    "camera": "camera",
    "gravestone": "gravestone tombstone headstone grave",
    "footprints": "footprints footprint",
    "hat": "hat cap bowler fedora cylinder",
    "mask": "mask",
    "pocketwatch": "pocketwatch watch",
    "microscope": "microscope",
    # the second library (objectlib.py)
    "shoe": "shoe boot sandal sneaker slipper footwear clog",
    "crown": "crown tiara",
    "gem": "gem jewel diamond gemstone jewelry ring necklace ruby emerald",
    "banknote": "banknote bill",
    "goldbar": "goldbar ingot bullion",
    "bottle": "bottle flask jug jar",
    "vase": "vase urn pot pottery amphora",
    "teacup": "teacup cup mug tea coffee",
    "horse": "horse pony stallion mare steed",
    "dog": "dog hound puppy wolf fox",
    "bird": "bird sparrow crow raven dove seagull eagle owl duck chicken hen",
    "fish": "fish salmon trout shark",
    "bat": "bat",
    "sea_monster": "monster nessie creature serpent beast",
    "airplane": "airplane plane aeroplane aircraft biplane jet airliner",
    "car": "car automobile truck",
    "ufo": "ufo saucer spaceship alien",
    "dish": "dish antenna satellite",
    "rocket": "rocket missile spacecraft",
    "bed": "bed cot bunk",
    "stairs": "stairs staircase steps",
    "window": "window",
    "bridge": "bridge",
    "tower": "tower",
    "church": "church chapel cathedral temple mosque monastery abbey",
    "castle": "castle fort fortress palace",
    "pyramid": "pyramid",
    "statue": "statue bust sculpture monument idol",
    "gravecross": "cross crucifix",
    "coffin": "coffin casket",
    "flower": "flower rose tulip bloom",
    "mushroom": "mushroom toadstool fungus",
    "wheat": "wheat grain corn crop barley rye straw ergot",
    "sword": "sword saber sabre rapier",
    "shield": "shield",
    "quill": "quill pen feather ink",
    "treasure_map": "map chart atlas",
    "fingerprint": "fingerprint",
    "eye": "eye eyes",
}
PHRASES = {"top hat": "hat", "pocket watch": "pocketwatch", "magnifying glass": "magnifier", "light bulb": "lightbulb", "open book": "openbook", "stone giant": "stone_giant", "sea monster": "sea_monster",
           "loch ness monster": "sea_monster", "flying saucer": "ufo", "radio telescope": "dish", "satellite dish": "dish", "gold bar": "goldbar", "treasure map": "treasure_map",
           "finger print": "fingerprint", "tea cup": "teacup", "grave cross": "gravecross", "question mark": "question_mark", "pit shaft": "pit_shaft", "mine shaft": "pit_shaft",
           "money pit": "pit", "stone block": "stone_block", "wanted poster": "poster", "street lamp": "lamp", "book shelf": "bookshelf", "stone tablet": "tablet", "mail sack": "suitcase",
           "ghost ship": "ship", "dancing shoes": "shoe", "wine bottle": "bottle", "message in a bottle": "bottle"}
STOP = set("the a an of in on at to for and or with from old ancient large small big little tiny huge wooden golden gold silver rusty rusted broken mysterious strange vintage antique victorian dancing "
           "iron steel red blue green black white dark lost hidden secret famous original first last final torn burned burnt open closed empty full".split())

SYN.update({
    "ghost": "ghost spirit phantom specter spectre apparition wraith",
    "television": "television tv monitor",
    "tape_recorder": "recorder tape cassette reel dictaphone",
    "flashlight": "flashlight torch",
    "pickaxe": "pickaxe pick mattock",
    "mountain": "mountain peak summit everest alps ridge",
    "bones": "bones bone skeleton remains",
    "shipwreck": "shipwreck wreck wreckage sunken",
    "padlock": "padlock lock locked",
    "dagger": "dagger knife blade stiletto",
    "meteor": "meteor meteorite asteroid comet fireball",
    "mine_entrance": "mine mineshaft tunnel",
    "mine_cart": "minecart",
    "stone_circle": "stonehenge megalith dolmen",
    "mummy": "mummy",
    "sarcophagus": "sarcophagus",
    "runestone": "runestone rune runes",
    "disc": "disc phaistos",
    "dead_tree": "deadtree",
    "haunted_house": "mansion haunted",
    "telegraph_key": "telegraph morse",
    "megaphone": "megaphone loudspeaker bullhorn",
    "bicycle": "bicycle bike cycle",
    "parachute": "parachute skydiver",
    "searchlight": "searchlight spotlight",
    "binoculars": "binoculars",
    "flask": "flask beaker",
    "badge": "badge sheriff",
    "lifebuoy": "lifebuoy lifebelt lifering",
    "folder": "folder file dossier",
    "radio_mast": "mast antenna transmitter",
    "iceberg": "iceberg ice glacier floe icefield",
    "sled": "sled sledge sleigh toboggan",
    "cairn": "cairn",
    "anchor": "anchor",
    "helm": "helm ships_wheel",
    "whale": "whale orca",
    "submarine": "submarine sub uboat",
    "cannon": "cannon artillery",
    "safe": "safe vault strongbox",
    "typewriter": "typewriter",
    "handcuffs": "handcuffs cuffs shackles manacles",
    "microphone": "microphone mic",
    "passport": "passport",
    "backpack": "backpack rucksack knapsack satchel",
    "dice": "dice die",
    "trophy": "trophy cup",
    "ouija": "ouija",
    "balloon": "balloon",
    "blimp": "blimp airship zeppelin dirigible",
    "igloo": "igloo",
    "camp_tent": "campsite",
})
PHRASES.update({"police badge": "badge", "tv set": "television", "reel to reel": "tape_recorder", "tape recorder": "tape_recorder", "dead tree": "dead_tree", "haunted house": "haunted_house",
                "mine cart": "mine_cart", "mine entrance": "mine_entrance", "stone circle": "stone_circle", "phaistos disc": "disc", "radio mast": "radio_mast", "radio tower": "radio_mast",
                "telegraph key": "telegraph_key", "life buoy": "lifebuoy", "life ring": "lifebuoy", "crystal ball": "crystal_ball", "hot air balloon": "balloon", "ship wheel": "helm", "ships wheel": "helm", "steering wheel": "helm", "expedition tent": "camp_tent",
                "canvas tent": "camp_tent", "camp tent": "camp_tent", "polar tent": "camp_tent", "ouija board": "ouija", "iron safe": "safe", "bank vault": "safe", "dog sled": "sled",
                "navy blimp": "blimp", "ghost ship": "ship", "tall ship": "ship", "sailing ship": "ship"})

WORD: dict[str, str] = {}
for _key, _words in SYN.items():
    for _w in _words.split():
        WORD.setdefault(_w, _key)


def tokens(name: str) -> list[str]:
    out = []
    for t in re.findall(r"[a-z]+", str(name or "").lower().replace("_", " ")):
        if len(t) > 3 and t.endswith("ies"):
            t = t[:-3] + "y"
        elif len(t) > 4 and t.endswith("es") and t[:-2] in WORD:
            t = t[:-2]
        elif len(t) > 3 and t.endswith("s") and not t.endswith("ss") and t not in WORD:
            t = t[:-1]
        out.append(t)
    return out


def resolve(name: str, library: set[str] | frozenset[str]) -> tuple[str, float] | None:
    """The drawn object that stands for `name` and how sure that is (1.0 = the name itself). None when nothing in the library is meant."""
    toks = tokens(name)
    if not toks:
        return None
    joined = "_".join(toks)
    if joined in library:
        return joined, 1.0
    for n in (3, 2):
        for i in range(len(toks) - n + 1):
            ph = " ".join(toks[i:i + n])
            if ph in PHRASES and PHRASES[ph] in library:
                return PHRASES[ph], 0.95
    best: tuple[str, float] | None = None
    heads = [t for t in toks if t not in STOP] or toks
    for i, t in enumerate(reversed(heads)):                        # the last word of a name is its noun ("dancing shoes" -> shoes)
        key, score = WORD.get(t), 0.92 - 0.1 * i                   # exact words only: a fuzzy match turned 'lock' into a clock, 'crater' into a crate and 'planet' into an airplane
        if key and key in library and (best is None or score > best[1]):
            best = (key, score)
    return best if best and best[1] >= 0.65 else None


# ───────────── is a drawing by the AI good enough? ─────────────
MIN_QUALITY = 60


def _box(p: dict) -> tuple[float, float, float, float]:
    if p["shape"] in ("poly", "line"):
        xs, ys = [q[0] for q in p["pts"]], [q[1] for q in p["pts"]]
        return min(xs), min(ys), max(xs), max(ys)
    if p["shape"] == "text":
        w = max(1, len(p.get("text") or "x")) * p["h"] * 0.3
        return p["x"] - w / 2, p["y"] - p["h"] / 2, p["x"] + w / 2, p["y"] + p["h"] / 2
    half_w, half_h = (max(p["w"], p["h"]) / 2,) * 2 if p.get("rot") else (p["w"] / 2, p["h"] / 2)
    return p["x"] - half_w, p["y"] - half_h, p["x"] + half_w, p["y"] + half_h


def blueprint_quality(bp: dict) -> tuple[int, str]:
    """0-100 for a drawing by the AI (parts as the film keeps them) and the main reason when it is low."""
    parts = bp.get("parts") or []
    boxes = [_box(p) for p in parts]
    score, why = 100, []

    def hit(pen: int, text: str) -> None:
        nonlocal score
        score -= pen
        why.append(text)

    if len(parts) < 5:
        hit(15, "only %d parts" % len(parts))
    if len(parts) > 16:
        hit(10, "too many parts")
    if not boxes:
        return 0, "no parts"
    x0, y0, x1, y1 = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
    w, h = max(x1 - x0, 1), max(y1 - y0, 1)
    if h < 35 and w < 60:
        hit(30, "tiny")
    if w / h > 4.5 or h / w > 5:
        hit(15, "a strange shape")
    # pieces that touch: loose ovals that float apart are what looks strange
    n, seen, groups = len(boxes), set(), []
    near = lambda a, b: a[0] <= b[2] + 6 and b[0] <= a[2] + 6 and a[1] <= b[3] + 6 and b[1] <= a[3] + 6
    for i in range(n):
        if i in seen:
            continue
        comp, stack = [], [i]
        seen.add(i)
        while stack:
            k = stack.pop()
            comp.append(k)
            for j in range(n):
                if j not in seen and near(boxes[k], boxes[j]):
                    seen.add(j)
                    stack.append(j)
        groups.append(comp)
    biggest = max(len(g) for g in groups)
    if len(groups) > 1 and biggest < 0.7 * n:
        hit(min(45, 30 * (len(groups) - 1)), "loose pieces that do not touch")
    area = lambda b: max(b[2] - b[0], 0) * max(b[3] - b[1], 0)
    if max(area(b) for b in boxes) / max(w * h, 1) < 0.12:
        hit(25, "no main shape")
    round_parts = sum(1 for p in parts if p["shape"] in ("ellipse", "circle"))
    if round_parts / n > 0.75 and not any(p["shape"] == "poly" for p in parts):
        hit(30, "only ovals")
    colors = {p["color"].lower() for p in parts}
    if len(colors) > 7:
        hit(15, "too many colours")
    if len(colors) < 2:
        hit(15, "one colour")
    if any(abs(p["x"]) > 58 or p["y"] < -8 or p["y"] > 140 for p in parts if p["shape"] not in ("poly", "line")):
        hit(15, "parts outside the box")
    return max(0, score), "; ".join(why)

