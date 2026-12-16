"""Layout guard: deterministic repairs for the geometry mistakes an LLM storyboard makes (people standing on each other, people at the edge of the
frame, a ship drawn behind people who then seem to float on the sea, a hook cut in the middle of a word, a "SOLVED" stamp on an unsolved case).

The film engine (engine/styles/film/example/src/core/film.js) already keeps text off faces at draw time; this module fixes the *story data* before it is
written, so the picture is right at the source. Pure Python, no dependencies, no I/O: guard(shots, sets, ...) edits the shot dicts in place and returns
human-readable notes, which filmboard.build() adds to its warnings (and so to the job log)."""
from __future__ import annotations

import re

STAGE_PX = 12                       # one stage percent = 12 world px (film.js: wx = 600 + pct * 12)
DEPTH = (0.86, 1.0, 1.15)           # film.js DEPTH
PERSON_W = 190                      # width of a person at scale 1, in px (head and arms)
EDGE_LO, EDGE_HI = 16.0, 84.0       # people stand inside this part of the stage (the prompt says 15..85)
GAP_SAME, GAP_DEPTH = 17.0, 10.0    # minimum distance between two people (stage percent): same depth / different depth
MAX_ACTORS = 3                      # more people than this become a crowd that nobody can read
SHIP_SIZE = (520, 480)              # PROP_SIZE.ship; the deck line is about 60 px above the origin of the drawing
SHIP_DECK = 60
SHIP_HALF = 0.40                    # the usable half-width of the hull as a share of the ship's width
SHIP_MAX_S = 2.2
SHIP_MIN_S = 1.6                    # with people aboard the ship is at least this big: the masts and sails must stand out above their heads (a person is as tall as a ship at scale 1)
CREW_S = 0.8                        # and the people aboard are a little smaller, as they are next to a big ship

# PROP_SIZE in props.js (width, height); anything else is 300 x 300
PROP_SIZE = {"house": (520, 500), "shop": (560, 430), "barn": (540, 380), "tent": (440, 360), "tree": (300, 520), "pine": (300, 330), "bush": (200, 110),
             "fence": (500, 130), "lamp": (80, 560), "signpost": (230, 330), "sign": (300, 260), "poster": (230, 300), "crate": (140, 140), "barrel": (140, 180),
             "table": (380, 230), "desk": (400, 230), "chair": (120, 300), "bookshelf": (320, 520), "book": (120, 50), "openbook": (220, 140), "scroll": (180, 120),
             "letter": (160, 110), "coin": (100, 100), "coins": (100, 90), "key": (60, 100), "bell": (120, 120), "bucket": (100, 90), "shovel": (70, 420),
             "hammer": (100, 190), "chisel": (16, 150), "ladder": (70, 360), "lightbulb": (112, 160), "globe": (140, 200), "clock": (180, 200),
             "telescope": (300, 200), "podium": (210, 200), "flag": (220, 420), "ticket": (180, 90), "stone_block": (330, 200), "stone_giant": (520, 130),
             "pit": (380, 60), "mound": (340, 100), "wagon": (340, 200), "ship": SHIP_SIZE, "train": (500, 260), "rails": (760, 32), "fire": (200, 100),
             "smoke": (100, 420), "water": (900, 200), "crowd": (740, 260), "rubble": (300, 80), "sparkle": (200, 200)}
# big scenery: it belongs behind the people (depth 0), never in front of them
BACKDROP = {"house", "shop", "barn", "tent", "tree", "pine", "train", "crowd", "bookshelf", "fence", "rails", "water", "smoke"}
# objects that may sit anywhere (flat on the ground or weightless)
FLAT = {"pit", "mound", "rubble", "sparkle", "fire", "water", "rails"}

SOLVED_WORDS = ("SOLVED", "CASE CLOSED", "TRUE", "PROVEN", "EXPLAINED")
OPEN_CUES = ("unsolved", "still unknown", "no one knows", "nobody knows", "never been explained", "never explained", "never found", "remains a mystery",
             "mystery remains", "remain a mystery", "still a mystery", "unanswered", "never solved", "no answer")
SOLVED_CUES = ("was solved", "has been solved", "finally solved", "was explained", "turned out", "was revealed", "was identified", "confessed", "was proven", "was proved")


def cut_words(text, limit: int) -> str:
    """Shortens text to at most `limit` characters at a word boundary (never in the middle of a word: 'COMPASS STAYE'), without a dangling comma or dash.
    A single word longer than the limit is cut hard, because there is no better place."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit]
    if t[limit] != " ":                                   # the limit falls inside a word: go back to the space before it
        sp = cut.rfind(" ")
        cut = cut[:sp] if sp > 0 else cut
    return re.sub(r"[\s,;:\-–—/&]+$", "", cut)


def _w_pct(name: str, s: float, d: float) -> float:
    """width of a prop on the stage, in stage percent"""
    w = PROP_SIZE.get(name, (300, 300))[0] * (s or 1.0) * DEPTH[max(0, min(2, round(d)))]
    return w / STAGE_PX


def _person_pct(a: dict) -> float:
    return PERSON_W * (a.get("s") or 1.0) * DEPTH[max(0, min(2, round(a.get("d", 1))))] / STAGE_PX


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _is_host(a: dict) -> bool:
    return a.get("who") == "hero"


# ───────────── people ─────────────
def cap_actors(shot: dict) -> int:
    """At most MAX_ACTORS story people per shot: the ones that act (talk, beats, walk) stay, the idle ones in the back go first."""
    people = [a for a in shot.get("actors", []) if not _is_host(a)]
    limit = MAX_ACTORS + 1 if any(a.get("legs") in ("dance", "run") for a in people) else MAX_ACTORS     # a dancing or running group may be one larger
    if len(people) <= limit:
        return 0
    score = lambda a: (bool(a.get("talk")) * 3 + bool(a.get("beats")) * 2 + (a.get("x0") != a.get("x1")) * 2 + (a.get("d", 1) >= 1))
    keep = sorted(people, key=score, reverse=True)[:limit]
    drop = [a for a in people if all(a is not k for k in keep)]
    shot["actors"] = [a for a in shot["actors"] if all(a is not d for d in drop)]
    return len(drop)


def _relax(items: list[dict], key: str, fixed: set[int]) -> None:
    """pushes people apart until each pair has its gap; `fixed` people do not move (the others take the whole correction)"""
    for _ in range(8):
        moved = False
        order = sorted(range(len(items)), key=lambda i: items[i][key])
        for p, q in zip(order, order[1:]):
            a, b = items[p], items[q]
            need = max(GAP_SAME if round(a.get("d", 1)) == round(b.get("d", 1)) else GAP_DEPTH, (_person_pct(a) + _person_pct(b)) * 0.36)
            gap = b[key] - a[key]
            if gap >= need - 0.05:
                continue
            deficit = need - gap
            if p in fixed and q in fixed:
                continue
            if p in fixed:
                b[key] += deficit
            elif q in fixed:
                a[key] -= deficit
            else:
                a[key] -= deficit / 2
                b[key] += deficit / 2
            for x in (a, b):
                x[key] = _clamp(x[key], EDGE_LO, EDGE_HI)
            moved = True
        if not moved:
            break


def space_actors(shot: dict) -> int:
    """Keeps the story people inside the frame and apart from each other. The host walks in from outside the frame on purpose, so he is left alone.
    A walk may start outside the frame (an entrance) but ends inside it."""
    people = [a for a in shot.get("actors", []) if not _is_host(a)]
    if not people:
        return 0
    before = [(a["x0"], a["x1"]) for a in people]
    for a in people:
        still = a["x0"] == a["x1"]
        a["x1"] = _clamp(a["x1"], EDGE_LO, EDGE_HI)
        a["x0"] = a["x1"] if still else _clamp(a["x0"], -6.0, 106.0)
    still_ids = {i for i, a in enumerate(people) if a["x0"] == a["x1"]}
    _relax(people, "x0", fixed=set())
    for i in still_ids:                                   # somebody who stands still is at one place, whatever the relaxation did to the start
        people[i]["x1"] = people[i]["x0"]
    _relax(people, "x1", fixed=still_ids)
    for a in people:
        a["x0"], a["x1"] = round(a["x0"], 1), round(a["x1"], 1)
        if a.get("face") and a["x0"] == a["x1"]:
            pass
    return sum(1 for a, b in zip(people, before) if (a["x0"], a["x1"]) != b)


# ───────────── ships and objects ─────────────
def board_ship(shot: dict, sets: dict) -> bool:
    """On a sea set without a deck the people stood in the water in front of a ship that was drawn behind them. The ship is put under them
    (same depth, wide enough, centred on the group) and they are raised onto its deck."""
    st = sets.get(shot.get("set"), {})
    people = [a for a in shot.get("actors", []) if not _is_host(a)]
    ships = [p for p in shot.get("props", []) if p.get("name") == "ship"]
    if not people or not ships or st.get("kind") != "sea" or st.get("deck"):
        return False
    ship = ships[0]
    for a in people:
        a["s"] = round(min(float(a.get("s") or 1.0), CREW_S), 2)
    xs = [v for a in people for v in (a["x0"], a["x1"])]
    lo, hi = min(xs), max(xs)
    need = (hi - lo) + _person_pct(people[0]) + 6
    s = _clamp(max(float(ship.get("s") or 1.0), need * STAGE_PX / SHIP_SIZE[0], SHIP_MIN_S), 0.6, SHIP_MAX_S)
    half = SHIP_SIZE[0] * s * SHIP_HALF / STAGE_PX
    centre = _clamp((lo + hi) / 2, EDGE_LO + half * 0.4, EDGE_HI - half * 0.4)
    ship.update({"d": 1, "s": round(s, 2), "x": round(centre, 1)})
    ship.pop("back", None)
    for a in people:
        a["x0"] = round(_clamp(a["x0"], centre - half + 3, centre + half - 3), 1)
        a["x1"] = round(_clamp(a["x1"], centre - half + 3, centre + half - 3), 1)
        a["d"] = 1
        a["dy"] = -round(SHIP_DECK * s, 1)
    for pr in shot.get("props", []):                          # an object in the hull's span stands on the deck, not in the water in front of the hull
        if pr is not ship and pr.get("name") not in FLAT and pr.get("name") not in BACKDROP and abs(float(pr.get("x", 50)) - centre) <= half:
            pr["d"] = 1
            pr["dy"] = -round(SHIP_DECK * s, 1)
    shot["props"] = [ship] + [pr for pr in shot.get("props", []) if pr is not ship]     # the ship is drawn first, so that nothing is hidden behind it
    return True


def separate_props(shot: dict) -> int:
    """A small object must not sit on a person; big scenery goes behind the people. Moves the object to the nearer free side, or to the back."""
    people = [a for a in shot.get("actors", []) if not _is_host(a)]
    changed = 0
    if not people:
        return 0
    # only the body of a person counts (arms and hands may touch an object), and the core of an object: an overlap of the edges is not a collision
    spans = lambda: [(min(a["x0"], a["x1"]) - _person_pct(a) * 0.28, max(a["x0"], a["x1"]) + _person_pct(a) * 0.28, a) for a in people]
    for p in shot.get("props", []):
        name = p.get("name")
        if name in FLAT or (name == "ship" and any("dy" in a for a in people)):
            continue
        w = _w_pct(name, p.get("s", 1.0), p.get("d", 1)) * 0.84
        x, d = float(p.get("x", 50)), float(p.get("d", 1))
        hit = [(lo, hi, a) for lo, hi, a in spans() if x - w / 2 < hi and x + w / 2 > lo]
        if not hit:
            continue
        if name in BACKDROP or w > 34:                      # scenery: behind everybody
            if d >= 1:
                p["d"] = 0
                changed += 1
            continue
        lo, hi = min(h[0] for h in hit), max(h[1] for h in hit)
        left, right = lo - w / 2 - 1.5, hi + w / 2 + 1.5
        free = [c for c in (left, right) if 6 <= c <= 94 and not any(c - w / 2 < s_hi and c + w / 2 > s_lo for s_lo, s_hi, _ in spans())]
        if free:
            p["x"] = round(min(free, key=lambda c: abs(c - x)), 1)
        else:
            p["d"] = 0
        changed += 1
    return changed


# ───────────── text ─────────────
def fix_stamp(shots: list[dict], narration: str) -> list[str]:
    """A stamp that says SOLVED / TRUE on a story whose narration says it is still open is wrong, and a viewer notices. It becomes UNSOLVED.
    It is left alone when the narration says it was solved (or says nothing either way)."""
    text = (narration or "").lower()
    opened, closed = any(c in text for c in OPEN_CUES), any(c in text for c in SOLVED_CUES)
    notes = []
    for s in shots:
        for c in s.get("callouts", []):
            if c.get("style") == "stamp" and str(c.get("text", "")).strip().upper() in SOLVED_WORDS and opened and not closed:
                notes.append(f"{s.get('id', '?')}: stamp '{c['text']}' contradicts the narration, now UNSOLVED")
                c["text"] = "UNSOLVED"
    return notes


def fix_callout_windows(shot: dict) -> int:
    """A callout that starts in the last half second of its shot cannot be read (the next picture comes): it is dropped. (A callout is drawn only
    inside its own shot, so a long `dur` is harmless and is left alone.)"""
    keep = [c for c in shot.get("callouts", []) if float(c.get("t", shot["at"])) < shot["end"] - 0.5]
    n = len(shot.get("callouts", [])) - len(keep)
    shot["callouts"] = keep
    return n


def guard(shots: list[dict], sets: dict, narration: str = "") -> list[str]:
    """Runs every repair over the shots (in place); returns one note per kind of repair."""
    tot = {"actors": 0, "spaced": 0, "boarded": 0, "props": 0, "callouts": 0}
    for s in shots:
        tot["actors"] += cap_actors(s)
        tot["spaced"] += space_actors(s)
        tot["boarded"] += int(board_ship(s, sets))
        tot["props"] += separate_props(s)
        tot["callouts"] += fix_callout_windows(s)
    notes = []
    if tot["actors"]:
        notes.append(f"layout: {tot['actors']} extra people removed (at most {MAX_ACTORS} per shot)")
    if tot["spaced"]:
        notes.append(f"layout: people moved apart or back into the frame in {tot['spaced']} places")
    if tot["boarded"]:
        notes.append(f"layout: people put on the ship's deck in {tot['boarded']} shots")
    if tot["props"]:
        notes.append(f"layout: {tot['props']} objects moved off the people")
    if tot["callouts"]:
        notes.append(f"layout: {tot['callouts']} callout(s) dropped: they would start in the last half second of their shot")
    notes += fix_stamp(shots, narration)
    return notes


def audit(shots: list[dict]) -> list[str]:
    """What is still wrong after guard(): used by the tests, and as a log line. Empty = clean."""
    out = []
    for s in shots:
        people = [a for a in s.get("actors", []) if not _is_host(a)]
        if len(people) > MAX_ACTORS + (1 if any(a.get("legs") in ("dance", "run") for a in people) else 0):
            out.append(f"{s.get('id', '?')}: {len(people)} people")
        for a in people:
            if a["x1"] < EDGE_LO - 0.01 or a["x1"] > EDGE_HI + 0.01:
                out.append(f"{s.get('id', '?')}: {a['who']} ends outside the frame ({a['x1']})")
        for i, a in enumerate(people):
            for b in people[i + 1:]:
                for k in ("x0", "x1"):
                    if abs(a[k] - b[k]) < GAP_DEPTH - 0.1:
                        out.append(f"{s.get('id', '?')}: {a['who']} and {b['who']} stand on each other")
                        break
    return out
