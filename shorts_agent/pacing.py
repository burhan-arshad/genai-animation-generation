"""Pacing: the rhythm of a film, repaired in code and steered by the generation strategy (learning.py knobs), not hard-coded.

Pure functions on the shot dicts that filmboard.build() makes (no I/O, no AI), so they can be tested without rendering:
  split_long_shots   a shot longer than max_shot_s is cut in two or three, each piece staged differently (another framing and camera move), people carry on
                     from where they were, objects that were already revealed stay without popping again, text starts in the piece where it was meant to
  unfreeze_cameras   a camera that does not move for longer than static_max_s looks like a frozen picture: it drifts
  enforce_closeups   at least / at most this share of the story shots are close-ups (faces), only on shots with a single person

Why: in this channel's retention curves the biggest drop is at 4.9-7.1 s in most videos, and the average shot was 2.4-4.5 s. Long, quiet shots are a
suspect (a hypothesis: an experiment, 'shot_pacing', tests it); a frozen camera is a craft problem whatever the data says."""
from __future__ import annotations

import copy
import math

ALT_CAM = {"push_in": "pull_out", "pull_out": "push_in", "pan_left": "pan_right", "pan_right": "pan_left", "static": "drift", "drift": "push_in",
           "crane_down": "crane_up", "crane_up": "crane_down", "punch_in": "pull_out", "handheld": "push_in"}
ALT_FRAME = {"establishing": "wide", "wide": "medium", "full": "medium", "medium": "full", "close": "medium", "extreme_close": "medium", "panel": "medium"}
MIN_PIECE = 1.4                    # a piece shorter than this is not worth a cut


def _cut_points(shot: dict, line_starts: list[float], pieces: int) -> list[float]:
    """where to cut: near the even split, at the start of a spoken line when one is close (a cut on a new sentence feels natural)"""
    a, b = shot["at"], shot["end"]
    cuts = []
    for k in range(1, pieces):
        ideal = a + (b - a) * k / pieces
        near = [t for t in line_starts if abs(t - ideal) <= 0.9 and a + MIN_PIECE <= t <= b - MIN_PIECE]
        cuts.append(round(min(near, key=lambda t: abs(t - ideal)) if near else ideal, 3))
    return sorted(set(cuts))


def _piece(shot: dict, i: int, t0: float, t1: float, a0: float, a1: float, prev: dict) -> dict:
    """piece i (>= 1) of `shot`, which covers [t0, t1) of the original [a0, a1)"""
    p = copy.deepcopy(shot)
    p["at"], p["end"] = round(t0, 3), round(t1, 3)
    p["transition"] = "cut"
    p["effect"] = ""                                           # a shake or a flash was one event of the original shot
    p["framing"] = ALT_FRAME.get(prev["framing"], "medium")
    p["camera"] = ALT_CAM.get(prev["camera"], "drift")
    p["focus_x"] = round(min(90, max(10, shot["focus_x"] + (7 if i % 2 else -7))), 1)
    p["note"] = (shot.get("note") or "")[:70] + " (continued)"
    span = (a1 - a0) or 1.0
    fa, fb = (t0 - a0) / span, (t1 - a0) / span
    for a in p["actors"]:
        x0, x1 = a["x0"], a["x1"]                              # the walk goes on: this piece covers fa..fb of it
        a["x0"], a["x1"] = round(x0 + (x1 - x0) * fa, 1), round(x0 + (x1 - x0) * fb, 1)
        a.pop("t0", None), a.pop("t1", None)
        a["beats"] = [b for b in a.get("beats", []) if t0 <= b["t"] < t1]
        if a["beats"] and a.get("talk") is False:
            a["talk"] = False
    props = []
    for pr in p["props"]:
        t = pr.get("t0", a0)
        if t >= t1:
            continue                                           # revealed in a later piece
        if t < t0:
            pr = dict(pr, move="none", t0=round(t0 - 5, 3))    # already on screen: no second pop
        props.append(pr)
    p["props"] = props
    p["callouts"] = [c for c in p["callouts"] if t0 <= c.get("t", a0) < t1]
    return p


def split_long_shots(shots: list[dict], line_starts: list[float], max_s: float, early_max_s: float = 0.0, early_until: float = 0.0) -> int:
    """Cuts every shot longer than max_s into equal pieces (at most 3); the shots that start before `early_until` use early_max_s when it is smaller
    (the first seconds decide whether a viewer stays). Edits the list in place; returns the number of cuts."""
    if not max_s or max_s <= 0:
        return 0
    out, cuts = [], 0
    for s in shots:
        limit = min(max_s, early_max_s) if early_max_s and s["at"] < early_until else max_s
        dur = s["end"] - s["at"]
        if dur <= limit or dur < 2 * MIN_PIECE:
            out.append(s)
            continue
        pieces = min(3, max(2, math.ceil(dur / limit)))
        while pieces > 2 and dur / pieces < MIN_PIECE:
            pieces -= 1
        edges = [s["at"], *_cut_points(s, line_starts, pieces), s["end"]]
        a0, a1 = s["at"], s["end"]
        made, prev = [], s
        for i in range(1, len(edges) - 1):                     # the later pieces are made from the original shot, before it is shortened
            prev = _piece(s, i, edges[i], edges[i + 1], a0, a1, prev)
            made.append(prev)
        t1, span = edges[1], (a1 - a0) or 1.0                  # the first piece keeps the original dict: only what belongs before the first cut
        s["end"] = round(t1, 3)
        for a in s["actors"]:
            a["x1"] = round(a["x0"] + (a["x1"] - a["x0"]) * (t1 - a0) / span, 1)
            a["beats"] = [b for b in a.get("beats", []) if b["t"] < t1]
        s["props"] = [pr for pr in s["props"] if pr.get("t0", a0) < t1]
        s["callouts"] = [c for c in s["callouts"] if c.get("t", a0) < t1]
        pieces_out = [s, *made]
        out.extend(pieces_out)
        cuts += len(edges) - 2
    shots[:] = out
    return cuts


def unfreeze_cameras(shots: list[dict], static_max_s: float) -> int:
    """a 'static' camera on a shot longer than static_max_s drifts (another move than the shot before, so two shots in a row never look the same)"""
    n = 0
    for i, s in enumerate(shots):
        if s.get("camera") == "static" and static_max_s and s["end"] - s["at"] > static_max_s:
            s["camera"] = "drift" if not i or shots[i - 1].get("camera") != "drift" else "push_in"
            n += 1
    return n


def enforce_closeups(shots: list[dict], min_share: float, max_share: float) -> int:
    """close-up share of the story shots between min_share and max_share. Faces are only made big in shots with exactly one person, never next to
    another close-up (two in a row are one long stare)."""
    n = len(shots)
    if not n:
        return 0
    close = lambda s: s["framing"] in ("close", "extreme_close")
    changed = 0
    have = sum(1 for s in shots if close(s))
    for i, s in enumerate(shots):
        if have >= math.ceil(min_share * n):
            break
        near = (i and close(shots[i - 1])) or (i + 1 < n and close(shots[i + 1]))
        if len(s["actors"]) == 1 and s["framing"] in ("medium", "full", "wide") and not near and s["end"] - s["at"] >= 1.6:
            s["framing"] = "close"
            have += 1
            changed += 1
    cap = int(max_share * n)
    for s in [x for x in shots if close(x)][cap:]:
        s["framing"] = "medium"
        changed += 1
    return changed


def apply(shots: list[dict], line_starts: list[float], knobs: dict) -> list[str]:
    """all pacing repairs, steered by the strategy's knobs; returns one note per kind of repair (for the storyboard log)"""
    notes = []
    cuts = split_long_shots(shots, line_starts, float(knobs.get("max_shot_s", 6.2)) if knobs.get("target_shot_s") else 0.0,
                            early_max_s=min(float(knobs.get("max_shot_s", 6.2)), 3.4) if knobs.get("target_shot_s") else 0.0, early_until=8.0)
    if cuts:
        notes.append(f"pacing: {cuts} long shot(s) cut in pieces (max {knobs.get('max_shot_s')} s, strategy)")
    fz = unfreeze_cameras(shots, float(knobs.get("static_max_s", 1.5)))
    if fz:
        notes.append(f"pacing: {fz} still camera(s) set to drift (a static camera for more than {knobs.get('static_max_s')} s looks frozen)")
    return notes
