
"""Film storyboard: the LLM directs a cinematic short (cast, sets, objects, shots with acting) as plain data; this module checks it,
resolves every spoken word to a time, adds the host's intro and outro, and writes data/story.json for the 'film' engine.
build_shots / sync_overlay / contact_sheet are the entry points used by pipeline.py and preview.py; a niche whose engine is not 'film'
is passed on to the old Tall Tale storyboard (storyboard_agent.py), so both engines keep working."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from pydantic import BaseModel

from . import brand, layout_guard, learning, pacing, styles
from .config import SKILL_DIR
from .director import Timing
from .gemini_voice import MOOD_FOR, load_plan
from .llm import generate_structured

# ───────────── vocabulary (the engine's names: see engine/styles/film/example/src/core/*.js) ─────────────
PROPS = ["house", "shop", "barn", "tent", "tree", "pine", "bush", "fence", "lamp", "signpost", "sign", "poster", "crate", "barrel", "table", "desk",
         "chair", "bookshelf", "book", "openbook", "scroll", "letter", "coin", "coins", "key", "bell", "bucket", "shovel", "hammer", "chisel", "ladder",
         "lightbulb", "globe", "clock", "telescope", "podium", "flag", "ticket", "stone_block", "stone_giant", "pit", "mound", "wagon", "ship", "train",
         "rails", "fire", "smoke", "water", "crowd", "rubble", "sparkle"]
ARMS = ["down", "hip", "present", "point", "point_up", "wave", "both_up", "chin", "cheeks", "shrug", "hold", "reach", "cross", "clap"]
BOTH_ARMS = {"both_up", "cheeks", "shrug", "clap", "cross"}
MOODS = ["neutral", "happy", "smug", "laugh", "shock", "worried", "angry", "sad", "sly", "proud", "tired", "dizzy", "think"]
HATS = ["none", "cap", "tophat", "bowler", "crown", "helmet", "bonnet", "turban", "beret", "sailor"]
HAIRS = ["messy", "side", "curly", "short", "bald", "long", "bun"]
NECKS = ["none", "scarf", "bowtie", "tie", "collar"]
PATTERNS = ["plain", "vest", "stripes", "check", "apron", "overalls"]
EXTRAS = ["glasses", "blush", "mustache", "beard", "freckles", "monocle"]
SKINS = ["#E0A97A", "#F1C9A0", "#C98B5E", "#9C6240", "#6F4430"]
SET_KINDS = ["field", "street", "room", "city", "sea", "desert", "mountain", "forest", "graveyard", "map", "card"]
TIMES = ["day", "dusk", "night", "dawn", "sepia", "storm"]
CAMERAS = ["static", "push_in", "pull_out", "pan_left", "pan_right", "drift", "crane_down", "crane_up", "punch_in", "handheld"]
FRAMINGS = ["establishing", "wide", "full", "medium", "close", "extreme_close"]
TRANSITIONS = ["cut", "fade", "dissolve", "whip", "wipe", "flash", "iris"]
EFFECTS = ["none", "shake", "quake", "flash", "storm", "dutch"]
FXS = ["none", "dust", "rain", "snow", "embers", "confetti", "leaves", "fireflies", "fog"]
ACTS = ["", "jump", "shake", "bow", "pop", "nod"]
MOVES = ["pop", "rise", "drop", "slide_l", "slide_r", "grow", "shake", "spin", "none"]
STYLES_C = ["label", "pop", "stamp"]
SHAPES = ["rect", "circle", "ellipse", "poly", "line", "text"]
MAX_SHOT = 6.2
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MOTION_CYCLE = ["drop", "rise", "slide_l", "slide_r", "grow", "shake"]
CAM_CYCLE = ["push_in", "pan_right", "pull_out", "pan_left", "drift", "crane_down"]
FRAME_CYCLE = ["wide", "medium", "full"]
ARM_CYCLE = ["present", "point", "chin", "hip"]

# ───────────── extra objects for mysteries, drawn from plain shapes: the AI does not have to design them ─────────────
def _part(shape, x, y, w, h, color, rot=0, text="", pts=()):
    return {"shape": shape, "x": x, "y": y, "w": w, "h": h, "rot": rot, "color": color, "text": text, "pts": [list(p) for p in pts]}


def _rect(x, y, w, h, c):
    return _part("rect", x, y, w, h, c)


def _ell(x, y, w, h, c):
    return _part("ellipse", x, y, w, h, c)


def _disc(x, y, d, c):
    return _part("circle", x, y, d, d, c)


def _poly(pts, c):
    return _part("poly", 0, 0, 1, 1, c, pts=pts)


EXTRA_PROPS = {
    "lifeboat": {"name": "lifeboat", "span": 320, "parts": [
        _poly([(-50, 32), (-42, 10), (-28, 0), (28, 0), (42, 10), (50, 32)], "#8C5A3A"), _rect(0, 32, 100, 6, "#C8A06A"), _rect(0, 18, 82, 5, "#F4EAD0"),
        _rect(-16, 40, 5, 12, "#6B422B"), _rect(16, 40, 5, 12, "#6B422B"), _poly([(20, 36), (24, 36), (44, 78), (40, 78)], "#6B422B")]},
    "lantern": {"name": "lantern", "span": 120, "parts": [
        _rect(0, 96, 6, 8, "#3A3F4A"), _poly([(-24, 84), (24, 84), (14, 98), (-14, 98)], "#3A3F4A"), _rect(0, 50, 40, 64, "#3A3F4A"),
        _rect(0, 50, 30, 54, "#FFD35A"), _rect(0, 16, 46, 8, "#3A3F4A")]},
    "compass": {"name": "compass", "span": 110, "parts": [
        _disc(0, 50, 90, "#C8952F"), _disc(0, 50, 76, "#F4EAD0"), _poly([(0, 50), (-6, 50), (0, 86), (6, 50)], "#C8283A"),
        _poly([(0, 50), (-6, 50), (0, 14), (6, 50)], "#2B2A33"), _disc(0, 50, 8, "#2B2A33"), _part("text", 0, 70, 10, 12, "#2B2A33", text="N")]},
    "chest": {"name": "chest", "span": 220, "parts": [
        _rect(0, 24, 90, 48, "#8C5A3A"), _rect(0, 60, 90, 22, "#6B422B"), _rect(-28, 40, 8, 70, "#C8952F"), _rect(28, 40, 8, 70, "#C8952F"),
        _rect(0, 48, 14, 16, "#E2B33C"), _disc(0, 50, 5, "#2B2A33")]},
    "door": {"name": "door", "span": 170, "parts": [
        _rect(0, 50, 50, 100, "#4A3424"), _rect(0, 50, 42, 92, "#8C5A3A"), _rect(0, 72, 28, 28, "#7A4C30"), _rect(0, 28, 28, 28, "#7A4C30"),
        _disc(14, 48, 7, "#E2B33C")]},
    "painting": {"name": "painting", "span": 200, "parts": [
        _rect(0, 50, 90, 66, "#C8952F"), _rect(0, 50, 80, 56, "#2F4A6B"), _poly([(-40, 22), (-12, 42), (10, 28), (28, 40), (40, 30), (40, 22)], "#1B2A3F"),
        _disc(-22, 66, 14, "#F4EAD0"), _rect(-30, 8, 6, 16, "#6B422B"), _rect(30, 8, 6, 16, "#6B422B")]},
    "magnifier": {"name": "magnifier", "span": 150, "parts": [
        _poly([(12, 38), (18, 44), (42, 14), (34, 8)], "#6B422B"), _disc(-8, 62, 56, "#C8952F"), _disc(-8, 62, 46, "#BFE3F2"), _ell(-18, 74, 14, 8, "#FFFFFF")]},
    "tablet": {"name": "tablet", "span": 150, "parts": [
        _rect(0, 40, 56, 80, "#B9B4A6"), _ell(0, 80, 56, 36, "#B9B4A6"), _rect(0, 66, 34, 4, "#8A8578"), _rect(0, 54, 34, 4, "#8A8578"),
        _rect(0, 42, 34, 4, "#8A8578"), _rect(0, 30, 24, 4, "#8A8578"), _disc(0, 78, 12, "#8A8578")]},
    "candle": {"name": "candle", "span": 90, "parts": [
        _rect(0, 6, 40, 8, "#C8952F"), _rect(0, 30, 16, 44, "#F4EAD0"), _rect(0, 53, 2, 6, "#2B2A33"), _ell(0, 62, 10, 16, "#FFB02E"), _ell(0, 60, 5, 9, "#FFE680")]},
    "rope": {"name": "rope", "span": 150, "parts": [
        _ell(0, 16, 90, 30, "#B5885A"), _ell(0, 18, 64, 20, "#8C5A3A"), _ell(0, 19, 34, 10, "#B5885A"), _poly([(30, 10), (48, 4), (50, 8), (34, 16)], "#B5885A")]},
    "suitcase": {"name": "suitcase", "span": 170, "parts": [
        _rect(0, 28, 80, 56, "#6B422B"), _rect(-22, 28, 6, 56, "#3A2A1C"), _rect(22, 28, 6, 56, "#3A2A1C"), _rect(0, 62, 26, 5, "#3A2A1C"),
        _rect(-14, 48, 8, 6, "#E2B33C"), _rect(14, 48, 8, 6, "#E2B33C")]},
    "question_mark": {"name": "question_mark", "span": 130, "parts": [
        _part("text", 0, 8, 10, 92, "#E2B33C", text="?"), _disc(0, 4, 6, "#B8872A"), _rect(0, 2, 20, 3, "#2B2A33")]},
    "hourglass": {"name": "hourglass", "span": 110, "parts": [
        _rect(0, 92, 50, 8, "#6B422B"), _rect(0, 8, 50, 8, "#6B422B"), _poly([(-22, 88), (22, 88), (3, 50), (-3, 50)], "#BFE3F2"),
        _poly([(-3, 50), (3, 50), (22, 12), (-22, 12)], "#BFE3F2"), _poly([(-14, 84), (14, 84), (3, 66), (-3, 66)], "#E2B33C"),
        _poly([(-18, 12), (18, 12), (8, 26), (-8, 26)], "#E2B33C"), _rect(0, 40, 2, 24, "#E2B33C")]},
    "photograph": {"name": "photograph", "span": 160, "parts": [
        _rect(0, 50, 80, 96, "#F4EAD0"), _rect(0, 52, 68, 76, "#3A3F4A"), _poly([(-14, 20), (14, 20), (10, 52), (4, 72), (0, 78), (-4, 72), (-10, 52)], "#D8DCE6"),
        _disc(0, 80, 12, "#D8DCE6"), _rect(0, 7, 40, 4, "#8A8578")]},
    "mirror": {"name": "mirror", "span": 170, "parts": [
        _ell(0, 52, 62, 92, "#C8952F"), _ell(0, 52, 52, 82, "#BFE3F2"), _poly([(-18, 70), (-8, 80), (-14, 38)], "#FFFFFF"), _rect(0, 4, 30, 8, "#6B422B"), _rect(0, 8, 8, 14, "#6B422B")]},
    "pit_shaft": {"name": "pit_shaft", "span": 240, "parts": [
        _rect(0, 45, 90, 90, "#6B4B2E"), _rect(0, 45, 40, 90, "#1B1612"), _rect(0, 20, 40, 5, "#C8A06A"), _rect(0, 40, 40, 5, "#C8A06A"),
        _rect(0, 60, 40, 5, "#C8A06A"), _rect(0, 80, 40, 5, "#C8A06A"), _rect(0, 96, 100, 8, "#5FA83E")]},
    "cave": {"name": "cave", "span": 260, "parts": [
        _poly([(-50, 0), (-46, 40), (-30, 74), (-8, 92), (14, 90), (36, 70), (48, 36), (50, 0)], "#6B6A72"),
        _poly([(-26, 0), (-24, 30), (-10, 52), (6, 54), (20, 32), (26, 0)], "#14121A"), _ell(0, 16, 40, 18, "#2A2733")]},
    "lighthouse": {"name": "lighthouse", "span": 300, "parts": [
        _poly([(-18, 0), (18, 0), (10, 70), (-10, 70)], "#F4EAD0"), _rect(0, 20, 30, 10, "#C8283A"), _rect(0, 46, 22, 10, "#C8283A"), _rect(0, 72, 26, 5, "#3A3F4A"),
        _rect(0, 82, 16, 12, "#FFD35A"), _poly([(-12, 88), (0, 100), (12, 88)], "#3A3F4A")]},

}
EXTRA_PROPS.update({                                    # a second set of ready-made objects: clues, evidence and relics of a mystery
    "skull": {"name": "skull", "span": 120, "parts": [
        _ell(0, 74, 72, 66, "#EDE6D6"), _rect(0, 38, 42, 22, "#E2DACA"), _ell(-15, 72, 20, 22, "#2B2A33"), _ell(15, 72, 20, 22, "#2B2A33"),
        _poly([(0, 58), (-6, 46), (6, 46)], "#2B2A33"), _rect(-12, 30, 4, 12, "#2B2A33"), _rect(0, 30, 4, 12, "#2B2A33"), _rect(12, 30, 4, 12, "#2B2A33"),
        _ell(-26, 58, 10, 18, "#D8CFBC"), _ell(26, 58, 10, 18, "#D8CFBC")]},
    "newspaper": {"name": "newspaper", "span": 130, "parts": [
        _rect(0, 66, 92, 118, "#E8E2D0"), _rect(0, 112, 76, 14, "#2B2A33"), _rect(-18, 84, 34, 30, "#8A8578"), _rect(24, 90, 28, 4, "#5A564C"),
        _rect(24, 80, 28, 4, "#5A564C"), _rect(24, 70, 28, 4, "#5A564C"), _rect(0, 52, 70, 4, "#5A564C"), _rect(0, 42, 70, 4, "#5A564C"), _rect(0, 32, 70, 4, "#5A564C"),
        _rect(0, 22, 46, 4, "#5A564C")]},
    "radio": {"name": "radio", "span": 120, "parts": [
        _rect(0, 52, 104, 74, "#8C5A3A"), _rect(0, 52, 96, 66, "#6B422B"), _rect(-18, 50, 50, 50, "#C8A06A"), _rect(-18, 62, 42, 3, "#6B422B"), _rect(-18, 50, 42, 3, "#6B422B"),
        _rect(-18, 38, 42, 3, "#6B422B"), _disc(30, 64, 26, "#F4EAD0"), _rect(30, 64, 2, 16, "#2B2A33"), _disc(30, 36, 14, "#E2B33C"), _poly([(40, 90), (44, 90), (66, 128), (62, 128)], "#3A3F4A")]},
    "phone": {"name": "phone", "span": 130, "parts": [
        _ell(0, 12, 64, 22, "#2B2A33"), _rect(0, 62, 8, 96, "#C8952F"), _disc(0, 112, 28, "#2B2A33"), _rect(26, 78, 9, 34, "#2B2A33"),
        _ell(26, 98, 20, 14, "#2B2A33"), _ell(26, 60, 20, 14, "#2B2A33"), _rect(0, 36, 22, 10, "#C8952F")]},
    "camera": {"name": "camera", "span": 150, "parts": [
        _poly([(-4, 62), (4, 62), (-34, 2), (-42, 2)], "#6B422B"), _poly([(-4, 62), (4, 62), (34, 2), (42, 2)], "#6B422B"), _rect(0, 30, 6, 60, "#6B422B"),
        _rect(0, 98, 76, 52, "#3A3F4A"), _rect(0, 98, 66, 42, "#2B2A33"), _disc(0, 98, 36, "#C8952F"), _disc(0, 98, 28, "#BFE3F2"), _disc(-5, 103, 9, "#FFFFFF"),
        _rect(24, 128, 14, 8, "#E2B33C")]},
    "gravestone": {"name": "gravestone", "span": 150, "parts": [
        _rect(0, 6, 76, 12, "#7A7A86"), _rect(0, 50, 58, 90, "#9A9AA6"), _ell(0, 96, 58, 44, "#9A9AA6"), _rect(0, 100, 6, 30, "#6E6E7A"), _rect(0, 108, 22, 6, "#6E6E7A"),
        _rect(0, 66, 30, 3, "#6E6E7A"), _rect(0, 56, 30, 3, "#6E6E7A"), _rect(0, 46, 22, 3, "#6E6E7A"), _poly([(-44, 12), (-38, 28), (-32, 12)], "#4E8A55"), _poly([(30, 12), (36, 24), (42, 12)], "#4E8A55")]},
    "footprints": {"name": "footprints", "span": 170, "parts": [                      # flat and wide: drawn in the 100 unit box as it is (not normalised)
        _ell(-34, 14, 13, 23, "#6B4B2E"), _disc(-38, 29, 4, "#6B4B2E"), _disc(-34, 31, 4, "#6B4B2E"), _disc(-30, 29, 4, "#6B4B2E"),
        _ell(0, 22, 13, 23, "#6B4B2E"), _disc(-4, 37, 4, "#6B4B2E"), _disc(0, 39, 4, "#6B4B2E"), _disc(4, 37, 4, "#6B4B2E"),
        _ell(34, 12, 13, 23, "#6B4B2E"), _disc(30, 27, 4, "#6B4B2E"), _disc(34, 29, 4, "#6B4B2E"), _disc(38, 27, 4, "#6B4B2E")]},
    "hat": {"name": "hat", "span": 110, "parts": [
        _ell(0, 14, 96, 20, "#2B2A33"), _rect(0, 58, 54, 70, "#2B2A33"), _ell(0, 93, 54, 12, "#3A3A46"), _rect(0, 32, 54, 12, "#8C2F3A"), _rect(-16, 60, 6, 50, "#3A3A46")]},
    "mask": {"name": "mask", "span": 130, "parts": [
        _ell(0, 64, 76, 100, "#F4EAD0"), _ell(-18, 76, 24, 14, "#2B2A33"), _ell(18, 76, 24, 14, "#2B2A33"), _poly([(0, 66), (-7, 46), (7, 46)], "#D8CFBC"),
        _poly([(-20, 32), (0, 24), (20, 32), (0, 38)], "#C8283A"), _rect(0, 104, 36, 6, "#C8283A"), _rect(-30, 100, 8, 4, "#E2B33C"), _rect(30, 100, 8, 4, "#E2B33C")]},
    "diary": {"name": "diary", "span": 110, "parts": [
        _rect(0, 52, 74, 96, "#6B2F3A"), _rect(-32, 52, 10, 96, "#4A1F28"), _rect(37, 52, 6, 90, "#E8E2D0"), _rect(4, 62, 38, 30, "#E8D9A8"),
        _rect(4, 68, 28, 3, "#6B422B"), _rect(4, 58, 28, 3, "#6B422B"), _rect(30, 52, 14, 20, "#E2B33C"), _disc(30, 52, 6, "#C8952F")]},
    "pocketwatch": {"name": "pocketwatch", "span": 130, "parts": [
        _poly([(-2, 96), (2, 96), (10, 130), (-10, 130)], "#C8952F"), _rect(0, 96, 14, 14, "#C8952F"), _disc(0, 54, 78, "#C8952F"), _disc(0, 54, 66, "#F4EAD0"),
        _part("rect", 0, 66, 4, 24, "#2B2A33"), _part("rect", 8, 56, 4, 20, "#2B2A33", rot=70), _disc(0, 54, 7, "#2B2A33"), _rect(0, 88, 3, 6, "#2B2A33"), _rect(0, 20, 3, 6, "#2B2A33"),
        _rect(-34, 54, 6, 3, "#2B2A33"), _rect(34, 54, 6, 3, "#2B2A33")]},
    "microscope": {"name": "microscope", "span": 150, "parts": [
        _rect(0, 8, 74, 16, "#3A3F4A"), _rect(-20, 56, 10, 90, "#3A3F4A"), _poly([(-26, 100), (-14, 100), (10, 76), (-2, 70)], "#3A3F4A"),
        _part("rect", 8, 98, 16, 66, "#C8952F", rot=-18), _part("rect", 18, 66, 12, 16, "#3A3F4A", rot=-18), _rect(10, 40, 52, 6, "#C8952F"), _disc(2, 130, 14, "#3A3F4A")]},
})
def _top(parts: list[dict]) -> float:
    """The highest point of a blueprint (y goes up from 0 at the foot)."""
    t = 0.0
    for q in parts:
        if q["shape"] == "poly":
            t = max(t, max(y for _, y in q["pts"]))
        elif q["shape"] == "text":
            t = max(t, q["y"] + q["h"])
        else:
            t = max(t, q["y"] + (max(q["w"], q["h"]) / 2 if q.get("rot") else q["h"] / 2))
    return t


def _normalize(bp: dict) -> None:
    """The engine draws a blueprint in a box 100 units high (span pixels): the drawing is scaled to fit it and `span` becomes its real height in pixels."""
    top = _top(bp["parts"])
    f = 98 / top
    for q in bp["parts"]:
        for k in ("x", "y", "w", "h"):
            q[k] = round(q[k] * f, 2)
        q["pts"] = [[round(x * f, 2), round(y * f, 2)] for x, y in q["pts"]]
    bp["span"] = round(top / 0.98)


from . import objectlib, objectlib2, objects
EXTRA_PROPS.update(objectlib.NEW_PROPS)                 # 38 more objects, drawn by hand (objectlib.py)
EXTRA_PROPS.update(objectlib2.NEW_PROPS)                # 22 more: iceberg, sled, anchor, submarine, safe, typewriter... (objectlib2.py)
for _n in ("skull", "newspaper", "radio", "phone", "camera", "gravestone", "hat", "mask", "diary", "pocketwatch", "microscope"):
    _normalize(EXTRA_PROPS[_n])
ALIAS = {"boat": "lifeboat", "rowboat": "lifeboat", "dinghy": "lifeboat", "lamp_lit": "lantern", "treasure": "chest", "treasure_chest": "chest",
         "frame": "painting", "artwork": "painting", "magnifying_glass": "magnifier", "stone_tablet": "tablet", "manuscript": "openbook",
         "map": "scroll", "document": "letter", "newspaper": "poster", "briefcase": "suitcase", "bag": "suitcase", "question": "question_mark"}

ALIAS.pop("newspaper", None)                            # a newspaper is its own object now (it used to be drawn as a poster)
ALIAS.update({"telephone": "phone", "top_hat": "hat", "tophat": "hat", "grave": "gravestone", "tombstone": "gravestone", "headstone": "gravestone",
              "journal": "diary", "notebook": "diary", "watch": "pocketwatch", "pocket_watch": "pocketwatch", "tracks": "footprints", "footprint": "footprints",
              "bones": "skull", "skeleton": "skull", "wireless": "radio", "paper": "newspaper", "headline": "newspaper", "photographer": "camera"})
ALIAS.update({"shaft": "pit_shaft", "cavern": "cave", "photo": "photograph", "picture": "photograph", "map": "treasure_map"})

def library() -> frozenset[str]:
    return frozenset(PROPS) | frozenset(EXTRA_PROPS)


def canon(name) -> str:
    """The drawn object a name stands for: the alias table first, then the resolver (shoes -> shoe, aeroplane -> airplane); a name that means nothing is returned as it is."""
    n = re.sub(r"[^a-z0-9_]", "", str(name or "").strip().lower().replace(" ", "_").replace("-", "_"))[:24]
    n = ALIAS.get(n, n)
    if n in PROPS or n in EXTRA_PROPS:
        return n
    hit = objects.resolve(str(name or ""), library())
    return hit[0] if hit else n

def vary_staging(shots: list[dict]) -> int:
    """The same people at the same places in shot after shot look like one frozen picture. From the second shot of such a run on, the people are staged again:
    the places shift, one person turns round, still people get another gesture, and every third one walks a few steps."""
    sig = [(s["set"], tuple(a["who"] for a in s["actors"]), tuple(round(a["x0"] / 4) for a in s["actors"])) if s["actors"] else None for s in shots]
    changed, r = 0, 0
    for i in range(1, len(shots)):
        r = r + 1 if sig[i] is not None and sig[i] == sig[i - 1] else 0
        if not r:
            continue
        n = len(shots[i]["actors"])
        xs = [a["x0"] + [0, 2, -2, 1][(r + k) % 4] for k, a in enumerate(shots[i]["actors"])]
        shift = [-8, 6, -4, 9][r % 4] * (1.5 if n == 1 else 1)         # the whole group moves, so nobody walks into a neighbour
        lo, hi = min(xs) + shift, max(xs) + shift
        shift += max(0, 10 - lo) - max(0, hi - 90)
        for k, a in enumerate(shots[i]["actors"]):
            a["x0"] = round(max(5, min(95, xs[k] + shift)), 1)
            a["x1"] = a["x0"]
            if (r + k) % 3 == 0:
                a["face"] = "l" if a["x0"] > 50 else "r"
            cur = a["arms"]["r"] if isinstance(a["arms"], dict) else a["arms"]
            if cur == "down" and not a["beats"]:
                a["arms"] = {"l": "down", "r": ARM_CYCLE[(r + k) % 4]} if isinstance(a["arms"], dict) else ARM_CYCLE[(r + k) % 4]
        if r % 3 == 2:
            w = shots[i]["actors"][0]
            w["legs"] = w["legs"] if w["legs"] == "dance" else "walk"
            mid = sum(a["x0"] for a in shots[i]["actors"]) / n
            step = (14 if w["x0"] < 50 else -14) if n == 1 else (12 if w["x0"] >= mid else -12)       # one person walks to the middle, in a group the first walks away from the others
            w["x1"] = round(max(8, min(92, w["x0"] + step)), 1)
        changed += 1
    return changed


def polish(shots: list[dict], sets: dict, key_prop: str, label: str, knobs: dict | None = None) -> list[str]:
    """The quality notes are repaired in code (an object in every shot, people, acting, camera variety, moving objects, a callout)
    instead of sending the whole story back to the AI: a retry costs minutes and thousands of tokens."""
    notes: list[str] = []
    k_ = {**learning.DEFAULT_KNOBS, **(knobs or {})}
    n = len(shots)
    if not n:
        return notes
    acting = lambda a: bool(a["beats"]) or a["arms"]["r"] != "down" or a["x0"] != a["x1"]
    added = 0
    for s in shots:                                                     # the story's key object in a shot that shows nothing
        if not s["props"] and not sets.get(s["set"], {}).get("dress"):
            s["props"].append({"name": key_prop, "x": 72, "d": 2, "s": 0.9, "t0": round(s["at"] + 0.2, 3), "move": "pop", "c": "", "text": ""})
            added += 1
    if added:
        notes.append(f"{added} shot(s) showed no object: added '{key_prop}'")
    have, filled = sum(1 for s in shots if s["actors"]), 0
    for i, s in enumerate(shots):                                       # people in at least 70% of the shots
        if have >= 0.7 * n:
            break
        if s["actors"]:
            continue
        src = next((shots[j] for j in [*range(i - 1, -1, -1), *range(i + 1, n)] if shots[j]["actors"]), None)
        if src:
            s["actors"] = [dict(json.loads(json.dumps(a)), x1=a["x0"], beats=[], talk=False) for a in src["actors"][:2]]
            have += 1
            filled += 1
    if filled:
        notes.append(f"{filled} shot(s) had nobody: brought the people in")
    lively, k = sum(1 for s in shots if any(acting(a) for a in s["actors"])), 0
    for s in shots:                                                     # acting in at least 65% of the shots
        if lively >= 0.65 * n:
            break
        if s["actors"] and not any(acting(a) for a in s["actors"]):
            s["actors"][0]["arms"] = {"l": "down", "r": ARM_CYCLE[k % 4]}
            k += 1
            lively += 1
    if k:
        notes.append(f"{k} still person/people got a gesture")
    restaged = vary_staging(shots)
    if restaged:
        notes.append(f"{restaged} shot(s) repeated the same line-up: the people were re-staged")
    cams0, fr0 = {s["camera"] for s in shots}, {s["framing"] for s in shots}
    for i, s in enumerate(shots):
        if len({x["camera"] for x in shots}) >= 4:
            break
        s["camera"] = CAM_CYCLE[i % 6]
    for i, s in enumerate(shots):
        if len({x["framing"] for x in shots}) >= 3:
            break
        s["framing"] = FRAME_CYCLE[i % 3]
    close = [s for s in shots if s["framing"] in ("close", "extreme_close")]
    for s in close[int(k_["closeup_max_share"] * n):]:
        s["framing"] = "medium"
    if k_["closeup_min_share"] and pacing.enforce_closeups(shots, k_["closeup_min_share"], k_["closeup_max_share"]):
        notes.append(f"close-ups raised to at least {round(k_['closeup_min_share'] * 100)}% of the shots (strategy)")
    for a, b in zip(shots, shots[1:]):
        if (a["set"], a["framing"], a["camera"]) == (b["set"], b["framing"], b["camera"]):
            b["camera"] = next(c for c in CAM_CYCLE if c != a["camera"])
    if {s["camera"] for s in shots} != cams0 or {s["framing"] for s in shots} != fr0 or len(close) > int(k_["closeup_max_share"] * n):
        notes.append("camera moves and framings were varied")
    moving = [p for s in shots for p in s["props"] if p["move"] not in ("pop", "none")]
    need, k = max(2, min(4, n // 4), int(k_["min_moving"])), 0
    for s in shots:
        for p in s["props"]:
            if len(moving) >= need:
                break
            if p["move"] in ("pop", "none"):
                p["move"] = MOTION_CYCLE[k % 6]
                k += 1
                moving.append(p)
    if k:
        notes.append(f"{k} object(s) got a motion")
    if label and not any(s["callouts"] for s in shots):
        shots[0]["callouts"].append({"text": layout_guard.cut_words(label, 26), "t": round(shots[0]["at"] + 0.5, 3), "style": "label", "dur": 2.4})
        notes.append("a callout was added")
    return notes
SPIN_OK = {"coin", "coins"}


def safe_move(name: str, move: str) -> str:
    """Only a coin may spin: a spinning globe, book or sign looks like a bug."""
    return "grow" if move == "spin" and name not in SPIN_OK else move

ALT_CAM = {"push_in": "pull_out", "pull_out": "push_in", "pan_left": "pan_right", "pan_right": "pan_left", "static": "drift", "drift": "push_in",
           "crane_down": "push_in", "crane_up": "pull_out", "punch_in": "drift", "handheld": "drift"}
ALT_FRAME = {"establishing": "wide", "wide": "medium", "full": "medium", "medium": "full", "close": "medium", "extreme_close": "medium"}
# quality notes (not structure): on the last try a story with only these is accepted instead of thrown away
SOFT = ("must show objects", "People must be in", "Characters must act", "different camera moves", "different framings", "close-ups",
        "repeat set", "a motion", "Add callouts")


def fill_gaps(items: list, tm: Timing, lo: int, hi: int, warns: list[str]) -> list:
    """items = [(start, ShotDraft)]. A line the director forgot gets a copy of the shot before it, seen from another camera
    (a small model skips a line now and then; asking it again costs minutes)."""
    out = sorted(items, key=lambda x: x[0])
    for ln in range(lo, hi):
        s0, e0 = tm.start(ln), tm.end(ln)
        if any(s0 - 0.3 <= t <= e0 - 0.8 for t, _ in out):
            continue
        prev = [(t, sd) for t, sd in out if t <= s0 + 0.05]
        nxt = [t for t, _ in out if t > s0 + 0.05]
        if not prev or s0 - prev[-1][0] < 0.8 or (nxt and nxt[0] - s0 < 0.8):
            continue
        c = prev[-1][1].model_copy(deep=True)
        c.line, c.word = ln, ""
        c.camera, c.framing = ALT_CAM.get(c.camera, "drift"), ALT_FRAME.get(c.framing, "medium")
        c.transition, c.effect, c.callouts = "cut", "none", []
        for a in c.actors:
            a.beats = []
        out.append((round(s0, 3), c))
        out.sort(key=lambda x: x[0])
        warns.append(f"line {ln} had no shot: copied the shot before it (new camera)")
    return out


# ───────────── the story object the LLM writes ─────────────
class Look(BaseModel):
    id: str
    body: str
    pattern: str
    patCol: str
    hat: str
    hatCol: str
    neck: str
    neckCol: str
    extra: list[str]
    hair: str
    hairStyle: str
    skin: str
    dress: bool
    kid: bool


class Dress(BaseModel):
    item: str
    x: float
    d: int
    s: float


class SetDef(BaseModel):
    id: str
    kind: str
    time: str
    sign: str
    deck: bool
    dress: list[Dress]


class Part(BaseModel):
    shape: str
    x: float
    y: float
    w: float
    h: float
    rot: float
    color: str
    text: str
    pts: list[list[float]]


class CustomProp(BaseModel):
    name: str
    span: float
    parts: list[Part]


class Beat(BaseModel):
    word: str
    mood: str
    arms: str
    act: str
    face: str


class Actor(BaseModel):
    who: str
    x0: float
    x1: float
    d: int
    face: str
    mood: str
    arms: str
    legs: str
    talk: bool
    held: str
    beats: list[Beat]


class PropPlace(BaseModel):
    name: str
    x: float
    d: int
    s: float
    word: str
    move: str
    c: str
    text: str


class Callout(BaseModel):
    text: str
    word: str
    style: str


class ShotDraft(BaseModel):
    line: int
    word: str
    set: str
    framing: str
    camera: str
    focus_x: float
    transition: str
    effect: str
    fx: str
    actors: list[Actor]
    props: list[PropPlace]
    callouts: list[Callout]
    note: str


class StoryDraft(BaseModel):
    title: str
    place: str
    date: str
    intro_lines: int
    outro_lines: int
    intro_prop: str
    outro_stamp: str
    cast: list[Look]
    sets: list[SetDef]
    custom_props: list[CustomProp]
    shots: list[ShotDraft]


# ───────────── cleaning helpers ─────────────
def _id(s) -> str:
    return re.sub(r"[^a-z0-9_]", "", str(s or "").strip().lower().replace(" ", "_").replace("-", "_"))[:24]


def _hex(c, default: str) -> str:
    c = str(c or "").strip()
    return c if HEX.match(c) else default


def _num(v, lo, hi, default) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _pick(v, allowed, default):
    v = str(v or "").strip().lower()
    return v if v in allowed else default


def _norm(w) -> str:
    return re.sub(r"[^a-z0-9']+", "", str(w).lower())


def clean_look(l: Look, warns: list[str]) -> dict:
    return {"body": _hex(l.body, "#3FA7A0"), "pattern": _pick(l.pattern, PATTERNS, "plain"), "patCol": _hex(l.patCol, "#6B422B"),
            "hat": _pick(l.hat, HATS, "none"), "hatCol": _hex(l.hatCol, "#8C5A3A"), "neck": _pick(l.neck, NECKS, "none"), "neckCol": _hex(l.neckCol, "#F26B5B"),
            "extra": [e for e in dict.fromkeys(str(x).strip().lower() for x in l.extra) if e in EXTRAS][:3], "hair": _hex(l.hair, "#2B2118"),
            "hairStyle": _pick(l.hairStyle, HAIRS, "short"), "skin": l.skin if l.skin in SKINS else _hex(l.skin, SKINS[0]), "dress": bool(l.dress), "kid": bool(l.kid)}


def clean_custom(c: CustomProp, warns: list[str]) -> dict | None:
    name = _id(c.name)
    parts = []
    for p in c.parts[:18]:
        sh = _pick(p.shape, SHAPES, "")
        if not sh:
            continue
        pts = [[_num(a, -60, 160, 0), _num(b, -60, 160, 0)] for a, b in [(q + [0, 0])[:2] for q in p.pts[:20]]]
        if sh in ("poly", "line") and len(pts) < (3 if sh == "poly" else 2):
            continue
        parts.append({"shape": sh, "x": _num(p.x, -60, 60, 0), "y": _num(p.y, -10, 160, 0), "w": _num(p.w, 0.5, 160, 10), "h": _num(p.h, 0.5, 160, 10),
                      "rot": _num(p.rot, -360, 360, 0), "color": _hex(p.color, "#8C5A3A"), "text": re.sub(r"[^A-Za-z0-9 !?.,'$%:/-]", "", p.text)[:24], "pts": pts})
    if not name or len(parts) < 3:
        warns.append(f"custom object '{c.name}' dropped (needs at least 3 valid parts)")
        return None
    return {"name": name, "span": round(_num(c.span, 60, 700, 300), 1), "parts": parts}


def split_title(title: str) -> str:
    words = title.replace("|", " ").split()
    if len(words) <= 2:
        return " | ".join(words) if len(words) == 2 else title
    best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    return " | ".join([" ".join(words[:best]), " ".join(words[best:])])


# ───────────── draft -> story.json ─────────────
def build(d: StoryDraft, tm: Timing, hero_ok: bool = True, hook: dict | None = None, appear: str = "first_last", plan: dict | None = None,
          cold: float = 0.0, loop: bool = False, strategy: dict | None = None) -> tuple[dict, list[str], list[str]]:
    """hook = script.json "hook" (on-screen hook text and end question); appear = brand.json host setting; plan = the narrator's emotion per line;
    cold = seconds of cold open before the host appears; loop = repeat the opening picture in the last second."""
    problems: list[str] = []
    warns: list[str] = []
    hook, plan = hook or {}, plan or {}
    knobs = {**learning.DEFAULT_KNOBS, **((strategy or {}).get("knobs") or {})}      # the generation strategy of this video (learning.py); defaults when there is none
    n = len(tm.lines)
    intro = max(1, min(int(_num(d.intro_lines, 1, 3, 2)), int(knobs["intro_lines_max"])))   # the host speaks at most this many lines before the story pictures start
    outro = int(_num(d.outro_lines, 1, 2, 1))
    if appear == "none":
        intro = outro = 0
    elif appear == "first":
        outro = 0
    if intro + outro >= n:
        intro, outro = (1, 1) if appear == "first_last" else (1 if appear == "first" else 0, 0)
    loop_s = 1.0 if (loop and appear != "none" and tm.dur > 12) else 0.0
    mood_of = lambda i, default: MOOD_FOR.get((plan.get(i) or {}).get("emotion", ""), default)
    hook_text = layout_guard.cut_words(hook.get("text"), 30) or layout_guard.cut_words(re.sub(r"[^A-Za-z0-9 ?!'-]", "", d.title).upper(), 28)   # cut at a word, never inside one
    end_q = layout_guard.cut_words(hook.get("end_question"), 26)

    custom: dict[str, dict] = {}
    redirect: dict[str, str] = {}                       # a drawing by the AI that looked wrong -> the drawn object that is used instead ('' = a sign with its name)
    for c in d.custom_props[:8]:
        cc = clean_custom(c, warns)
        if cc and cc["name"] not in PROPS:
            q, why = objects.blueprint_quality(cc)
            if q < objects.MIN_QUALITY:
                hit = objects.resolve(cc["name"], library())
                redirect[cc["name"]] = hit[0] if hit else ""
                warns.append(f"custom object '{cc['name']}' looked wrong ({why}): " + (f"'{hit[0]}' is used instead" if hit else "a sign with its name is used instead"))
                continue
            custom[cc["name"]] = cc
    known = set(PROPS) | set(custom) | set(EXTRA_PROPS)

    def res(x) -> str:                                  # what the AI wrote -> the object that is drawn
        i = _id(x)
        if i in custom:
            return i
        if i in redirect:
            return redirect[i] or "signpost"
        return canon(x)
    cast = {}
    for l in d.cast[:8]:
        i = _id(l.id)
        if i and i not in ("hero", "host"):
            cast[i] = clean_look(l, warns)
    sets: dict[str, dict] = {}
    for s in d.sets[:8]:
        i = _id(s.id)
        if not i:
            continue
        dress = [{"item": res(x.item), "x": round(_num(x.x, 0, 100, 50), 1), "d": int(_num(x.d, 0, 2, 1)), "s": round(_num(x.s, 0.3, 3, 1), 2)}
                 for x in s.dress[:10] if res(x.item) in known]
        sets[i] = {"kind": _pick(s.kind, SET_KINDS, "field"), "time": _pick(s.time, TIMES, "day"), "sign": re.sub(r"[^A-Za-z0-9 !?.,'&-]", "", s.sign)[:14].upper(),
                   "deck": bool(s.deck), "dress": dress}
    if not sets:
        problems.append("Define at least one set.")
    sets["study"] = {"kind": "study", "time": "night", "dress": []}
    first_set = next(iter(sets))

    shots: list[dict] = []
    lo_line, hi_line = intro, n - outro                  # story shots cover lines [lo_line, hi_line)
    t_lo = tm.start(lo_line) if lo_line < n else tm.dur
    t_hi = tm.start(hi_line) if hi_line < n else tm.dur - loop_s

    def stamp(line: int, word: str) -> float:
        lo, hi = tm.start(line), tm.end(line)
        t = tm.find(word, lo, hi) if word else None
        return round(t if t is not None else lo, 3)

    drafts = []
    for sd in d.shots[:int(os.getenv("FILM_MAX_SHOTS", "60") or 60)]:
        if not lo_line <= sd.line < hi_line:
            warns.append(f"shot on line {sd.line} is outside the story lines {lo_line}-{hi_line - 1}: dropped")
            continue
        drafts.append((stamp(sd.line, sd.word), sd))
    drafts.sort(key=lambda x: x[0])
    clean_d = []
    for t, sd in drafts:
        if clean_d and t - clean_d[-1][0] < 0.8:
            warns.append(f"shot at {t:.1f}s starts less than 0.8 s after the previous one: dropped")
            continue
        clean_d.append((t, sd))
    if clean_d:
        clean_d[0] = (t_lo, clean_d[0][1])
        clean_d = fill_gaps(clean_d, tm, lo_line, hi_line, warns)
    else:
        problems.append("No usable story shots.")

    for k, (t, sd) in enumerate(clean_d):
        end = clean_d[k + 1][0] if k + 1 < len(clean_d) else t_hi
        sh = {"set": _id(sd.set) if _id(sd.set) in sets and _id(sd.set) != "study" else first_set, "framing": _pick(sd.framing, FRAMINGS, "medium"),
              "camera": _pick(sd.camera, CAMERAS, "push_in"), "focus_x": round(_num(sd.focus_x, 10, 90, 50), 1), "transition": _pick(sd.transition, TRANSITIONS, "cut"),
              "effect": _pick(sd.effect, EFFECTS, "none"), "fx": _pick(sd.fx, FXS, "none"), "note": re.sub(r"\s+", " ", sd.note)[:90], "at": t, "end": round(end, 3),
              "actors": [], "props": [], "callouts": []}
        sh["effect"] = "" if sh["effect"] == "none" else sh["effect"]
        sh["fx"] = "" if sh["fx"] == "none" else sh["fx"]
        for a in sd.actors[:4]:
            who = _id(a.who)
            if who not in cast:
                warns.append(f"shot {k + 1}: unknown character '{a.who}' dropped")
                continue
            arms = _pick(a.arms, ARMS, "down")
            arm = {"l": arms, "r": arms} if arms in BOTH_ARMS else {"l": "down", "r": arms}
            beats = []
            for b in a.beats[:6]:
                bt = tm.find(b.word, t, end)
                if bt is None:
                    warns.append(f"shot {k + 1}: beat word '{b.word}' is not spoken in this shot: dropped")
                    continue
                ba = _pick(b.arms, ARMS, "")
                beat = {"t": round(bt, 3)}
                if _pick(b.mood, MOODS, ""):
                    beat["mood"] = _pick(b.mood, MOODS, "")
                if ba:
                    beat["arms"] = {"l": ba, "r": ba} if ba in BOTH_ARMS else {"l": "down", "r": ba}
                if _pick(b.act, ACTS, ""):
                    beat["act"] = _pick(b.act, ACTS, "")
                if _pick(b.face, ["l", "r"], ""):
                    beat["face"] = _pick(b.face, ["l", "r"], "")
                if len(beat) > 1:
                    beats.append(beat)
            sh["actors"].append({"who": who, "x0": round(_num(a.x0, -20, 120, 40), 1), "x1": round(_num(a.x1, -20, 120, a.x0), 1), "d": int(_num(a.d, 0, 2, 1)),
                                 "face": _pick(a.face, ["l", "r"], ""), "mood": _pick(a.mood, MOODS, "neutral"), "arms": arm, "legs": _pick(a.legs, ["stand", "sit", "walk", "run", "dance"], "stand"),
                                 "talk": bool(a.talk), "held": {"r": res(a.held)} if res(a.held) in known else {}, "beats": sorted(beats, key=lambda b: b["t"])})
        for p in sd.props[:8]:
            nm = res(p.name)
            if nm not in known:
                warns.append(f"shot {k + 1}: unknown object '{p.name}' dropped")
                continue
            t0 = tm.find(p.word, t, end) if p.word else None
            sh["props"].append({"name": nm, "x": round(_num(p.x, 0, 100, 50), 1), "d": int(_num(p.d, 0, 2, 1)), "s": round(_num(p.s, 0.2, 4, 1), 2), "t0": round(t0 if t0 is not None else t, 3),
                                "move": safe_move(nm, _pick(p.move, MOVES, "pop")), "c": _hex(p.c, "") or "",
                                "text": (_id(p.name).replace("_", " ").upper()[:12] if redirect.get(_id(p.name)) == "" else re.sub(r"[^A-Za-z0-9 !?.,'$%:/&-]", "", p.text)[:20])})
        for c in sd.callouts[:2]:
            txt = layout_guard.cut_words(re.sub(r"[<>]", "", c.text), 26)
            if txt:
                ct = tm.find(c.word, t, end) if c.word else None
                sh["callouts"].append({"text": txt, "t": round(ct if ct is not None else t + 0.3, 3), "style": _pick(c.style, STYLES_C, "label"), "dur": 2.4})
        shots.append(sh)

    # long shots are split: the same picture seen from another camera
    out = []
    for sh in shots:
        dur = sh["end"] - sh["at"]
        if dur <= MAX_SHOT:
            out.append(sh)
            continue
        parts = max(2, int(-(-dur // 4.5)))
        cuts = [sh["at"] + dur * i / parts for i in range(parts)] + [sh["end"]]
        alt = {"push_in": "pull_out", "pull_out": "push_in", "pan_left": "pan_right", "pan_right": "pan_left", "static": "drift", "drift": "push_in", "crane_down": "push_in", "crane_up": "pull_out", "punch_in": "drift", "handheld": "drift"}
        for i in range(parts):
            c = json.loads(json.dumps(sh))
            c["at"], c["end"] = round(cuts[i], 3), round(cuts[i + 1], 3)
            if i:
                c["camera"] = alt[sh["camera"]] if i % 2 else sh["camera"]
                c["transition"] = "cut"
                c["callouts"] = [x for x in c["callouts"] if c["at"] <= x["t"] < c["end"]]
                c["effect"] = ""
            else:
                c["callouts"] = [x for x in c["callouts"] if x["t"] < c["end"]]
            out.append(c)
    shots = out

    # ---- the host: intro and outro ----
    hero_shots = []
    prop = res(d.intro_prop)
    prop = prop if prop in known else "scroll"
    poses = [("happy", "present", "full", "push_in", 30), ("smug", "point", "medium", "drift", 32), ("think", "chin", "medium", "push_in", 34)]
    first_end = tm.start(1) if n > 1 else tm.dur
    cold = max(0.0, min(cold, first_end - 2.0)) if (intro and appear != "none") else 0.0
    if cold >= 0.8:                                           # cold open: the key picture and a question, before the host walks in
        hero_shots.append({"set": "study", "framing": "panel", "camera": "punch_in", "focus_x": 50, "transition": "cut", "effect": "flash", "fx": "dust",
                           "note": "cold open: the key picture and a question", "at": 0.0, "end": round(cold, 3), "actors": [], "props": [],
                           "callouts": [{"text": hook_text, "t": 0.12, "style": "pop", "dur": round(cold - 0.15, 2), "y": 300}], "panel": {"prop": prop, "s": 1.0}})
    else:
        cold = 0.0
    for i in range(intro):
        s0 = (cold if i == 0 else tm.start(i))
        e0 = tm.start(i + 1) if i + 1 < n else tm.dur
        mood, arm, fr, cam, hx = poses[i % 3]
        mood = mood_of(i, mood)
        sh = {"set": "study", "framing": fr, "camera": cam, "focus_x": 50 if i == 0 else 44, "transition": "cut", "effect": "", "fx": "dust", "note": "host introduces the story", "at": round(s0, 3), "end": round(e0, 3),
              "actors": [{"who": "hero", "x0": hx, "x1": hx, "d": 1, "face": "r", "mood": mood, "arms": {"l": "down", "r": arm}, "legs": "stand", "talk": True, "held": {}, "beats": []}],
              "props": [], "callouts": [], "panel": {"prop": prop, "s": 1.0}}
        if i == 0:                                         # the host walks in, waves, then presents the picture
            a0 = sh["actors"][0]
            a0.update({"x0": -14, "x1": hx, "t0": round(s0 + 0.1, 3), "t1": round(s0 + 1.5, 3), "face": "r"})
            a0["beats"] = [{"t": round(s0 + 1.55, 3), "arms": {"l": "down", "r": "wave"}}, {"t": round(s0 + 3.0, 3), "arms": {"l": "down", "r": "present"}, "act": "pop"}]
        if i == 0:
            sh["callouts"].append({"text": split_title(d.title), "t": round(s0 + 0.9, 3), "style": "title", "dur": min(4.0, e0 - s0 - 0.2), "y": 210})
        if i == 1 and (d.place or d.date):
            sh["callouts"].append({"text": " · ".join(x for x in (d.place.strip()[:18], d.date.strip()[:14]) if x), "t": round(s0 + 0.4, 3), "style": "label", "dur": min(3.0, e0 - s0 - 0.2), "y": 210})
        hero_shots.append(sh)
    outro_shots = []
    for i in range(outro):
        ln = n - outro + i
        s0, e0 = tm.start(ln), (tm.start(ln + 1) if ln + 1 < n else tm.dur - loop_s)
        sh = {"set": "study", "framing": "medium" if i == 0 else "close", "camera": "push_in", "focus_x": 44, "transition": "fade" if i == 0 else "cut", "effect": "", "fx": "dust", "note": "host closes the story", "at": round(s0, 3), "end": round(e0, 3),
              "actors": [{"who": "hero", "x0": 32, "x1": 32, "d": 1, "face": "r", "mood": mood_of(ln, "proud"), "arms": {"l": "down", "r": "hip"}, "legs": "stand", "talk": True, "held": {}, "beats": []}],
              "props": [], "callouts": [], "panel": {"prop": prop, "s": 1.0}}
        sh["actors"][0]["beats"] = [{"t": round(s0 + 0.2, 3), "act": "nod"}, {"t": round(max(s0 + 0.3, e0 - 1.6), 3), "mood": "happy", "act": "pop"}]
        if i == outro - 1 and end_q:
            sh["callouts"].append({"text": end_q, "t": round(s0 + 0.5, 3), "style": "label", "dur": round(max(1.0, e0 - s0 - 0.6), 2), "y": 210})
        if i == outro - 1 and d.outro_stamp.strip():
            sh["callouts"].append({"text": re.sub(r"[^A-Za-z0-9 !?]", "", d.outro_stamp).strip().upper()[:12], "t": round(max(s0 + 0.3, e0 - 1.6), 3), "style": "stamp", "dur": 1.5, "x": 730, "y": 380})
        outro_shots.append(sh)

    if appear != "first_last" and shots and end_q:
        last = shots[-1]
        last["callouts"].append({"text": end_q, "t": round(max(last["at"] + 0.4, last["end"] - 2.2), 3), "style": "label", "dur": 2.0, "y": 210})
    # the first story shot follows the host's intro with a transition
    if shots and shots[0]["transition"] == "cut":
        shots[0]["transition"] = "whip"
    if outro_shots and shots:
        outro_shots[0]["transition"] = "fade"

    for note in pacing.apply(shots, [tm.start(i) for i in range(n)], knobs):         # shot length and frozen cameras, steered by the strategy
        warns.append(note)
    allshots = hero_shots + shots + outro_shots
    if loop_s and allshots:                                   # the last second repeats the opening picture: the video replays into itself
        allshots[-1]["end"] = round(tm.dur - loop_s, 3)
        allshots.append({"set": "study", "framing": "panel", "camera": "drift", "focus_x": 50, "transition": "flash", "effect": "", "fx": "dust", "note": "loop: back to the opening picture",
                         "at": round(tm.dur - loop_s, 3), "end": round(tm.dur, 3), "actors": [], "props": [], "callouts": [{"text": hook_text, "t": round(tm.dur - loop_s, 3) - 0.6, "style": "pop", "dur": loop_s + 0.6, "y": 300}],
                         "panel": {"prop": prop, "s": 1.0}})
    for i, s in enumerate(allshots):
        s["id"] = f"S{i + 1:02d}"
    if allshots:
        allshots[0]["at"] = 0.0
        allshots[-1]["end"] = round(tm.dur, 3)
        if not any(sh_["at"] < 0 for sh_ in allshots):
            allshots[0]["at"] = 0.0
    for note in polish(shots, sets, prop, (d.date or d.place).strip(), knobs):
        warns.append(note)
    # geometry repairs (people apart and inside the frame, on the ship's deck, objects off the people, a stamp that matches the story): see layout_guard.py
    narration = " ".join(str(ln.get("text", "")) for ln in tm.lines)
    for note in layout_guard.guard(allshots, sets, narration):
        warns.append(note)
    for left in layout_guard.audit(allshots):
        warns.append("layout (not repaired): " + left)
    # ---- checks the LLM must pass ----
    body = [s for s in shots]
    if body:
        if sum(1 for s in body if s["props"] or sets.get(s["set"], {}).get("dress")) < 0.8 * len(body):
            problems.append("Most shots must show objects (props or set dress) that the line talks about: a viewer with the sound off must understand the story.")
        if sum(1 for s in body if s["actors"]) < 0.6 * len(body):
            problems.append("People must be in at least 60% of the shots.")
        acting = sum(1 for s in body if any(a["beats"] or a["arms"]["r"] != "down" or a["x0"] != a["x1"] for a in s["actors"]))
        if acting < 0.5 * len(body):
            problems.append("Characters must act: in at least half of the shots give them a beat (mood on a spoken word), a gesture (arms) or a walk (x0 != x1).")
        if len({s["camera"] for s in body}) < 4:
            problems.append("Use at least 4 different camera moves.")
        if len({s["framing"] for s in body}) < 3:
            problems.append("Use at least 3 different framings.")
        if sum(1 for s in body if s["framing"] in ("close", "extreme_close")) > max(0.3, knobs["closeup_max_share"]) * len(body):
            problems.append(f"At most {round(max(0.3, knobs['closeup_max_share']) * 100)}% of the shots may be close-ups.")
        for a, b in zip(body, body[1:]):
            if (a["set"], a["framing"], a["camera"]) == (b["set"], b["framing"], b["camera"]):
                problems.append(f"Shots {a['id']} and {b['id']} repeat set + framing + camera move: change one of them.")
                break
        if sum(1 for s in body for p in s["props"] if p["move"] not in ("pop", "none")) < 2:
            problems.append("Give at least two objects a motion (rise, drop, slide_l, slide_r, shake, spin).")
        if not any(s["callouts"] for s in body):
            problems.append("Add callouts (years, numbers, names, signs) to at least two shots.")
    if len(cast) < 1:
        problems.append("Define at least one character in `cast`.")
    used = {p["name"] for s in allshots for p in s["props"]} | {x["item"] for st in sets.values() for x in st["dress"]} | {prop}
    used |= {a["held"].get("r") for s in allshots for a in s["actors"] if a.get("held")}
    for n in used & set(EXTRA_PROPS):                    # a ready-made object is added to the story only when it is used
        custom.setdefault(n, EXTRA_PROPS[n])
    story = {"title": d.title, "meta": {"place": d.place, "date": d.date}, "duration": round(tm.dur, 3), "cast": cast, "sets": sets, "custom": custom, "shots": allshots}
    return story, problems, warns


# ───────────── prompt ─────────────
SYSTEM = f"""You direct a cinematic 40-60 second history short for a channel whose host, 'the History Student', appears ONLY at the start and the end.
The host's intro and outro are added by the engine. YOU direct everything in between as a FILM: scenes with places, people who act, objects that move,
a camera that moves in every shot, cuts and transitions. The host's voice keeps talking over your scenes. You never write code: you return ONE JSON
object that matches the schema.

THE MOST IMPORTANT RULE: a viewer with the sound off must understand the story from the pictures. In every shot put on screen the people, place and
OBJECTS the line talks about. Reveal an object on its spoken word (`word` in props). Tell the story as scenes, like a movie: an argument is two people
talking, a carving is a sculptor with a hammer and a stone, a burial is a shovel and a mound, a discovery is diggers and a pit, a crowd is `crowd`.
Never show a result before the narration reaches it.

STAGE: x runs 0..100 (percent of the stage width, 0 = far left, 100 = far right). Characters stand at x 15..85. `focus_x` is where the camera looks.
d = depth: 0 behind, 1 normal, 2 in front of the others. Big scenery (house, barn, tent, tree, ship, train) goes at d 0 with s 1-1.6; small objects
(book, coin, tools) go beside the actors at d 1-2 with s 0.5-1; the main object of the story is large (s 1.3-2.2) and stays in frame. A person is about
as tall as a door.
CAST (2-6 characters for THIS story; never 'hero' or 'host'): id (lowercase letters), body/hatCol/neckCol/hair colours as #RRGGBB, pattern {', '.join(PATTERNS)},
hat {', '.join(HATS)}, neck {', '.join(NECKS)}, extra (any of {', '.join(EXTRAS)}), hairStyle {', '.join(HAIRS)}, skin one of {', '.join(SKINS)}, dress true
for a woman's dress, kid true for a child. Clothes must fit the era and the people, with clearly different colours. Unused text = "".
SETS (2-6, one per place or time of the story): kind {', '.join(SET_KINDS)}; time {', '.join(TIMES)} (use sepia for a flashback, night for a mystery, dusk for an ending, storm for a disaster);
sign = a short shop name for `street`; deck true for a ship deck; dress = scenery items {{item, x, d, s}} from the objects below.
OBJECTS (built in): {', '.join(PROPS + sorted(EXTRA_PROPS))}.
CUSTOM OBJECTS: for the story's own special things that are not in that list (an invention, a machine, a document) design them in `custom_props`:
name, span (width in px, 150-500) and parts of plain shapes in a 100x100 box (x -50..50 left to right, y 0..100 from the ground up):
rect/circle/ellipse (x, y = centre, w, h), poly/line (pts = [[x,y],...]), text (text, h = size). 6-14 parts, 2-4 colours, a recognisable silhouette.
BEFORE YOU DRAW: look at the object list. If ANY object in it can stand for yours, use it (a 'dancing shoe' is `shoe`, a biplane is `airplane`, any temple or cathedral is `church`): the objects of the list are drawn well and yours will not be. Draw a custom object ONLY when nothing in the list is even close, and never more than 2 in a film.
HOW TO DRAW ONE: the object seen from the side, ONE big body shape first (poly or rect), then 4-8 details on it (straps, laces, windows, handles, a dark shadow part under it); never loose ovals. A viewer must name it in one second: a shoe = a poly sole + a poly upper + a rect heel + two small laces lines + a dark ellipse opening. If it cannot be drawn recognisably (an idea, a disease, a theory) use a built-in object or question_mark instead.
Then use the name in `props` or `intro_prop`.
SHOTS: at least one per story line, in order (a line longer than 3 s gets two: the second has `word` = the first spoken word of its second half).
`line` = script line index, `word` = a spoken word of that line where the shot starts ("" = the start of the line). Each shot: set, framing {', '.join(FRAMINGS)},
camera {', '.join(CAMERAS)}, transition {', '.join(TRANSITIONS)}, effect {', '.join(EFFECTS)}, fx {', '.join(FXS)}, actors, props, callouts, note (what the viewer sees).
ACTING: every actor has a start mood and arms pose ({', '.join(ARMS)}; both-arm poses: {', '.join(sorted(BOTH_ARMS))}), legs {{stand, sit, walk, run, dance}} (dance = dancing, a festival, a celebration or a crowd in a frenzy: use it, a dancing crowd that stands still is a mistake), x0 -> x1
(different = the person walks), face l|r (which way they look), talk true for whoever speaks, `held` = an object name in the hand, and `beats` = changes on a spoken
word: {{word, mood, arms, act (jump, shake, bow, pop, nod or ""), face}}. Give beats in most shots (shock when the object appears, joy on the payoff, worry in trouble).
Moods: {', '.join(MOODS)}. Objects MOVE: give some a move ({', '.join(MOVES)}).
RICHNESS: build every picture in layers: scenery at d 0 (house, barn, tree, lamp, fence), the main action at d 1, small things (a book, coins, a tool, a crate) in front at d 2.
Put an object in a person's hand with `held` when they use it. A scene with only two people and nothing else is a mistake. Let a reveal feel like an event: the object
drops or rises with a `move`, the person reacts on the same word with a beat (shock, jump), and a callout names it. Use time of day to carry the story (dawn = start, dusk = end).
DIRECTION: no two neighbouring shots with the same set + framing + camera move; use at least 4 camera moves and 3 framings; close-ups only for reactions (max 30%).
Open the story with a wide or establishing shot of the place. Transitions: cut by default; fade/dissolve when time passes, wipe/whip when the place changes, flash on an impact.
Effects: shake or quake for impacts and earthquakes, storm for storms, flash for a bang, dutch (a tilted camera) for lies, danger, unease and the moment a trick is exposed. fx: dust (indoors), rain, snow, embers (fire), confetti (celebration), leaves.
CALLOUTS (max two per shot, 26 characters): years, numbers, names, signs as digits ("1869", "10 FEET", "CARDIFF, N.Y."); style label (place/date tag), pop (one big word),
stamp (rubber stamp: HOAX, BANNED).
INTRO/OUTRO: intro_lines = how many of the first script lines the host says alone (1-3: the hook), outro_lines = how many of the last lines (1-2: the punchline).
intro_prop = the ONE object that best shows the story (a built-in or custom object), outro_stamp = one short word for the end ("HOAX", "TRUE", "BANNED", "" for none).
title = the short title, place = "Cardiff, New York", date = "1869" (short, for the host's title card).
Facts: show only what the narration says. Nothing graphic."""

_KNOBS: dict = {}                                    # the strategy of the video being storyboarded (set by build_shots)


def _learned_style() -> str:
    out = ""
    try:
        from . import analytics
        h = analytics.hints("storyboard")
        out = ("\n" + h) if h else ""
    except Exception:
        pass
    t = learning.strategy_text({**learning.DEFAULT_KNOBS, **_KNOBS}, "storyboard")
    return out + (("\nGENERATION STRATEGY for this video (follow it):\n" + t) if t else "")

def system_text() -> str:
    """The director's brief with the channel's own host name and the niche's storyboard rules."""
    st = styles.active()
    host = (brand.load()["character"].get("name") or "the host").strip()
    return (SYSTEM.replace("history short", "short").replace("'the History Student'", f"'{host}'")
            + "\nNICHE DIRECTION (follow it, it matters more than the examples above):\n" + st.board_rules + _learned_style())

def build_prompt(script: dict, tm: Timing, topic: str, year, plan: dict | None = None, appear: str = "first_last") -> str:
    lines = "\n".join(f"{i}: [{l['start']:.1f}-{l['end']:.1f}s] {l['text']}" for i, l in enumerate(tm.lines))
    ex = json.dumps(EXAMPLE, ensure_ascii=False)
    host = {"first_last": "The host says the first `intro_lines` lines (the hook) and the last `outro_lines` lines (the punchline) on camera; you direct the lines in between.",
            "first": "The host appears only at the start (`intro_lines` = 1-3). Set `outro_lines` to 0: the last line is part of YOUR story, direct it too.",
            "none": "There is no host in this video: set `intro_lines` and `outro_lines` to 0 and direct EVERY line as a scene."}.get(appear, "")
    emo = ""
    if plan:
        emo = ("\nNARRATOR'S EMOTION PER LINE (the voice actor performs it: make the people on screen feel the same, so a viewer SEES what he hears. "
               "shocked -> a shock beat and a jump; amused -> laugh or smug; tense -> worried; curious -> think; excited, awe -> happy with arms up; triumphant -> proud; "
               "deadpan -> neutral or tired):\n" + "\n".join(f"{i}: {d['emotion']}, energy {d['energy']}, {d['note']}" for i, d in sorted(plan.items())))
    return (f"{system_text()}\n\n{host}\nThe video opens with a 2-second cold open (the `intro_prop` picture huge on screen with the hook as a question) and ends with a 1-second loop back to it: "
            "choose the single most striking object or picture of the story as `intro_prop`.\n\n"
            f"EXAMPLE of a good story object (another topic, copy the way of working, never the content):\n{ex}\n\nTOPIC: {topic}\nTITLE: {script['title']}\nYEAR: {year or 'unknown'}\n"
            f"SCRIPT (index: [start-end] text):\n{lines}\n{emo}\n\nWrite the story object for THIS script.")


def _beat(word, mood="", arms="", act="", face=""):
    return {"word": word, "mood": mood, "arms": arms, "act": act, "face": face}


def _actor(who, x0, x1=None, d=1, face="", mood="neutral", arms="down", legs="stand", talk=False, held="", beats=()):
    return {"who": who, "x0": x0, "x1": x0 if x1 is None else x1, "d": d, "face": face, "mood": mood, "arms": arms, "legs": legs, "talk": talk, "held": held, "beats": list(beats)}


def _prop(name, x, d=1, s=1.0, word="", move="pop", c="", text=""):
    return {"name": name, "x": x, "d": d, "s": s, "word": word, "move": move, "c": c, "text": text}


def _shot(line, word, set, framing, camera, focus_x, transition="cut", effect="none", fx="none", actors=(), props=(), callouts=(), note=""):
    return {"line": line, "word": word, "set": set, "framing": framing, "camera": camera, "focus_x": focus_x, "transition": transition, "effect": effect, "fx": fx,
            "actors": list(actors), "props": list(props), "callouts": list(callouts), "note": note}


def _look(id, body, pattern="plain", patCol="#6B422B", hat="none", hatCol="#8C5A3A", neck="none", neckCol="#F26B5B", extra=(), hair="#2B2118", hairStyle="short", skin="#E0A97A", dress=False, kid=False):
    return {"id": id, "body": body, "pattern": pattern, "patCol": patCol, "hat": hat, "hatCol": hatCol, "neck": neck, "neckCol": neckCol, "extra": list(extra), "hair": hair,
            "hairStyle": hairStyle, "skin": skin, "dress": dress, "kid": kid}


EXAMPLE = {
    "title": "The Girl Who Was Mailed", "place": "Idaho", "date": "1914", "intro_lines": 1, "outro_lines": 1, "intro_prop": "letter", "outro_stamp": "BANNED",
    "cast": [_look("may", "#7FC8E8", kid=True, hat="bonnet", hatCol="#F4EAD0", hair="#7A4A2A", hairStyle="long", dress=True, extra=["freckles"]),
             _look("clerk", "#4FB3A9", pattern="vest", patCol="#2B5E73", hat="cap", hatCol="#2F8F5B", neck="bowtie", neckCol="#C8283A", extra=["mustache"], hair="#4A3020", hairStyle="short")],
    "sets": [{"id": "post", "kind": "room", "time": "day", "sign": "", "deck": False, "dress": [{"item": "desk", "x": 70, "d": 0, "s": 1.0}, {"item": "bookshelf", "x": 12, "d": 0, "s": 0.9}]}],
    "custom_props": [{"name": "mail_sack", "span": 220, "parts": [{"shape": "rect", "x": 0, "y": 35, "w": 70, "h": 70, "rot": 0, "color": "#B5885A", "text": "", "pts": []},
                                                                {"shape": "rect", "x": 0, "y": 72, "w": 74, "h": 10, "rot": 0, "color": "#8C5A3A", "text": "", "pts": []},
                                                                {"shape": "text", "x": 0, "y": 38, "w": 10, "h": 14, "rot": 0, "color": "#2B1A10", "text": "U.S. MAIL", "pts": []}]}],
    "shots": [_shot(1, "", "post", "wide", "pull_out", 50, "whip", "none", "dust",
                    [_actor("clerk", 68, face="l", mood="worried", arms="hip", talk=True, beats=[_beat("stamps", "shock", "both_up", "jump")]), _actor("may", 30, 40, legs="walk", face="r", mood="happy")],
                    [_prop("mail_sack", 55, 1, 1.4, "mail", "rise"), _prop("letter", 22, 2, 0.8, "stamps", "drop")], [{"text": "IDAHO 1914", "word": "", "style": "label"}], "May and a clerk at the post office counter")],
}


# ───────────── fallback and entry points ─────────────
def fallback(tm: Timing, script: dict) -> StoryDraft:
    """A plain but valid film when the LLM cannot deliver: the host narrates over simple scenes."""
    n = len(tm.lines)
    sets = [{"id": "a", "kind": "field", "time": "day", "sign": "", "deck": False, "dress": [{"item": "tree", "x": 15, "d": 0, "s": 1.0}, {"item": "house", "x": 80, "d": 0, "s": 1.0}]},
            {"id": "b", "kind": "street", "time": "dusk", "sign": "HISTORY", "deck": False, "dress": [{"item": "lamp", "x": 30, "d": 0, "s": 1.0}]}]
    cams = ["push_in", "pan_right", "pull_out", "drift", "pan_left", "crane_down"]
    frs = ["wide", "medium", "full", "medium", "wide", "full"]
    moods = ["happy", "think", "smug", "shock", "worried", "proud"]
    shots = []
    for i in range(1, n - 1):
        shots.append(_shot(i, "", "ab"[i % 2], frs[i % 6], cams[i % 6], 50, "cut" if i % 3 else "dissolve", "none", "dust",
                           [_actor("narrator", 40 + (i % 3) * 8, face="r" if i % 2 else "l", mood=moods[i % 6], arms=["present", "point", "hip", "chin", "shrug", "wave"][i % 6], talk=True)],
                           [_prop("scroll", 70, 1, 1.0, "", "pop")], [], "plain scene (safe mode)"))
    cast = [_look("narrator", "#3FA7A0", neck="scarf", extra=["glasses"], hairStyle="messy")]
    return StoryDraft.model_validate({"title": script["title"], "place": "", "date": "", "intro_lines": 1, "outro_lines": 1, "intro_prop": "scroll", "outro_stamp": "", "cast": cast, "sets": sets,
                                      "custom_props": [], "shots": shots})

# ───────────── small-model mode: the story is written in small calls (a free Groq model takes ~8K tokens a minute) ─────────────
class Bible(BaseModel):
    title: str
    place: str
    date: str
    intro_lines: int
    outro_lines: int
    intro_prop: str
    outro_stamp: str
    cast: list[Look]
    sets: list[SetDef]
    custom_props: list[CustomProp]


class ShotsPart(BaseModel):
    shots: list[ShotDraft]


HOST_RULE = {"first_last": "The host says the first `intro_lines` lines (the hook) and the last `outro_lines` lines (the punchline) on camera.",
             "first": "The host appears only at the start (`intro_lines` = 1-3). Set `outro_lines` to 0.",
             "none": "There is no host: set `intro_lines` and `outro_lines` to 0."}


def host_lines(d_intro, d_outro, appear: str, n: int) -> tuple[int, int]:
    intro, outro = int(_num(d_intro, 1, 3, 2)), int(_num(d_outro, 1, 2, 1))
    if appear == "none":
        intro = outro = 0
    elif appear == "first":
        outro = 0
    if intro + outro >= n:
        intro, outro = (1, 1) if appear == "first_last" else (1 if appear == "first" else 0, 0)
    return intro, outro


def draft_in_parts(script: dict, tm: Timing, topic: str, year, plan: dict, appear: str, step: int, fixes: list[str], task: str) -> StoryDraft:
    """Call 1: cast, places, special objects. Then the shots `step` lines at a time. Same result as one big call, but every call is small."""
    n = len(tm.lines)
    all_lines = "\n".join(f"{i}: [{l['start']:.1f}-{l['end']:.1f}s] {l['text']}" for i, l in enumerate(tm.lines))
    note = ("\nPROBLEMS IN YOUR PREVIOUS TRY (fix them):\n- " + "\n- ".join(str(p)[:300] for p in fixes[:8])) if fixes else ""
    head = f"TOPIC: {topic}\nTITLE: {script['title']}\nYEAR: {year or 'unknown'}\n"
    bible = generate_structured(
        f"{system_text()}\n\n{HOST_RULE.get(appear, '')}\nTASK 1 OF 2: write ONLY title, place, date, intro_lines, outro_lines, intro_prop, outro_stamp, cast, sets and "
        f"custom_props (at most 4 custom objects, 6-10 parts each). Do not write shots yet.\n\n{head}SCRIPT:\n{all_lines}{note}",
        Bible, system="You output only the JSON object.", temperature=0.6, task=task)
    intro, outro = host_lines(bible.intro_lines, bible.outro_lines, appear, n)
    lo, hi = intro, n - outro
    cast = ", ".join(i for i in (_id(c.id) for c in bible.cast[:8]) if i and i not in ("hero", "host")) or "(none)"
    sets = ", ".join(f"{_id(s.id)} ({s.kind}, {s.time})" for s in bible.sets[:8] if _id(s.id)) or "(none)"
    customs = ", ".join(_id(c.name) for c in bible.custom_props[:8] if _id(c.name)) or "(none)"
    shots: list[ShotDraft] = []
    prev = ""
    for a in range(lo, hi, step):
        b = min(a + step, hi)
        mine = "\n".join(f"{i}: [{tm.lines[i]['start']:.1f}-{tm.lines[i]['end']:.1f}s] {tm.lines[i]['text']}" for i in range(a, b))
        around = (f"Line before: {tm.lines[a - 1]['text']}\n" if a > 0 else "") + (f"Line after: {tm.lines[b]['text']}\n" if b < n else "")
        emo = ", ".join(f"{i}: {plan[i]['emotion']}" for i in range(a, b) if i in plan)
        emo_txt = f"Narrator emotion per line: {emo}\n" if emo else ""
        part = generate_structured(
            f"{system_text()}\n\nTASK 2 OF 2: write the shots for script lines {a} to {b - 1} ONLY (every shot's `line` must be in {a}..{b - 1}; at least one shot per line, "
            f"two for a line longer than 3 s).\nUse ONLY these character ids: {cast}\nSet ids: {sets}\nCustom objects (use these exact names): {customs}\n"
            f"{head}{prev}{around}{emo_txt}LINES TO DIRECT:\n{mine}{note}",
            ShotsPart, system="You output only the JSON object.", temperature=0.6, task=task)
        raw = part.shots
        if raw and not any(a <= s.line < b for s in raw) and all(0 <= s.line < b - a for s in raw):
            for s in raw:
                s.line += a
        got = [s for s in raw if a <= s.line < b]
        shots += got
        if got:
            prev = f"Previous shot (do not repeat its set + framing + camera): {got[-1].set}, {got[-1].framing}, {got[-1].camera}\n"
        print(f"[storyboard] lines {a}-{b - 1}: {len(got)} shot(s)")
    return StoryDraft(**bible.model_dump(), shots=shots)


def engine_dir(st: styles.Style) -> Path:
    return SKILL_DIR / "styles" / (st.engine or "film") / "example"


def sync_overlay(project: Path, st: styles.Style) -> None:
    """Re-copy the film engine's code (src/, index.html) into the project and regenerate brand.js from brand/brand.json."""
    if (st.engine or "") != "film":
        from . import storyboard_agent
        return storyboard_agent.sync_overlay(project, st)
    src = engine_dir(st)
    shutil.copytree(src / "src", project / "src", dirs_exist_ok=True)
    shutil.copy(src / "index.html", project / "index.html")
    for tool in ("capture.mjs", "layout_audit.mjs"):
        f = src / "tools" / tool
        if f.exists():
            (project / "tools").mkdir(exist_ok=True)
            shutil.copy(f, project / "tools" / tool)
    brand.write_js(project)


def story_measures(story: dict) -> dict:
    """what the finished film is like, measured from story.json: the proof of what a strategy knob really did"""
    allshots = story.get("shots", [])
    body = [s for s in allshots if s.get("set") != "study"]
    first = next((s for s in allshots if s.get("set") != "study"), None)
    dur = [s["end"] - s["at"] for s in body]
    close = sum(1 for s in body if s.get("framing") in ("close", "extreme_close"))
    return {"story_starts_at_s": round(first["at"], 1) if first else None, "leading_host_shots": next((i for i, s in enumerate(allshots) if s.get("set") != "study"), 0),
            "shots": len(allshots), "avg_shot_s": round(sum(dur) / len(dur), 2) if dur else None, "longest_shot_s": round(max(dur), 2) if dur else None,
            "closeup_share": round(close / len(body), 2) if body else None,
            "moving_objects": sum(1 for s in body for p in s.get("props", []) if p.get("move") not in (None, "", "pop", "none")),
            "still_camera_over_limit": sum(1 for s in body if s.get("camera") == "static" and s["end"] - s["at"] > 1.5)}


def record_strategy_applied(project: Path, story: dict) -> None:
    """tells the learning memory what the storyboard really did with the strategy (never stops a video)"""
    try:
        learning.record_applied(hooks_job_id(project), "storyboard", story_measures(story))
    except Exception as e:
        print(f"[learning] storyboard measures not recorded ({type(e).__name__})")


def hooks_job_id(project: Path):
    from . import hooks
    return hooks.job_id_of(project)


def run_layout_audit(project: Path) -> str:
    """Runs tools/layout_audit.mjs (no rendering, about a second) and returns its report; "" when node or the tool is missing.
    It only informs: a layout note is logged next to the story, it never blocks a video."""
    tool, node = project / "tools" / "layout_audit.mjs", shutil.which("node")
    if not node or not tool.exists():
        return ""
    try:
        p = subprocess.run([node, "tools/layout_audit.mjs"], cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except Exception as e:                                  # a missing tool must never stop a video
        return f"layout audit could not run: {e}"
    return (p.stdout or "") + (p.stderr or "")


def contact_sheet(project: Path, story: dict, out: Path) -> None:
    from . import storyboard_agent
    storyboard_agent.contact_sheet(project, story, out)


def write_metrics(project: Path, story: dict, attempt: int, safe: bool) -> None:
    body = [s for s in story["shots"] if s["set"] != "study"]
    (project / "metrics.json").write_text(json.dumps({
        "shots": len(story["shots"]), "shots_with_props": sum(1 for s in body if s["props"]), "custom_objects": len(story["custom"]),
        "custom_used": len({p["name"] for s in body for p in s["props"]} & set(story["custom"])), "rounds": attempt, "safe_mode": safe,
        "effects": sum(1 for s in body if s.get("effect")), "moving_objects": sum(1 for s in body for p in s["props"] if p["move"] not in ("pop", "none")),
        "acting_shots": sum(1 for s in body if any(a["beats"] for a in s["actors"])), "relevance": None, "relevance_bad_shots": None}, indent=1), encoding="utf-8")


def write_props_json(project: Path, story: dict) -> None:
    """The dashboard lists the story's own objects from props.json."""
    (project / "props.json").write_text(json.dumps({"props": [{"name": n, "desc": "custom object (" + str(len(c["parts"])) + " parts)", "span": c["span"]} for n, c in story["custom"].items()]}, indent=1), encoding="utf-8")


def build_shots(project: Path) -> None:
    st = styles.active()
    if (st.engine or "") != "film":
        from . import storyboard_agent
        return storyboard_agent.build_shots(project)
    from .storyboard_agent import read, run_check, story_year, topic_of
    sync_overlay(project, st)
    max_tries = max(1, min(3, int(os.getenv("STORYBOARD_ROUNDS", "2") or 2)))
    tm = Timing.load(project)
    script = json.loads(read(project / "script.json"))
    topic, year = topic_of(project, script), story_year(project)
    try:
        appear = brand.appear()
    except ValueError:
        appear = "first_last"
    hook, plan = script.get("hook") or {}, load_plan(project)
    strategy = None
    try:                                                 # written by script_agent: the decisions this video is made with
        strategy = json.loads((project / "strategy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    _KNOBS.clear()
    _KNOBS.update((strategy or {}).get("knobs") or {})
    opts = {"hook": hook, "appear": appear, "plan": plan, "cold": float(os.getenv("FILM_COLD_OPEN") or 2), "loop": (os.getenv("FILM_LOOP") or "1") != "0", "strategy": strategy}
    logs = project / "logs"
    logs.mkdir(exist_ok=True)
    base = build_prompt(script, tm, topic, year, plan, appear)
    chunk = int(os.getenv("STORYBOARD_CHUNK_LINES", "0") or 0)       # 0 = one big call (needs a big model), 3 = small calls
    prompt, problems, last = base, [], None
    for attempt in range(1, max_tries + 1):
        task = "storyboard" if attempt <= 2 else "storyboard_hard"
        if chunk:
            draft = draft_in_parts(script, tm, topic, year, plan, appear, chunk, problems, task)
        else:
            draft = generate_structured(prompt, StoryDraft, system="You output only the JSON story object.", temperature=0.6, task=task)
        (logs / f"story_attempt{attempt}.json").write_text(draft.model_dump_json(indent=1), encoding="utf-8")
        story, problems, warns = build(draft, tm, **opts)
        for w in warns:
            print("   warning:", w)
        print(f"[storyboard] attempt {attempt} ({task}): {len(problems)} problem(s), {len(warns)} warning(s)")
        for p in problems:
            print("   -", p[:200])
        hard = [p for p in problems if not any(m in p for m in SOFT)]
        if not problems or (attempt == max_tries and not hard and os.getenv("STORYBOARD_ACCEPT_SOFT", "1") != "0"):
            if problems:
                print("[storyboard] last try: using the story, the notes above are only about quality")
            (project / "data").mkdir(exist_ok=True)
            (project / "data" / "story.json").write_text(json.dumps(story, indent=1, ensure_ascii=False), encoding="utf-8")
            ok, out = run_check(project)
            (logs / f"check_attempt{attempt}.txt").write_text(out, encoding="utf-8")
            print(f"[storyboard] render check {'OK' if ok else 'FAILED'}")
            report = run_layout_audit(project)
            if report.strip():
                (logs / f"layout_attempt{attempt}.txt").write_text(report, encoding="utf-8")
                print("[storyboard] " + report.strip().splitlines()[0])
            if ok:
                (project / "story.json").write_text(json.dumps(story, indent=1, ensure_ascii=False), encoding="utf-8")
                write_props_json(project, story)
                write_metrics(project, story, attempt, False)
                record_strategy_applied(project, story)
                return
            problems = [f"The engine could not draw your story. Output (tail):\n{out[-1200:]}"]
        last = story if not last else last
        prompt = f"{base}\n\nYour previous story object:\n{draft.model_dump_json()}\n\nIt has these problems. Fix them and return the FULL corrected story object:\n- " + "\n- ".join(problems)
    raise RuntimeError("The director could not deliver a clean story after retries:\n- " + "\n- ".join(problems))


