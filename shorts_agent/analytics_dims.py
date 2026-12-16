"""The dimensions the channel compares its videos by (kind of mystery, hook, animation, publish time). Light module on purpose: no YouTube or
database imports, so the learning code and its tests can use it alone."""
from __future__ import annotations


def _b(v, cuts, labels):
    for c, l in zip(cuts, labels):
        if v < c:
            return l
    return labels[-1]


def _hour_bucket(r):
    h = r.get("published_hour")
    return None if h is None else ("00-05" if h < 6 else "06-11" if h < 12 else "12-17" if h < 18 else "18-23") + " UTC"


YN = lambda k: (lambda r: "yes" if r[k] else "no")
DIMS = [
    ("kind", "Kind of mystery", "topic", lambda r: r["kind"]),
    ("end_type", "How the video ends", "topic", lambda r: r.get("end_type") or None),
    ("hook_len", "Hook length", "hook", lambda r: _b(r["hook_words"], (7, 10), ("up to 6 words", "7-9 words", "10+ words"))),
    ("hook_number", "Hook has a number", "hook", YN("hook_number")),
    ("hook_contrast", "Hook has a contradiction word", "hook", YN("hook_contrast")),
    ("hook_question", "Hook is a question", "hook", YN("hook_question")),
    ("hook_year", "Hook starts with a year", "hook", YN("hook_year_first")),
    ("end_question", "Ends with a question", "hook", YN("end_question")),
    ("shot_len", "Average shot length", "animation", lambda r: _b(r["avg_shot_s"], (2.5, 3.5), ("under 2.5 s", "2.5-3.5 s", "over 3.5 s")) if r["avg_shot_s"] else None),
    ("moving", "Moving objects", "animation", lambda r: _b(r["moving_props"], (3, 5), ("0-2", "3-4", "5+"))),
    ("night", "Night and dusk scenes", "animation", lambda r: _b(r["night_pct"], (30, 70), ("under 30%", "30-70%", "over 70%"))),
    ("closeups", "Close-ups", "animation", lambda r: _b(r["closeup_pct"], (15, 30), ("under 15%", "15-30%", "over 30%"))),
    ("callouts", "Text callouts", "animation", lambda r: _b(r["callouts"], (3, 6), ("0-2", "3-5", "6+"))),
    ("duration", "Video length", "animation", lambda r: _b(r["duration"], (35, 45), ("under 35 s", "35-45 s", "45 s and more")) if r["duration"] else None),
    ("music", "Music", "animation", lambda r: r["music"] or None),
    ("voice", "Voice", "animation", lambda r: r["voice"] or None),
    ("pub_hour", "Publish time", "publish", _hour_bucket),
]
