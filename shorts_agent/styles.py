"""Per-style configuration. The engine pack ships the 'tall-tale' style; every niche pack (niches/*.json) becomes a style on top of it."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace

from . import niche


@dataclass(frozen=True)
class Style:
    key: str
    voice: str
    speed: float
    lead: float
    outro: float
    gap: float
    music: str
    music_options: tuple
    caps_max_words: int
    caps_example: str
    min_words: int
    max_words: int
    write_rules: str
    board_rules: str
    engine: str = ""
    use_brand: bool = False
    hero: bool = False
    niche: str = ""
    caps_mode: str = "chunks"       # "chunks": script carries caption chunks | "auto": the engine makes one-word captions
    min_lines: int = 8
    max_lines: int = 14
    overlay: str = ""               # folder under overlay/ copied into every project
    props_mode: str = "library"     # parked: generated niche props come in the next phase
    props_theme: str = ""
    props_required: tuple = ()
    props_note: str = ""


TALL_RULES = """- Upbeat, cheeky storyteller talking to a friend: short punchy sentences with connecting words ("See,", "So", "But").
- Each entry in `lines` is one CUT of 1.5-3 s (about 4-9 words): one picture per line. Tiny reaction beats are welcome ("Oops.").
- Structure: open on the most surprising fact (the hook), then "See, ..." rewind and explain the trick step by step, a turning point, and end on a punchline that flips the start.
- Funny but true, never mean. Nothing graphic. No invented quotes or dialogue.
- Write every year and number as spoken words in `text` ("nineteen fourteen", "seventy-three miles")."""

TALL_BOARD = """- Tall Tale look: flat cartoon cut-out people in a sunny 3D world. The camera moves in every shot; new shot every 1.5-3 s.
- Faces do the acting: mood changes on the beat (smug = clever, shock = reveal, laugh = payoff, worried = trouble).
- Open wide on the place, push in on big moments, punch in on the reveal word, end on a reaction or a punchline gag.
- The narration spells out numbers, so show years, numbers, names and signs as callouts."""

TALL_TALE = Style(
    key="tall-tale", voice="am_michael", speed=1.05, lead=0.3, outro=1.2, gap=0.18,
    music="bounce", music_options=("bounce", "bed", "tension"), caps_max_words=2, caps_example="",
    min_words=100, max_words=145, write_rules=TALL_RULES, board_rules=TALL_BOARD,
    engine="tall-tale", caps_mode="auto", min_lines=10, max_lines=24, overlay="tall-tale")

FILM_RULES = """- You are 'the History Student', a curious, warm host who tells a true story to a friend. Simple words, short sentences with connecting words ("So,", "But", "Then").
- Lines 1-2 are the HOOK (the host says them on camera): a concrete cold open that raises a question the story answers only in its last third. Then go back and tell the story
  in order, like a film: places, people, objects, cause and effect, one picture per line, a turn (But, Then, Until) every 2-3 lines. The last line pays off the hook.
- Each entry in `lines` is one CUT of 2-4 s (5-11 words). Name the people, the place and the objects (they will be drawn): a viewer should be able to picture every line.
- Funny or amazing but true, never mean. Nothing graphic. No invented quotes or dialogue. Write every year and number as spoken words in `text`."""

FILM_BOARD = """- Film look: flat vector people and places, layered scenes with parallax, a camera that moves in every shot, people who act, objects that move.
- The host (History Student) appears only in the first lines (the hook) and the last line (the punchline); everything in between is the story as a film."""

FILM = Style(
    key="film", voice="am_michael", speed=1.05, lead=0.3, outro=1.2, gap=0.18,
    music="bounce", music_options=("bounce", "ragtime", "mystery", "bed", "tension"), caps_max_words=2, caps_example="",
    min_words=100, max_words=140, write_rules=FILM_RULES, board_rules=FILM_BOARD,
    engine="film", caps_mode="auto", min_lines=10, max_lines=24, overlay="film")

STYLES: dict[str, Style] = {"tall-tale": TALL_TALE, "film": FILM}


def _from_niche(key: str) -> Style:
    n = niche.load(key)
    base = STYLES.get(n.get("engine", ""), TALL_TALE)        # every engine name falls back to tall-tale
    w = n["writing"]
    sb = n.get("storyboard", {})
    pr = n.get("props") or {}
    return replace(base, key=key, use_brand=True, hero=True, niche=key,
                   music_options=tuple(w.get("music_options", base.music_options)),
                   min_words=int(w.get("min_words", base.min_words)), max_words=int(w.get("max_words", base.max_words)),
                   min_lines=int(w.get("min_lines", base.min_lines)), max_lines=int(w.get("max_lines", base.max_lines)),
                   write_rules=w["rules"] if w.get("replace_base") else base.write_rules + "\n" + w["rules"],
                   board_rules=sb.get("rules", "") if sb.get("replace_base") else base.board_rules + sb.get("rules", ""),
                   props_mode=pr.get("mode", "library"), props_theme=pr.get("theme", ""),
                   props_required=tuple(pr.get("required", [])), props_note=pr.get("style_note", ""))

for _name in niche.available():
    try:
        STYLES[_name] = _from_niche(_name)
    except (Exception, SystemExit) as _e:          # a broken niche file must not break the others
        print(f"[styles] niche '{_name}' skipped: {_e}")

_active: str | None = None


def default_key() -> str:
    """The niche (or raw style) used when a job does not name one: NICHE, else STYLE, else history."""
    return os.getenv("NICHE") or os.getenv("STYLE") or "history"


def set_active(key: str) -> None:
    global _active
    if key not in STYLES:
        raise ValueError(f"unknown style or niche {key!r}; choose from {list(STYLES)}")
    _active = key


def short_range() -> tuple[int, int] | None:
    """(min, max) words of a short video while the length test makes the current video a short one (env SCRIPT_SHORT=1), else None."""
    if os.getenv("SCRIPT_SHORT") != "1":
        return None
    m = re.fullmatch(r"\s*(\d{2,3})\s*[-–]\s*(\d{2,3})\s*", os.getenv("SHORT_WORDS") or "66-80")
    return (int(m.group(1)), int(m.group(2))) if m and int(m.group(1)) < int(m.group(2)) else (66, 80)


def active() -> Style:
    key = _active or default_key()
    if key not in STYLES:
        raise ValueError(f"unknown style or niche {key!r}; choose from {list(STYLES)}")
    st = STYLES[key]
    sr = short_range()
    if sr:
        st = replace(st, min_words=sr[0], max_words=sr[1])
    if st.use_brand:
        from .brand import load
        b = load()
        v = b["voice"]
        st = replace(st, voice=v["name"], speed=float(v["speed"]), music=v.get("music", st.music),
                     write_rules=st.write_rules + "\n" + b["audience"]["writing_note"])
    return st
