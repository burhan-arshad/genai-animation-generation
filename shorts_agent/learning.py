"""The channel's learning memory: YouTube analytics -> performance analysis -> insights with confidence -> experiments -> a generation strategy for the
next video -> the video -> YouTube analytics again.

Everything here works on plain rows (dicts of one uploaded video: views, retention, features...) and on jobs.db, nothing else, so it can be tested without
YouTube and run offline on an exported channel_analytics.json (`python -m shorts_agent.learning channel_analytics.json`).

What it will NOT do: claim that a thing caused a result. Every insight is a correlation across N videos with its sample size, an interval, a p-value
corrected for the number of things tested, and a confidence level (LOW / MEDIUM / HIGH). Only MEDIUM and HIGH insights may become generation
defaults; LOW ones are listed as "under test". The way to find out what really works is the experiment tracker (one variable at a time, balanced
arms, a minimum sample, a permutation test), and every video stores the strategy it was made with.

Tables (all in jobs.db, created on first use, nothing existing is touched):
  learn_items(kind, key, json, updated)   insights, shot findings, retention drops, adopted knobs
  learn_history(id, kind, key, ts, json)  append-only: what changed and why (confidence changes, rejections, experiment conclusions)
  learn_experiments(...)                  hypothesis, arms, status, result, conclusion, whether it continues
  learn_strategy(job_id, json, ...)       the strategy each video was generated with, and what each stage actually applied"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import sys
import time

from . import stats_lib as S

# ───────────── settings (environment variables, all optional) ─────────────
MATURE_DAYS = lambda: float(os.getenv("LEARN_MATURE_DAYS", "7") or 7)       # a video is compared with others only after this many days (views7 = its first 7 days)
MIN_AGE_DAYS = 2.0                                                            # younger than this: no score at all
MIN_RET_VIEWS = lambda: int(os.getenv("LEARN_MIN_RET_VIEWS", "10") or 10)    # fewer viewers than this: retention and engagement are MISSING, not zero
K_RET, K_ENG = 40.0, 100.0                                                    # shrinkage strength (in viewers): see S.shrink
WEIGHTS = {"ret": 0.5, "views": 0.3, "eng": 0.2}
MIN_GROUP = 3                                                                 # a group smaller than this is never compared
EXPLORE = lambda: float(os.getenv("LEARN_EXPLORE", "25") or 25) / 100
MIN_PER_ARM = lambda: int(os.getenv("LEARN_EXP_MIN_PER_ARM", "6") or 6)       # mature videos per arm before an experiment may conclude
ARM_TARGET = lambda: MIN_PER_ARM() + 2                                        # videos assigned per arm (spare ones: some may never mature)

DEFAULT_KNOBS = {
    "intro_lines_max": 3,          # how many lines the host speaks on camera before the story starts (filmboard: intro_lines 1-3)
    "target_shot_s": 0.0,          # 0 = off; else shots longer than max_shot_s are cut in two (pacing.py)
    "max_shot_s": 6.2,             # filmboard.MAX_SHOT
    "closeup_max_share": 0.30,
    "closeup_min_share": 0.0,
    "hook_max_words": 12,
    "min_moving": 0,               # 0 = filmboard's own default
    "static_max_s": 1.5,           # craft rule, not a learned one: a camera that does not move for longer than this looks frozen
}

# experiments: one variable at a time. arms = knob overrides; the first arm is the baseline.
EXPERIMENTS = {
    "intro_lines": {"priority": 1, "hypothesis": "A shorter host intro (the story starts after 1 line instead of 2-3) reduces the viewer drop at 4-7 s.",
                    "why": "In the channel's retention curves the biggest drop is between 4.9 and 7.1 s in most videos, when the host intro ends and the story starts.",
                    "arms": {"control": {}, "short_intro": {"intro_lines_max": 1}}},
    "shot_pacing": {"priority": 2, "hypothesis": "Cutting shots longer than 3.6 s in two keeps more viewers than long shots.",
                    "why": "Average shot length was 2.4-4.5 s; slow shots are a suspected cause of drops (a hypothesis, not a finding).",
                    "arms": {"control": {}, "fast_cuts": {"target_shot_s": 3.0, "max_shot_s": 3.6}}},
    "hook_length": {"priority": 3, "hypothesis": "A hook of 8 words or fewer holds more viewers than a longer one.",
                    "why": "Hook length is the only hook feature that varies in the data, and it correlates (weakly) with retention.",
                    "arms": {"control": {}, "short_hook": {"hook_max_words": 8}}},
    "closeups": {"priority": 4, "hypothesis": "At least 20% close-ups (faces) keep more viewers than few close-ups.",
                 "why": "Close-up share varied from 0 to 30% and correlated weakly and positively with retention.",
                 "arms": {"control": {}, "more_closeups": {"closeup_min_share": 0.2}}},
}

# a MEDIUM/HIGH insight on one of these dimensions moves the default of a knob (only when the better value is clear)
RULE_KNOBS = {
    ("shot_len", "under 2.5 s"): {"target_shot_s": 2.5, "max_shot_s": 3.2},
    ("shot_len", "2.5-3.5 s"): {"target_shot_s": 3.0, "max_shot_s": 4.0},
    ("closeups", "15-30%"): {"closeup_min_share": 0.15},
    ("closeups", "over 30%"): {"closeup_min_share": 0.30, "closeup_max_share": 0.40},
    ("closeups", "under 15%"): {"closeup_max_share": 0.15},
    ("hook_len", "up to 6 words"): {"hook_max_words": 7},
    ("hook_len", "7-9 words"): {"hook_max_words": 9},
    ("moving", "3-4"): {"min_moving": 3},
    ("moving", "5+"): {"min_moving": 5},
}


# ───────────── storage ─────────────
def _con():
    from . import store
    con = store.db()
    con.execute("CREATE TABLE IF NOT EXISTS learn_items(kind TEXT, key TEXT, json TEXT, updated REAL, PRIMARY KEY(kind, key))")
    con.execute("CREATE TABLE IF NOT EXISTS learn_history(id INTEGER PRIMARY KEY, kind TEXT, key TEXT, ts REAL, json TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS learn_experiments(id INTEGER PRIMARY KEY, var TEXT, hypothesis TEXT, arms TEXT, baseline TEXT, status TEXT, "
                "min_per_arm INTEGER, created REAL, concluded REAL, conclusion TEXT, result TEXT, keep_going INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS learn_strategy(job_id INTEGER PRIMARY KEY, json TEXT, created REAL, experiment_id INTEGER, arm TEXT)")
    con.commit()
    return con


def _j(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


def _now() -> float:
    return time.time()


def _history(con, kind: str, key: str, data: dict) -> None:
    con.execute("INSERT INTO learn_history(kind, key, ts, json) VALUES(?,?,?,?)", (kind, key, _now(), _j(data)))


def items(kind: str) -> list[dict]:
    return [json.loads(r["json"]) for r in _con().execute("SELECT json FROM learn_items WHERE kind=? ORDER BY updated DESC", (kind,))]


def _put(con, kind: str, key: str, data: dict) -> None:
    con.execute("INSERT OR REPLACE INTO learn_items(kind, key, json, updated) VALUES(?,?,?,?)", (kind, key, _j(data), _now()))


# ───────────── the score ─────────────
def _parse(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def age_days(r: dict, now: dt.datetime | None = None) -> float | None:
    pub = _parse(r.get("published") or "")
    if not pub:
        return None
    now = now or dt.datetime.now(dt.timezone.utc)
    if pub.tzinfo is None:
        pub = pub.replace(tzinfo=dt.timezone.utc)
    return (now - pub).total_seconds() / 86400


def _ret(r: dict):
    return r.get("pct7") if r.get("pct7") is not None else r.get("avg_pct")


def _views(r: dict) -> int:
    v = r.get("views7") if r.get("views7") is not None else r.get("views")
    return int(v or 0)


def score_rows(rows: list[dict], now: dt.datetime | None = None) -> list[dict]:
    """Adds `perf` (0..1) and its parts to every row; raw metrics are never touched.

    perf = 0.5 retention + 0.3 views + 0.2 engagement, each one a rank (percentile) among MATURE public videos, so one viral video cannot dominate.
      retention   average % viewed, shrunk towards the channel median with the weight of 40 viewers: 2 viewers who watched 100% do not make a great video
      views       views in the first 7 days (a young video is not compared with an old one), including a real 0: YouTube chose not to show the video
      engagement  (likes + comments + 2*shares) / views, shrunk towards the channel rate with the weight of 100 views
    A video with fewer than LEARN_MIN_RET_VIEWS (10) views has no retention and no engagement score: they are MISSING and the weights of the others are
    re-balanced, they are not counted as zero. A video younger than LEARN_MATURE_DAYS (7) gets a `provisional` score and is left out of every insight
    and experiment (`mature` False). Private videos and videos younger than 2 days get no score."""
    now = now or dt.datetime.now(dt.timezone.utc)
    for r in rows:
        r.update(perf=None, perf_parts=None, ret_shrunk=None, mature=False, provisional=False)
    pub = [r for r in rows if r.get("privacy") == "public" and (age_days(r, now) or 0) >= MIN_AGE_DAYS]
    mature = [r for r in pub if age_days(r, now) >= MATURE_DAYS()]
    mature_ids = {id(r) for r in mature}
    if len(mature) < 3:
        return rows
    mv = MIN_RET_VIEWS()
    usable = lambda r: (r.get("views") or 0) >= mv and _ret(r) is not None
    pool_ret = [_ret(r) for r in mature if usable(r)]
    prior_ret = S.median(pool_ret) if pool_ret else 35.0
    tot_v = sum(r.get("views") or 0 for r in mature if usable(r))
    tot_e = sum((r.get("likes") or 0) + (r.get("comments") or 0) + 2 * (r.get("shares") or 0) for r in mature if usable(r))
    prior_eng = tot_e / tot_v if tot_v else 0.0

    def ret_s(r):
        return S.shrink(_ret(r), r.get("views") or 0, prior_ret, K_RET) if usable(r) else None

    def eng_s(r):
        v = r.get("views") or 0
        e = (r.get("likes") or 0) + (r.get("comments") or 0) + 2 * (r.get("shares") or 0)
        return S.shrink(e / v, v, prior_eng, K_ENG) if usable(r) and v else None

    pool_views = [_views(r) for r in mature]
    pool_rs = [ret_s(r) for r in mature if usable(r)]
    pool_es = [eng_s(r) for r in mature if usable(r) and eng_s(r) is not None]
    for r in pub:
        rs, es = ret_s(r), eng_s(r)
        parts = {"views": S.percentile_in(pool_views, _views(r)), "ret": S.percentile_in(pool_rs, rs) if rs is not None else None,
                 "eng": S.percentile_in(pool_es, es) if es is not None else None}
        have = {k: v for k, v in parts.items() if v is not None}
        if not have:
            continue
        r["perf"] = round(sum(WEIGHTS[k] * v for k, v in have.items()) / sum(WEIGHTS[k] for k in have), 3)
        r["perf_parts"] = {k: (round(v, 3) if v is not None else None) for k, v in parts.items()}
        r["ret_shrunk"] = round(rs, 2) if rs is not None else None
        r["mature"] = id(r) in mature_ids
        r["provisional"] = not r["mature"]
    return rows


def mature_scored(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("perf") is not None and r.get("mature")]


# ───────────── insights with confidence ─────────────
def _group_stats(rs: list[dict]) -> dict:
    perfs = [r["perf"] for r in rs]
    rets = [r["ret_shrunk"] for r in rs if r.get("ret_shrunk") is not None]
    return {"n": len(rs), "mean": round(S.mean(perfs), 3), "median": round(S.median(perfs), 3),
            "retention_median": round(S.median(rets), 1) if rets else None, "views_median": S.median([_views(r) for r in rs]),
            "evidence": [r["id"] for r in sorted(rs, key=lambda r: -r["perf"])[:12]]}


_ANALYZE_CACHE: dict = {}


def analyze(rows: list[dict], dims: list[tuple]) -> list[dict]:
    """cached: the dashboard asks again and again with the same data, and the permutation tests take a few seconds"""
    sc = mature_scored(rows)
    key = (tuple(sorted((r["id"], r["perf"], r.get("has_features", 1)) for r in sc)), tuple(d[0] for d in dims))
    if key not in _ANALYZE_CACHE:
        if len(_ANALYZE_CACHE) > 3:
            _ANALYZE_CACHE.clear()
        _ANALYZE_CACHE[key] = _analyze(rows, dims)
    return json.loads(json.dumps(_ANALYZE_CACHE[key]))


def _analyze(rows: list[dict], dims: list[tuple]) -> list[dict]:
    """One candidate insight per (dimension, best value) and (dimension, worst value) among MATURE scored videos: its group against all the other videos
    of that dimension. Returns them with effect size, a permutation p-value, a bootstrap interval, a Benjamini-Hochberg q-value for the number of
    things tested, the confidence level, and the other features that move together with it (so it is not credited with their effect)."""
    sc = mature_scored(rows)
    featured = [r for r in sc if r.get("has_features", 1)]
    cands, member = [], {}
    for key, label, grp, fn in dims:
        pool = featured if grp in ("hook", "animation") else sc
        by: dict = {}
        for r in pool:
            v = fn(r)
            if v is not None:
                by.setdefault(v, []).append(r)
        big = {v: g for v, g in by.items() if len(g) >= MIN_GROUP}
        if len(big) < 1 or len(by) < 2:
            continue
        mean_of = lambda g: S.mean([r["perf"] for r in g])
        order = sorted(big, key=lambda v: -mean_of(big[v]))
        picks = [order[0]] + ([order[-1]] if len(by) > 2 and len(order) > 1 else [])
        for v in picks:
            g = big[v]
            rest = [r for w, gg in by.items() if w != v for r in gg]
            if len(rest) < MIN_GROUP:
                continue
            c = S.compare([r["perf"] for r in g], [r["perf"] for r in rest])
            ids = {r["id"] for r in pool}
            member[(key, v)] = {r["id"]: (r in g) for r in pool}
            cands.append({"key": f"{key}:{v}", "dim": key, "label": label, "group": grp, "value": v, "direction": "better" if c["effect"] > 0 else "worse",
                          **{f"group_{k}": x for k, x in _group_stats(g).items()}, "rest_n": len(rest), "rest_mean": round(S.mean([r["perf"] for r in rest]), 3),
                          "effect": round(c["effect"], 3), "p": round(c["p"], 4), "ci80": [round(x, 3) for x in c["ci80"]], "ci90": [round(x, 3) for x in c["ci90"]],
                          "_ci80": c["ci80"], "_ci90": c["ci90"], "pool_n": len(ids)})
    qs = S.bh_qvalues([c["p"] for c in cands]) if cands else []
    for c, q in zip(cands, qs):
        c["q"] = round(q, 4)
        c["confidence"] = S.confidence(c["group_n"], c["rest_n"], c["effect"], c["p"], q, c.pop("_ci80"), c.pop("_ci90"))
    keys = list(member)
    for c in cands:
        mine = member[(c["dim"], c["value"])]
        near = []
        for k2 in keys:
            if k2[0] == c["dim"]:
                continue
            other = member[k2]
            common = [i for i in mine if i in other]
            if len(common) >= 8:
                f = S.phi([mine[i] for i in common], [other[i] for i in common])
                if abs(f) >= 0.5:
                    near.append((abs(f), f"{k2[0]}={k2[1]} ({'moves with' if f > 0 else 'opposite to'} it, phi {f:+.2f})"))
        c["confounds"] = [t for _, t in sorted(near, reverse=True)[:3]]
        c["note"] = (f"Correlation across {c['pool_n']} videos, not proof of cause." + (" It moves together with other features, so it cannot be credited alone." if c["confounds"] else ""))
    cands.sort(key=lambda c: (-S.LEVELS.index(c["confidence"]), -abs(c["effect"])))
    return cands


STATUS = {"LOW": "testing", "MEDIUM": "supported", "HIGH": "established"}


def save_insights(cands: list[dict]) -> dict:
    """Keeps the insights over time: when they appeared, how they changed, and when evidence that was MEDIUM/HIGH weakened (status 'rejected').
    An insight that an experiment contradicted keeps the status 'invalidated' until its evidence is HIGH again."""
    con = _con()
    now = _now()
    prev = {i["key"]: i for i in items("insight")}
    out = {"new": 0, "changed": 0, "rejected": 0}
    seen = set()
    for c in cands:
        seen.add(c["key"])
        old = prev.get(c["key"])
        c["first_seen"] = old["first_seen"] if old else now
        c["updated"] = now
        status = STATUS[c["confidence"]]
        if old and old.get("status") == "invalidated" and c["confidence"] != "HIGH":
            status = "invalidated"
        elif old and old.get("status") in ("supported", "established") and c["confidence"] == "LOW":
            status = "rejected"
            out["rejected"] += 1
        c["status"] = status
        c["history"] = ((old or {}).get("history") or [])[-19:] + [{"ts": now, "n": c["group_n"], "effect": c["effect"], "confidence": c["confidence"]}]
        if not old:
            out["new"] += 1
            _history(con, "insight", c["key"], {"event": "new", "confidence": c["confidence"], "n": c["group_n"], "effect": c["effect"]})
        elif old["confidence"] != c["confidence"] or old.get("status") != status:
            out["changed"] += 1
            _history(con, "insight", c["key"], {"event": "changed", "from": [old["confidence"], old.get("status")], "to": [c["confidence"], status],
                                                "n": c["group_n"], "effect": c["effect"]})
        _put(con, "insight", c["key"], c)
    for key, old in prev.items():                       # no longer testable (the groups shrank or vanished): kept, marked, never deleted
        if key not in seen and old.get("status") not in ("rejected", "invalidated"):
            old.update(status="rejected", confidence="LOW", updated=now, note="No longer enough data to test this.")
            out["rejected"] += 1
            _history(con, "insight", key, {"event": "rejected", "why": "no longer testable"})
            _put(con, "insight", key, old)
    con.commit()
    return out


def rules() -> list[dict]:
    """The insights the generator may act on: MEDIUM or HIGH, still supported, and better than the rest."""
    return [i for i in items("insight") if i.get("status") in ("supported", "established") and i.get("confidence") in ("MEDIUM", "HIGH") and i.get("direction") == "better"]


# ───────────── where viewers leave: retention -> shots ─────────────
def _at(curve: list[float], dur: float, t: float) -> float:
    n = len(curve)
    return curve[min(n - 1, max(0, round(t / dur * n) - 1))]


def shot_table(vids: list[dict]) -> list[dict]:
    """vids = [{id, duration, curve, timeline:{shots:[[at, framing, set, camera, end?, actors?, props?, moving?, callouts?, time?, effect?], ...]}}]
    -> one row per shot with the share of the audience that left during it, compared with how fast viewers normally leave at that moment of a video
    (the average of all videos at that second): `excess` = percentage points of the starting audience lost per second, above (+) or below (-) normal."""
    vids = [v for v in vids if v.get("curve") and len(v["curve"]) >= 10 and (v.get("duration") or 0) > 8 and (v.get("timeline") or {}).get("shots")]
    if not vids:
        return []
    top = int(max(v["duration"] for v in vids)) + 1
    base = []
    for s in range(top):
        xs = [(_at(v["curve"], v["duration"], s) - _at(v["curve"], v["duration"], s + 1)) for v in vids if v["duration"] > s + 1]
        base.append(S.mean(xs) if xs else 0.0)
    smooth = [S.mean(base[max(0, i - 1):i + 2]) for i in range(top)]
    rows = []
    for v in vids:
        shots = v["timeline"]["shots"]
        for k, s in enumerate(shots):
            t0 = max(0.0, float(s[0]))
            t1 = float(s[4]) if len(s) > 4 and s[4] else (float(shots[k + 1][0]) if k + 1 < len(shots) else v["duration"])
            t1 = min(t1, v["duration"])
            if t1 - t0 < 0.6:
                continue
            loss = _at(v["curve"], v["duration"], t0) - _at(v["curve"], v["duration"], t1)
            steps = [t0 + (t1 - t0) * (i + 0.5) / 4 for i in range(4)]
            expected = S.mean([smooth[min(top - 1, int(t))] for t in steps]) * (t1 - t0)
            new = len(s) > 5
            story_started = any(x[2] != "study" for x in shots[:k + 1])
            rows.append({"video": v["id"], "t0": round(t0, 2), "t1": round(t1, 2), "dur": round(t1 - t0, 2), "framing": s[1], "set": s[2], "camera": s[3],
                         "host": s[2] == "study", "first_story": s[2] != "study" and not any(x[2] != "study" for x in shots[:k]),
                         "story_started": story_started,
                         "actors": s[5] if new else None, "moving": s[7] if new else None, "callouts": s[8] if new else None, "time": s[9] if len(s) > 9 else None,
                         "excess": round((loss - expected) / (t1 - t0) * 100, 3)})
    return rows


SHOT_DIMS = [
    ("host_shot", "The host talking in the study", lambda r: "yes" if r["host"] else "no"),
    ("first_story", "The first story shot after the host intro", lambda r: "yes" if r["first_story"] else ("no" if not r["host"] else None)),
    ("shot_len", "Shot length", lambda r: "under 2.5 s" if r["dur"] < 2.5 else "2.5-3.5 s" if r["dur"] < 3.5 else "over 3.5 s"),
    ("window", "Moment of the video", lambda r: "first 6 s" if r["t0"] < 6 else "6-12 s" if r["t0"] < 12 else "after 12 s"),
    ("framing", "Framing", lambda r: r["framing"] or None),
    ("camera", "Camera move", lambda r: r["camera"] or None),
    ("static", "Camera does not move", lambda r: "yes" if r["camera"] == "static" else "no"),
    ("actors", "People on screen", lambda r: None if r["actors"] is None else ("none" if r["actors"] == 0 else "1" if r["actors"] == 1 else "2+")),
    ("moving", "Moving objects", lambda r: None if r["moving"] is None else ("yes" if r["moving"] else "no")),
    ("callout", "Text callout", lambda r: None if r["callouts"] is None else ("yes" if r["callouts"] else "no")),
    ("time", "Time of day", lambda r: r["time"] or None),
]


def shot_findings(vids: list[dict]) -> list[dict]:
    """Which kinds of shot viewers leave faster than normal. The unit of evidence is the VIDEO (shots of one video are not independent), so the
    interval resamples whole videos. LOW unless >= 6 videos, >= 10 shots, an effect of >= 0.15 points per second and an 80% interval that excludes 0
    (MEDIUM); >= 12 videos, >= 24 shots, >= 0.25 points per second and a 90% interval that excludes 0 (HIGH). A positive `excess` means viewers left faster than usual DURING those shots: the shot may be the cause,
    or the line that was spoken, or something else at that moment; this cannot tell them apart."""
    rows = shot_table(vids)
    out = []
    for key, label, fn in SHOT_DIMS:
        by: dict = {}
        for r in rows:
            v = fn(r)
            if v is not None:
                by.setdefault(v, []).append(r)
        for v, g in by.items():
            nv = len({r["video"] for r in g})
            if len(g) < 6 or nv < 3:
                continue
            ci = S.cluster_mean_ci([(r["video"], r["excess"]) for r in g])
            excl = lambda c: c[0] > 0 or c[1] < 0
            big = abs(ci["mean"])                                 # a tiny effect with a narrow interval is not worth acting on
            conf = ("HIGH" if nv >= 12 and len(g) >= 24 and big >= 0.25 and excl(ci["ci90"]) else
                    "MEDIUM" if nv >= 6 and len(g) >= 10 and big >= 0.15 and excl(ci["ci80"]) else "LOW")
            out.append({"key": f"{key}:{v}", "dim": key, "label": label, "value": v, "shots": len(g), "videos": nv, "excess_pp_per_s": round(ci["mean"], 2),
                        "ci80": [round(x, 2) for x in ci["ci80"]], "confidence": conf, "direction": "leave faster" if ci["mean"] > 0 else "leave slower",
                        "note": "Correlation: viewers' leaving during these shots, not proof that the shots caused it."})
    out.sort(key=lambda f: (-S.LEVELS.index(f["confidence"]), -abs(f["excess_pp_per_s"])))
    return out


def save_shot_findings(found: list[dict]) -> None:
    con = _con()
    old = {i["key"]: i for i in items("shot")}
    for f in found:
        o = old.get(f["key"])
        f["updated"] = _now()
        if not o or o.get("confidence") != f["confidence"]:
            _history(con, "shot", f["key"], {"event": "new" if not o else "changed", "confidence": f["confidence"], "excess": f["excess_pp_per_s"], "videos": f["videos"]})
        _put(con, "shot", f["key"], f)
    con.commit()


def save_drops(rr: list[dict]) -> int:
    """retention_rows() output -> every video's biggest drops with the line and shot on screen (persisted: the project folder may be cleaned away)"""
    con = _con()
    n = 0
    for r in rr:
        for d in r.get("drops", []):
            _put(con, "drop", f"{r['id']}:{d['t']}", {"video": r["id"], "topic": r.get("topic"), "t": d["t"], "loss": d["loss"], "line": d.get("line"), "shot": d.get("shot"),
                                                     "views": r.get("views"), "duration": r.get("duration")})
            n += 1
    con.commit()
    return n


def drop_pattern(rr: list[dict]) -> dict | None:
    """Do the biggest drops of different videos fall at the same moment? (the strongest cross-video pattern a small channel can have)"""
    ts = [max(r["drops"], key=lambda d: d["loss"])["t"] for r in rr if r.get("drops")]
    if len(ts) < 5:
        return None
    ts.sort()
    best = max(range(len(ts)), key=lambda i: sum(1 for t in ts if ts[i] <= t <= ts[i] + 2.5))
    lo, hi = ts[best], ts[best] + 2.5
    k, n = sum(1 for t in ts if lo <= t <= hi), len(ts)
    share = k / n
    # videos have different lengths (34-57 s) but the drops sit at the same ABSOLUTE second: that points to something every video has at that moment
    # (the end of the host intro, the swipe decision of a Short), not to the story. Shares, not a p-value: the average curve already falls fastest there.
    return {"videos": n, "window_s": [round(lo, 1), round(hi, 1)], "videos_in_window": k, "share": round(share, 2), "median_s": ts[n // 2],
            "confidence": "HIGH" if n >= 12 and share >= 0.7 else "MEDIUM" if n >= 6 and share >= 0.6 else "LOW",
            "note": "The biggest drop of most videos falls in the same few seconds, whatever the story: a structural cause (the intro) is more likely than a bad scene."}


# ───────────── experiments ─────────────
def _exp_row(r) -> dict:
    d = dict(r)
    d["arms"] = json.loads(d["arms"] or "{}")
    d["result"] = json.loads(d["result"]) if d.get("result") else None
    return d


def experiments() -> list[dict]:
    return [_exp_row(r) for r in _con().execute("SELECT * FROM learn_experiments ORDER BY id DESC")]


def running_experiment() -> dict | None:
    r = _con().execute("SELECT * FROM learn_experiments WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
    return _exp_row(r) if r else None


def ensure_experiment() -> dict | None:
    """One experiment at a time (so one variable changes at a time). When none is running, the next one starts: the variable with the best reason
    to be tested that was not concluded as 'no clear difference' or 'adopted' before."""
    cur = running_experiment()
    if cur:
        return cur
    con = _con()
    done = {r["var"]: r["conclusion"] for r in con.execute("SELECT var, conclusion FROM learn_experiments WHERE status='concluded'")}
    for var, spec in sorted(EXPERIMENTS.items(), key=lambda kv: kv[1]["priority"]):
        if var in done:
            continue
        cur_id = con.execute("INSERT INTO learn_experiments(var, hypothesis, arms, baseline, status, min_per_arm, created, keep_going) VALUES(?,?,?,?,?,?,?,1)",
                             (var, spec["hypothesis"], _j(spec["arms"]), next(iter(spec["arms"])), "running", MIN_PER_ARM(), _now())).lastrowid
        _history(con, "experiment", str(cur_id), {"event": "started", "var": var, "hypothesis": spec["hypothesis"], "why": spec["why"]})
        con.commit()
        return _exp_row(con.execute("SELECT * FROM learn_experiments WHERE id=?", (cur_id,)).fetchone())
    return None


def assign_arm(exp: dict, job_id: int) -> str | None:
    """Balanced assignment: the arm with the fewest videos so far (ties: by job id). None when every arm has its videos: more videos would only
    wait for the results, so they are made with the baseline and not counted."""
    counts = {a: 0 for a in exp["arms"]}
    for r in _con().execute("SELECT arm FROM learn_strategy WHERE experiment_id=?", (exp["id"],)):
        if r["arm"] in counts:
            counts[r["arm"]] += 1
    if min(counts.values()) >= ARM_TARGET():
        return None
    low = min(counts.values())
    cands = [a for a, c in counts.items() if c == low]
    return cands[job_id % len(cands)]


def strategies() -> list[dict]:
    out = []
    for r in _con().execute("SELECT * FROM learn_strategy ORDER BY job_id DESC"):
        s = json.loads(r["json"])
        out.append(s)
    return out


def evaluate_experiments(rows: list[dict]) -> list[dict]:
    """Compares the arms of every running experiment on MATURE scored videos only. It never concludes before every arm has MIN_PER_ARM videos, and
    never calls an experiment successful on a lucky difference: the effect must be >= 0.08, the permutation p <= 0.10 and the 80% interval must exclude 0.
    Conclusions: supported (treatment better, adopted as a default that still needs validation), worse (treatment worse, rejected),
    no_clear_difference (12+ videos per arm and nothing), or 'continue'."""
    con = _con()
    by_id = {r["id"]: r for r in rows if r.get("perf") is not None and r.get("mature")}
    out = []
    for e in [_exp_row(r) for r in con.execute("SELECT * FROM learn_experiments WHERE status='running'")]:
        arms: dict = {a: [] for a in e["arms"]}
        for r in con.execute("SELECT job_id, arm FROM learn_strategy WHERE experiment_id=?", (e["id"],)):
            if r["arm"] in arms and r["job_id"] in by_id:
                arms[r["arm"]].append(by_id[r["job_id"]])
        assigned = {r["arm"]: r["n"] for r in con.execute("SELECT arm, COUNT(*) n FROM learn_strategy WHERE experiment_id=? GROUP BY arm", (e["id"],))}
        stat = {a: {"assigned": assigned.get(a, 0), "mature": len(g), **({k: v for k, v in _group_stats(g).items() if k != "n"} if g else {})} for a, g in arms.items()}
        base = e["baseline"]
        treat = [a for a in arms if a != base]
        res = {"arms": stat, "min_per_arm": e["min_per_arm"], "baseline": base}
        concl, keep = "continue", 1
        need = [f"{a} needs {e['min_per_arm'] - len(g)} more mature video(s)" for a, g in arms.items() if len(g) < e["min_per_arm"]]
        if treat and not need:
            t = treat[0]
            c = S.compare([r["perf"] for r in arms[t]], [r["perf"] for r in arms[base]])
            res["comparison"] = {"treatment": t, "effect": round(c["effect"], 3), "p": round(c["p"], 4), "ci80": [round(x, 3) for x in c["ci80"]]}
            excl = c["ci80"][0] > 0 or c["ci80"][1] < 0
            if abs(c["effect"]) >= 0.08 and c["p"] <= 0.10 and excl:
                concl, keep = ("supported" if c["effect"] > 0 else "worse"), 0
            elif min(len(g) for g in arms.values()) >= 2 * e["min_per_arm"]:
                concl, keep = "no_clear_difference", 0
        else:
            res["waiting"] = need
        if not keep:
            con.execute("UPDATE learn_experiments SET status='concluded', concluded=?, conclusion=?, result=?, keep_going=0 WHERE id=?", (_now(), concl, _j(res), e["id"]))
            _history(con, "experiment", str(e["id"]), {"event": "concluded", "conclusion": concl, "result": res})
            if concl == "supported":
                arm = e["arms"][treat[0]]
                _put(con, "adopted", e["var"], {"var": e["var"], "arm": treat[0], "knobs": arm, "experiment": e["id"], "since": _now(), "confidence": "MEDIUM",
                                                "note": "Adopted from one experiment: still needs validation, it is re-checked as more videos arrive."})
        else:
            con.execute("UPDATE learn_experiments SET result=? WHERE id=?", (_j(res), e["id"]))
        out.append({"id": e["id"], "var": e["var"], "conclusion": concl, "result": res})
    con.commit()
    return out


def adopted() -> list[dict]:
    return items("adopted")


# ───────────── the strategy of one video ─────────────
def formula_weights(rows: list[dict], hook_keys: list[str], end_keys: list[str]) -> dict:
    """A score for every hook formula and ending formula, for hooks.pick: the average perf of the videos that used it, shrunk towards the channel
    average with the weight of 4 videos, plus a bonus for being tried rarely (so a formula with 1 lucky video does not take over, and one that
    was never tried is not ignored): score = shrunk mean + 0.25 / sqrt(n + 1)."""
    sc = mature_scored(rows)
    prior = S.mean([r["perf"] for r in sc]) if sc else 0.5
    out = {"hooks": {}, "ends": {}}
    for field, key, pool in (("hook_type", "hooks", hook_keys), ("end_type", "ends", end_keys)):
        for k in pool:
            g = [r["perf"] for r in sc if r.get(field) == k]
            out[key][k] = round(S.shrink(S.mean(g) if g else prior, len(g), prior, 4) + 0.25 / math.sqrt(len(g) + 1), 4)
    return out


def choose_kind(rows: list[dict], recent_kinds: list[str], kinds: list[str], seed: int = 0) -> tuple[str, str]:
    """The kind of mystery of the next video, with the reason. Variety first: never the kind of the last two videos (when there are others), never
    more than half of the last ten. Learning second: a kind with MEDIUM/HIGH evidence of doing better is made more likely (x1.6), one with
    evidence of doing worse less likely (x0.6, never zero); LOW evidence changes nothing. LEARN_EXPLORE percent of the picks ignore the insights."""
    rnd = random.Random(seed * 104729 + 7)
    elig = [k for k in kinds if k not in recent_kinds[:2]] or list(kinds)
    last10 = recent_kinds[:10]
    elig = [k for k in elig if last10.count(k) <= max(1, len(last10) // 2)] or elig
    if rnd.random() < EXPLORE():
        return rnd.choice(elig), "exploration: random among the kinds that keep the variety"
    w = {k: 1.0 for k in elig}
    why = []
    for i in rules():
        if i["dim"] == "kind" and i["value"] in w:
            w[i["value"]] *= 1.6
            why.append(f"{i['value']} x1.6 ({i['confidence']} evidence, {i['group_n']} videos)")
    for i in items("insight"):
        if i["dim"] == "kind" and i["value"] in w and i.get("direction") == "worse" and i.get("status") in ("supported", "established"):
            w[i["value"]] *= 0.6
            why.append(f"{i['value']} x0.6 ({i['confidence']} evidence, {i['group_n']} videos)")
    pick = rnd.choices(list(w), weights=list(w.values()))[0]
    return pick, ("weighted by evidence: " + "; ".join(why)) if why else "no MEDIUM/HIGH evidence about kinds yet: variety only"


def job_strategy(job_id: int | None, rows: list[dict], kind: str = "", recent: dict | None = None, hook_keys: list[str] | None = None,
                 end_keys: list[str] | None = None, save: bool = True) -> dict:
    """The generation strategy of one video, built BEFORE it is generated from: the knobs' defaults, the adopted experiment results, MEDIUM/HIGH insights,
    the experiment this video is assigned to, and the formula scores. Every decision is listed with its source, so that later you can see what
    influenced the video. Stored in learn_strategy (and by the caller in the project folder as strategy.json); each stage then reports what it
    really applied with record_applied()."""
    knobs = dict(DEFAULT_KNOBS)
    decisions = [{"knob": k, "value": v, "source": "default"} for k, v in knobs.items()]
    log = lambda knob, value, source, why="": (decisions.append({"knob": knob, "value": value, "source": source, "why": why}), knobs.__setitem__(knob, value))
    for a in adopted():                                   # results of finished experiments (still to be validated)
        for k, v in a["knobs"].items():
            log(k, v, f"adopted:{a['var']}", f"experiment {a['experiment']} found '{a['arm']}' better ({a['confidence']}, needs validation)")
    used = set()
    for i in rules():                                     # MEDIUM/HIGH insights
        kn = RULE_KNOBS.get((i["dim"], i["value"]))
        if kn and not any(k in used for k in kn):
            for k, v in kn.items():
                used.add(k)
                log(k, v, f"insight:{i['key']}", f"{i['confidence']}: +{i['effect']} perf over the rest, {i['group_n']} vs {i['rest_n']} videos")
    exp, arm = None, None
    if os.getenv("LEARN_EXPERIMENTS", "1") != "0" and job_id:
        exp = ensure_experiment()
        arm = assign_arm(exp, job_id) if exp else None
        if exp and arm:
            for k, v in exp["arms"][arm].items():
                log(k, v, f"experiment:{exp['id']}:{arm}", exp["hypothesis"])
    w = formula_weights(rows, hook_keys or [], end_keys or [])
    s = {"version": 1, "job_id": job_id, "created": _now(), "knobs": knobs, "decisions": decisions,
         "experiment": ({"id": exp["id"], "var": exp["var"], "arm": arm, "baseline": exp["baseline"], "hypothesis": exp["hypothesis"]} if exp and arm else None),
         "topic": {"kind": kind or None}, "weights": w,
         "inputs": {"videos": len(rows), "mature_scored": len(mature_scored(rows)), "rules": [i["key"] for i in rules()],
                    "under_test": [i["key"] for i in items("insight") if i.get("status") == "testing"][:20]},
         "applied": {}}
    if save and job_id:
        con = _con()
        con.execute("INSERT OR REPLACE INTO learn_strategy(job_id, json, created, experiment_id, arm) VALUES(?,?,?,?,?)",
                    (job_id, _j(s), s["created"], exp["id"] if exp and arm else None, arm))
        _history(con, "strategy", str(job_id), {"knobs_changed": [d for d in decisions if d["source"] != "default"], "experiment": s["experiment"]})
        con.commit()
    return s


def strategy_of(job_id: int) -> dict | None:
    r = _con().execute("SELECT json FROM learn_strategy WHERE job_id=?", (job_id,)).fetchone()
    return json.loads(r["json"]) if r else None


def record_applied(job_id: int | None, stage: str, what: dict) -> None:
    """A stage (script, storyboard, ...) reports what it actually did with the strategy: 'asked for 1 intro line, the storyboard used 1'."""
    if not job_id:
        return
    try:
        s = strategy_of(job_id)
        if not s:
            return
        s.setdefault("applied", {})[stage] = what
        con = _con()
        con.execute("UPDATE learn_strategy SET json=? WHERE job_id=?", (_j(s), job_id))
        con.commit()
    except Exception as e:                                # learning must never stop a video
        print(f"[learning] could not record what '{stage}' applied ({type(e).__name__})")


def strategy_text(knobs: dict, stage: str) -> str:
    """The part of the strategy that the AI of a stage must hear, as plain instructions (never example texts to copy)."""
    t = []
    if stage == "hook" and knobs.get("hook_max_words", 12) < 12:
        t.append(f"Line 0 (the hook) must have at most {int(knobs['hook_max_words'])} words.")
    if stage == "storyboard":
        if knobs.get("intro_lines_max", 3) < 3:
            t.append(f"PACING: set `intro_lines` to {int(knobs['intro_lines_max'])} at most: the host speaks only that many lines on camera and the story pictures start right after.")
        if knobs.get("target_shot_s"):
            t.append(f"PACING: aim for shots of about {knobs['target_shot_s']:g} seconds; start a new shot at least every {knobs['max_shot_s']:g} seconds.")
        if knobs.get("closeup_min_share"):
            t.append(f"Use close-ups (faces) in at least {round(knobs['closeup_min_share'] * 100)}% of the story shots.")
        if knobs.get("min_moving"):
            t.append(f"Give at least {int(knobs['min_moving'])} objects a motion.")
    return "\n".join(t)


# ───────────── the loop ─────────────
def update(rows: list[dict], dims: list[tuple], retention_inputs: list[dict] | None = None, retention_rows: list[dict] | None = None) -> dict:
    """Called after every YouTube refresh: scores are already on the rows. Re-tests every insight with the new data, keeps their history, attributes
    retention drops to shots, saves the drops, and evaluates the running experiments."""
    out = {"insights": 0}
    cands = analyze(rows, dims)
    out["insights"] = len(cands)
    out["changes"] = save_insights(cands)
    if retention_inputs:
        sf = shot_findings(retention_inputs)
        save_shot_findings(sf)
        out["shot_findings"] = len(sf)
    if retention_rows:
        out["drops"] = save_drops(retention_rows)
    out["experiments"] = evaluate_experiments(rows)
    return out


def report(rows: list[dict], retention_rows: list[dict] | None = None) -> dict:
    """Everything the dashboard shows: what was learned, which videos support it, how confident, what changed, what was applied, how the videos made with it did."""
    ins = items("insight")
    by_id = {r["id"]: r for r in rows}
    strat = strategies()
    med = S.median([r["perf"] for r in mature_scored(rows)]) if mature_scored(rows) else None
    outcomes = []
    for s in strat[:40]:
        r = by_id.get(s["job_id"])
        outcomes.append({"job_id": s["job_id"], "topic": (r or {}).get("topic"), "experiment": s.get("experiment"), "changed": [d for d in s["decisions"] if d["source"] != "default"],
                         "applied": s.get("applied"), "perf": (r or {}).get("perf"), "mature": bool((r or {}).get("mature")), "vs_channel_median": (round(r["perf"] - med, 3) if r and r.get("perf") is not None and med is not None and r.get("mature") else None)})
    con = _con()
    hist = [{**dict(h), "json": json.loads(h["json"])} for h in con.execute("SELECT * FROM learn_history ORDER BY id DESC LIMIT 40")]
    return {"scored": len(mature_scored(rows)), "provisional": sum(1 for r in rows if r.get("provisional")), "median_perf": med,
            "insights": {"supported": [i for i in ins if i["status"] in ("supported", "established")], "testing": [i for i in ins if i["status"] == "testing"],
                         "rejected": [i for i in ins if i["status"] in ("rejected", "invalidated")]},
            "shot_findings": items("shot"), "drop_pattern": drop_pattern(retention_rows or []), "experiments": experiments(), "adopted": adopted(),
            "strategies": outcomes, "history": hist, "videos": {i["key"]: [{"id": v, "topic": by_id[v].get("topic"), "perf": by_id[v].get("perf")} for v in i.get("group_evidence", []) if v in by_id] for i in ins[:60]}}


# ───────────── offline: python -m shorts_agent.learning channel_analytics.json ─────────────
def offline_report(path: str) -> str:
    """Re-scores an exported channel_analytics.json with this module and prints what can and cannot be said. Uses no database (an in-memory one)."""
    import sqlite3
    d = json.load(open(path, encoding="utf-8"))
    rows = d["videos"]
    now = _parse(d.get("exported")) or dt.datetime.now(dt.timezone.utc)
    score_rows(rows, now)
    sc = mature_scored(rows)
    lines = [f"{len(rows)} videos; {len(sc)} mature scored (>= {MATURE_DAYS():g} days old, public), {sum(1 for r in rows if r.get('provisional'))} provisional, "
             f"{sum(1 for r in rows if r.get('perf') is None)} without a score",
             f"views: median {S.median([_views(r) for r in sc]):g}, {sum(1 for r in sc if _views(r) == 0)} mature videos got 0 views"]
    from . import analytics_dims
    cands = analyze(rows, analytics_dims.DIMS)
    lines.append(f"\ninsights tested: {len(cands)}; by confidence: " + ", ".join(f"{l} {sum(1 for c in cands if c['confidence'] == l)}" for l in S.LEVELS))
    for c in cands[:14]:
        lines.append(f"  [{c['confidence']:6}] {c['label']}: '{c['value']}' {c['direction']} ({c['effect']:+.2f} perf; {c['group_n']} vs {c['rest_n']} videos; p={c['p']}, q={c['q']}; "
                     f"80% CI {c['ci80']})" + (f"  confounded: {'; '.join(c['confounds'])}" if c["confounds"] else ""))
    rr = [{"id": v["id"], "drops": _drops(v)} for v in rows if v.get("curve") and v.get("duration")]
    dp = drop_pattern([r for r in rr if r["drops"]])
    if dp:
        lines.append(f"\nretention: biggest drop of {dp['videos_in_window']} of {dp['videos']} videos falls in {dp['window_s'][0]}-{dp['window_s'][1]} s "
                     f"({round(dp['share'] * 100)}% of the videos) -> {dp['confidence']}")
    return "\n".join(lines)


def _drops(v: dict, top: int = 1) -> list[dict]:
    c, dur = v["curve"], v["duration"]
    n = len(c)
    dr = [((c[k - 1] if k else 1.0) - c[k], k) for k in range(n)]
    out = []
    for loss, k in sorted(dr, reverse=True)[:top]:
        if loss > 0.01:
            out.append({"t": round((k + 1) / n * dur, 1), "loss": round(loss, 3)})
    return out


if __name__ == "__main__":
    print(offline_report(sys.argv[1]) if len(sys.argv) > 1 else __doc__)
