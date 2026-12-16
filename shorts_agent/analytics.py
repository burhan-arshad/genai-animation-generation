
"""Channel stats from YouTube (Data API + Analytics API) kept in jobs.db, and what the channel learns from them.
Every uploaded video gets its stats (views, retention, likes, shares, subscribers; the first 7 days separately so that videos of different
age compare fairly) and its features (kind of mystery, hook, shot length, moving objects, night scenes, music, voice...).
A performance score (retention 50%, views 30%, engagement 20%, each as a rank among your own videos) shows what works.
The assistant uses it gently: hints in the prompts of the topic, hook and film steps, a lean towards the better hook formula and kind of mystery,
and a share of the choices (LEARN_EXPLORE) always stays random so that the channel does not get stuck."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import random
import re
import sys
import time

from . import hooks, store, uploader
from .config import PROJECTS_ROOT, REPO

STAT_COLS = {"shares": "INTEGER", "subs": "INTEGER", "minutes": "REAL", "views7": "INTEGER", "pct7": "REAL",
             "shares7": "INTEGER", "subs7": "INTEGER", "published": "TEXT", "privacy": "TEXT", "curve": "TEXT"}
METRICS = ["views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained",
           "views,averageViewDuration,averageViewPercentage"]


def _con():
    con = store.db()
    con.execute("CREATE TABLE IF NOT EXISTS stats(job_id INTEGER PRIMARY KEY, views INTEGER, likes INTEGER, comments INTEGER, "
                "avg_pct REAL, avg_sec REAL, fetched REAL)")
    have = {r[1] for r in con.execute("PRAGMA table_info(stats)")}
    for c, t in STAT_COLS.items():
        if c not in have:
            con.execute(f"ALTER TABLE stats ADD COLUMN {c} {t}")
    con.commit()
    return con


def _num(x, cast=float):
    try:
        return cast(x)
    except (TypeError, ValueError):
        return None


def _parse(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _query(an, start: str, end: str, filters: str, dimensions: str | None = None):
    last: Exception | None = None
    for m in METRICS:                                       # the richer set first; the older permission set may only allow the short one
        try:
            kw = dict(ids="channel==MINE", startDate=start, endDate=end, metrics=m, filters=filters)
            if dimensions:
                kw.update(dimensions=dimensions, maxResults=50, sort="-views")
            r = an.reports().query(**kw).execute()
            return [h["name"] for h in r.get("columnHeaders", [])], r.get("rows", [])
        except Exception as e:
            last = e
    raise last


def refresh() -> dict:
    from googleapiclient.discovery import build
    try:
        snapshot_missing()
    except Exception as e:
        print(f"[analytics] features snapshot skipped ({type(e).__name__})")
    con = _con()
    by_vid = {r["youtube_id"]: r["id"] for r in con.execute("SELECT id, youtube_id FROM jobs WHERE status='uploaded' AND youtube_id IS NOT NULL")}
    if not by_vid:
        return {"updated": 0, "analytics": False}
    creds = uploader.get_creds()
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ids, got = list(by_vid), {}
    for k in range(0, len(ids), 50):
        for it in yt.videos().list(part="statistics,snippet,status", id=",".join(ids[k:k + 50])).execute().get("items", []):
            s, sn, st = it.get("statistics", {}), it.get("snippet", {}), it.get("status", {})
            got[it["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)), "comments": int(s.get("commentCount", 0)),
                             "published": sn.get("publishedAt") or "", "privacy": st.get("privacyStatus") or ""}
    ok = False
    curves, curve_error = 0, ""
    try:
        an = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        today = dt.date.today()
        for k in range(0, len(ids), 50):
            head, rows = _query(an, (today - dt.timedelta(days=700)).isoformat(), today.isoformat(), "video==" + ",".join(ids[k:k + 50]), "video")
            for row in rows:
                d = dict(zip(head, row))
                g = got.get(d.get("video"))
                if g is not None:
                    g.update(avg_sec=_num(d.get("averageViewDuration")), avg_pct=_num(d.get("averageViewPercentage")), shares=_num(d.get("shares"), int),
                             subs=_num(d.get("subscribersGained"), int), minutes=_num(d.get("estimatedMinutesWatched")))
        now = dt.datetime.now(dt.timezone.utc)
        for vid, g in got.items():                         # the first 7 days: videos of different age can be compared
            pub = _parse(g.get("published"))
            if g.get("privacy") != "public" or not pub or (now - pub).days < 2:
                continue
            try:
                head, rows = _query(an, pub.date().isoformat(), min(today, pub.date() + dt.timedelta(days=6)).isoformat(), f"video=={vid}")
            except Exception:
                continue
            if rows:
                d = dict(zip(head, rows[0]))
                g.update(views7=_num(d.get("views"), int), pct7=_num(d.get("averageViewPercentage")), shares7=_num(d.get("shares"), int),
                         subs7=_num(d.get("subscribersGained"), int))
        tried, curves, errs = fetch_curves(an, got, now, today)           # where do the viewers leave
        curve_error = errs[0] if errs else ""
        set_curve_status(tried, curves, curve_error)
        ok = True
    except Exception as e:                                 # views and likes still work without the Analytics API
        print(f"[analytics] retention not available ({type(e).__name__}): {str(e)[:150]}")
        curve_error = f"the Analytics API could not be used ({type(e).__name__}: {str(e)[:120]})"
        set_curve_status(0, 0, curve_error)
    for vid, g in got.items():
        jid = by_vid[vid]
        con.execute("INSERT OR IGNORE INTO stats(job_id) VALUES(?)", (jid,))
        sets = ", ".join(f"{c}=COALESCE(?, {c})" for c in g) + ", fetched=?"
        con.execute(f"UPDATE stats SET {sets} WHERE job_id=?", (*g.values(), time.time(), jid))
    con.commit()
    learned = {}
    try:
        learned = learn()
    except Exception as e:                                 # learning must never turn a successful refresh into an error
        print(f"[analytics] learning step skipped ({type(e).__name__}: {e})")
    return {"updated": len(got), "analytics": ok, "curves": curves, "curve_error": curve_error, "learned": learned}


def fetch_curves(an, got: dict, now, today) -> tuple[int, int, list[str]]:
    """The retention curve of every public video that is 2 days old and has 20 views. Returns (tried, saved, errors); a curve is stored in got[vid]['curve']."""
    tried, saved, errs = 0, 0, []
    for vid, g in got.items():
        pub = _parse(g.get("published"))
        if g.get("privacy") != "public" or not pub or (now - pub).days < 2 or (g.get("views") or 0) < 20:
            continue
        tried += 1
        try:
            c = fetch_curve(an, vid, pub.date().isoformat(), today.isoformat())
        except Exception as e:
            errs.append(f"{type(e).__name__}: {str(e)[:160]}")
            print(f"[analytics] retention curve of {vid} skipped ({errs[-1]})")
            continue
        if c:
            g["curve"] = json.dumps(c)
            saved += 1
    return tried, saved, errs


STATUS_FILE = REPO / "analytics_status.json"


def set_curve_status(tried: int, saved: int, error: str = "") -> None:
    """What the last refresh did about the retention curves (shown in the Analytics tab, so a failure is not silent)."""
    try:
        STATUS_FILE.write_text(json.dumps({"time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "tried": tried, "saved": saved, "error": error}), encoding="utf-8")
    except OSError:
        pass


def curve_status() -> dict:
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def fetch_curve(an, vid: str, start: str, end: str) -> list[float] | None:
    """The retention curve of one video: audienceWatchRatio at 1%, 2% ... 100% of its length (more than 1.0 = parts that were watched twice)."""
    r = an.reports().query(ids="channel==MINE", startDate=start, endDate=end, metrics="audienceWatchRatio",
                           dimensions="elapsedVideoTimeRatio", filters=f"video=={vid}").execute()
    vals = [float(x[1]) for x in sorted(r.get("rows", []), key=lambda x: x[0])]
    return vals if len(vals) >= 20 else None


def stale(hours: float = 12) -> bool:
    r = _con().execute("SELECT MAX(fetched) FROM stats").fetchone()[0]
    return not r or time.time() - r > hours * 3600


# ───────────── what each video looked like ─────────────
def _read(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def kind_of(text: str) -> str:
    """A rough kind of mystery from the title (also used on the niche's 'formats' to find the matching format)."""
    t = text.lower()
    if re.search(r"unsolved|open case|never solved", t):
        return "unsolved"
    if re.search(r"hoax|forger|fake|fraud|fabricat", t):
        return "hoax"
    if re.search(r"theft|stolen|heist|robbery|stole", t):
        return "theft"
    if re.search(r"\bcode\b|cipher|\bscript\b|manuscript|inscription|symbol|runestone|\bdisc\b", t):
        return "code"
    if re.search(r"vanish|disappear|abandon|missing|lost|never found", t):
        return "vanished"
    if re.search(r"(?<!un)solved|cracked|deciphered", t):
        return "solved"
    return "unsolved"


def features(job: dict) -> dict:
    """How the video looked. From its project folder; when that was cleaned away, from the snapshot saved at upload (jobs.feat)."""
    live = _live_features(job)
    if not live["words"] and job.get("feat"):
        try:
            snap = json.loads(job["feat"])
            snap.pop("timeline", None)
            snap.update({k: live[k] for k in ("kind", "hook_type", "end_type", "quality_score", "tokens")})
            snap["has_features"] = int(bool(snap.get("words")))
            return snap
        except ValueError:
            pass
    live["has_features"] = int(bool(live["words"]))
    return live


def snapshot(job: dict) -> bool:
    """Save the features of a finished video in the job row, while its project folder is still there. False = nothing to save."""
    live = _live_features(job)
    if not live["words"]:
        return False
    for k in ("quality_score", "tokens"):
        live.pop(k, None)
    live["timeline"] = _timeline(PROJECTS_ROOT / job["slug"])
    store.set_job(job["id"], feat=json.dumps(live))
    return True


def snapshot_missing() -> int:
    """Snapshot every uploaded video that has none yet (called after each stats refresh and before a cleanup)."""
    n = 0
    for r in store.db().execute("SELECT * FROM jobs WHERE status='uploaded' AND (feat IS NULL OR feat='')").fetchall():
        n += snapshot(dict(r))
    return n


def _timeline(p) -> dict:
    """What happens when: the spoken lines and the shots with their times (kept in the snapshot, so a cleanup does not lose it).
    A shot = [start, framing, set, camera, end, people, objects, moving objects, callouts, time of day, effect]; older snapshots only have the first four."""
    ln = (_read(p / "data" / "lines.json") or {}).get("lines", [])
    story = _read(p / "story.json") or {}
    shots, sets = story.get("shots", []), story.get("sets") or {}
    return {"lines": [[round(float(l.get("start", 0)), 2), round(float(l.get("end", 0)), 2), str(l.get("text", ""))[:70]] for l in ln],
            "shots": [[round(float(s.get("at", 0)), 2), s.get("framing", ""), s.get("set", ""), s.get("camera", ""), round(float(s.get("end", 0)), 2),
                       len(s.get("actors", [])), len(s.get("props", [])), sum(1 for x in s.get("props", []) if x.get("move") not in (None, "", "pop", "none")),
                       len(s.get("callouts", [])), (sets.get(s.get("set")) or {}).get("time", ""), s.get("effect") or ""] for s in shots]}


def timeline_of(job: dict) -> dict:
    t = _timeline(PROJECTS_ROOT / job["slug"])
    if t["lines"]:
        return t
    try:
        return json.loads(job.get("feat") or "{}").get("timeline") or t
    except ValueError:
        return t


def _live_features(job: dict) -> dict:
    p = PROJECTS_ROOT / job["slug"]
    sc, story, qa, vp = (_read(p / "script.json") or {}), (_read(p / "story.json") or {}), (_read(p / "qa.json") or {}), (_read(p / "data" / "voice_plan.json") or {})
    lines = [l.get("text", "") for l in sc.get("lines", [])]
    l0, l1 = (lines + ["", ""])[:2]
    allshots = story.get("shots", [])
    shots = [s for s in allshots if s.get("set") != "study"]
    dur = float(((qa.get("meta") or {}).get("duration")) or story.get("duration") or 0)
    props = [x for s in shots for x in s.get("props", [])]
    times = [((story.get("sets") or {}).get(s.get("set")) or {}).get("time", "day") for s in shots]
    pct = lambda a, b: round(100 * a / b) if b else 0
    return {
        "kind": kind_of(job["topic"]), "hook_line": l0, "hook_words": len(l0.split()),
        "hook_number": int(bool(re.search(r"\d", l0) or any(w.lower().strip(".,!?") in hooks.NUMBER_WORDS for w in l0.split()))),
        "hook_contrast": int(bool(hooks.CONTRAST.search(l0))), "hook_question": int(l0.strip().endswith("?")),
        "hook_year_first": int(bool(hooks.YEAR_FIRST.search(l0))), "hook_score": hooks.score_hook(l0, l1),
        "hook_type": job.get("hook_type") or "", "end_type": job.get("end_type") or "",
        "end_question": int(bool(lines) and lines[-1].strip().endswith("?")),
        "words": sum(len(t.split()) for t in lines), "lines": len(lines), "duration": round(dur, 1),
        "shots": len(allshots), "avg_shot_s": round(dur / len(allshots), 2) if allshots and dur else 0,
        "moving_props": sum(1 for x in props if x.get("move") not in (None, "", "pop", "none")),
        "props_per_shot": round(len(props) / len(shots), 2) if shots else 0,
        "callouts": sum(len(s.get("callouts", [])) for s in allshots), "cameras": len({s.get("camera") for s in shots}),
        "closeup_pct": pct(sum(1 for s in shots if s.get("framing") in ("close", "extreme_close")), len(shots)),
        "night_pct": pct(sum(1 for t in times if t in ("night", "dusk", "storm", "dawn", "sepia")), len(shots)),
        "effects": sum(1 for s in shots if s.get("effect")), "music": sc.get("music") or "", "voice": vp.get("actor") or sc.get("voice") or "",
        "emotions": len({d.get("emotion") for d in (vp.get("lines") or [])}), "quality_score": job.get("score"), "tokens": job.get("tokens"),
    }


# ───────────── the score ─────────────
def _pct_rank(vals: list) -> list:
    xs = sorted(v for v in vals if v is not None)
    if len(xs) < 2:
        return [0.5 if v is not None else None for v in vals]
    return [None if v is None else (sum(1 for x in xs if x < v) + 0.5 * sum(1 for x in xs if x == v)) / len(xs) for v in vals]


def _age_days(r: dict) -> float:
    pub = _parse(r.get("published") or "")
    return (dt.datetime.now(dt.timezone.utc) - pub).total_seconds() / 86400 if pub else 0.0


def _ret(r: dict):
    return r.get("pct7") if r.get("pct7") is not None else r.get("avg_pct")


def with_perf(rows: list[dict]) -> list[dict]:
    """perf for every video: see learning.score_rows (shrunk retention, first-7-days views, engagement; missing data is not zero; young videos are provisional)."""
    from . import learning
    return learning.score_rows(rows)


def dataset() -> list[dict]:
    out = []
    for r in _con().execute("SELECT j.*, s.views, s.likes, s.comments, s.avg_pct, s.avg_sec, s.shares, s.subs, s.minutes, s.views7, s.pct7, s.shares7, s.subs7, "
                            "s.published, s.privacy, s.curve FROM jobs j JOIN stats s ON s.job_id = j.id WHERE j.status='uploaded' ORDER BY j.id"):
        j = dict(r)
        row = {k: j.get(k) for k in ("id", "topic", "youtube_id", "views", "views7", "avg_pct", "pct7", "avg_sec", "likes", "comments", "shares", "subs",
                                     "minutes", "published", "privacy")}
        row.update(features(j))
        try:
            row["curve"] = json.loads(j["curve"]) if j.get("curve") else None
        except ValueError:
            row["curve"] = None
        v = row["views"] or 0
        row["like_rate"] = round(100 * (row["likes"] or 0) / v, 2) if v else 0
        pub = _parse(row["published"] or "")
        row["published_hour"] = pub.hour if pub else None
        row["published_day"] = pub.strftime("%a") if pub else ""
        out.append(row)
    return with_perf(out)


# ───────────── comparisons ─────────────
from .analytics_dims import DIMS, YN, _b, _hour_bucket  # noqa: E402,F401  (moved to a light module: learning.py and its tests use it without YouTube)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    return xs[len(xs) // 2] if xs else None


def _scored(rows: list[dict]) -> list[dict]:
    """the videos that count for learning: public, old enough to compare (LEARN_MATURE_DAYS) and with a score"""
    return [r for r in rows if r.get("perf") is not None and r.get("mature")]


def _groups(rows: list[dict], fn) -> list[dict]:
    g: dict = {}
    for r in rows:
        k = fn(r)
        if k is not None:
            g.setdefault(k, []).append(r)
    out = [{"value": k, "n": len(rs), "perf": round(sum(r["perf"] for r in rs) / len(rs), 2), "retention": _mean([_ret(r) for r in rs]),
            "views": _median([r.get("views7") or r.get("views") for r in rs]),
            "comments_per_100": round(100 * sum(r.get("comments") or 0 for r in rs) / max(1, sum(r.get("views") or 0 for r in rs)), 2)} for k, rs in g.items()]
    return sorted(out, key=lambda x: -x["perf"])


# ───────────── where viewers leave ─────────────
def retention_report(curve: list[float], duration: float, timeline: dict | None = None, top: int = 3) -> dict:
    """The retention curve of one video (watch ratio at 1%, 2% ... 100%) -> how many stayed and the biggest losses, each with the line and the shot that was on screen."""
    n = len(curve or [])
    if n < 10 or not duration or duration <= 0:
        return {}
    tl = timeline or {"lines": [], "shots": []}
    at = lambda sec: curve[min(n - 1, max(0, round(sec / duration * n) - 1))]
    drops = [(curve[k - 1] if k else 1.0) - curve[k] for k in range(n)]
    picked: list[int] = []
    for k in sorted(range(n), key=lambda k: -drops[k]):
        if drops[k] <= 0.01:
            break
        if all(abs(k - j) >= 3 for j in picked):
            picked.append(k)
        if len(picked) == top:
            break

    def where(sec: float) -> tuple[str, str]:
        line = ""
        for l in tl["lines"]:                                              # the line that had started (a viewer leaves when something begins)
            if l[0] <= sec + 0.05:
                line = l[2]
        shot = ""
        for s in tl["shots"]:
            if s[0] <= sec:
                shot = f"{s[1]}/{s[2]}"
        return line, shot

    out = []
    for k in sorted(picked):
        t = (k + 1) / n * duration
        line, shot = where(t)
        out.append({"t": round(t, 1), "loss": round(drops[k], 3), "line": line, "shot": shot})
    return {"stay_3s": round(at(3.0), 3), "stay_10s": round(at(10.0), 3), "stay_half": round(curve[n // 2 - 1], 3), "end": round(curve[-1], 3), "drops": out}


def retention_rows(rows: list[dict] | None = None) -> list[dict]:
    out = []
    for r in (dataset() if rows is None else rows):
        c, dur = r.get("curve"), r.get("duration") or 0
        if not c or not dur:
            continue
        job = store.get_job(r["id"])
        rep = retention_report(c, dur, timeline_of(job) if job else None)
        if rep:
            out.append({"id": r["id"], "topic": r["topic"], "views": r.get("views"), "duration": dur, **rep})
    return out


def retention_summary(rr: list[dict]) -> dict | None:
    if not rr:
        return None
    mean = lambda k: round(sum(r[k] for r in rr) / len(rr), 3)
    worst = sorted(max(r["drops"], key=lambda d: d["loss"])["t"] for r in rr if r["drops"])
    return {"videos": len(rr), "stay_3s": mean("stay_3s"), "stay_10s": mean("stay_10s"), "stay_half": mean("stay_half"), "end": mean("end"),
            "typical_biggest_drop_s": worst[len(worst) // 2] if worst else None}


def retention_inputs(rows: list[dict] | None = None) -> list[dict]:
    """The curves with the timeline of their video, for learning.shot_findings (which kinds of shot viewers leave in)."""
    out = []
    for r in (dataset() if rows is None else rows):
        c, dur = r.get("curve"), r.get("duration") or 0
        if c and dur:
            job = store.get_job(r["id"])
            out.append({"id": r["id"], "duration": dur, "curve": c, "timeline": timeline_of(job) if job else {}})
    return out


def learn(rows: list[dict] | None = None) -> dict:
    """The learning step after a stats refresh: re-test the insights, attribute drops to shots, save the retention events, evaluate the experiments."""
    from . import learning
    rows = dataset() if rows is None else rows
    rr = retention_rows(rows)
    return learning.update(rows, DIMS, retention_inputs(rows), rr)


def _slim(r: dict) -> dict:
    return {k: r.get(k) for k in ("id", "topic", "hook_line", "avg_pct", "pct7", "views", "perf")}


def insights(rows: list[dict] | None = None) -> dict:
    """What the data says, with its limits: descriptive groups (as before) and `findings` = the insights of learning.py (effect, sample sizes, p, q, confidence).
    Only MATURE videos are compared; a LOW finding is a thing to keep testing, never a rule."""
    from . import learning
    rows = dataset() if rows is None else rows
    sc, need = _scored(rows), int(os.getenv("LEARN_MIN_VIDEOS", "8") or 8)
    groups = []
    featured = [r for r in sc if r.get("has_features", 1)]
    for key, label, grp, fn in DIMS:
        gs = _groups(featured if grp in ("hook", "animation") else sc, fn)             # a video without saved features is not a "0 moving objects" video
        if gs:
            groups.append({"key": key, "label": label, "group": grp, "values": gs})
    order = sorted(sc, key=lambda r: -r["perf"])
    on = os.getenv("LEARN", "1") != "0"
    try:
        found = learning.analyze(rows, DIMS)
    except Exception as e:                                  # the numbers must never break the dashboard
        print(f"[analytics] insights failed ({type(e).__name__}: {e})")
        found = []
    return {"videos": len(rows), "scored": len(sc), "provisional": sum(1 for r in rows if r.get("provisional")), "needed": need, "learning": on, "ready": on and len(sc) >= need,
            "groups": groups, "unfeatured": len(sc) - len(featured), "retention": retention_summary(retention_rows(rows)), "retention_status": curve_status(),
            "findings": found, "top": [_slim(r) for r in order[:3]], "bottom": [_slim(r) for r in order[-3:][::-1]] if len(order) >= 6 else []}


# ───────────── what the assistant takes from it ─────────────
def _ready(rows: list[dict] | None = None) -> bool:
    if os.getenv("LEARN", "1") == "0":
        return False
    rows = dataset() if rows is None else rows
    return len(_scored(rows)) >= int(os.getenv("LEARN_MIN_VIDEOS", "8") or 8)


def _explore() -> float:
    return float(os.getenv("LEARN_EXPLORE", "25") or 25) / 100


def preferred_kind() -> str | None:
    """The kind of mystery the evidence favours, or None: not enough data, learning off, an exploration pick, or only variety (the niche's own rotation then decides).
    Only MEDIUM/HIGH insights about kinds can favour one (learning.choose_kind), and the last two kinds are never repeated."""
    from . import learning
    rows = dataset()
    if not _ready(rows):
        return None
    recent = [kind_of(r[0]) for r in store.db().execute("SELECT topic FROM jobs ORDER BY id DESC LIMIT 10")]
    kinds = ["unsolved", "vanished", "hoax", "code", "theft"]
    kind, why = learning.choose_kind(rows, recent, kinds, seed=len(rows) + int(time.time() // 3600))
    print(f"[learning] topic kind: {kind} ({why})")
    return kind if why.startswith("weighted by evidence: ") else None


def weights() -> dict | None:
    """Score per hook formula and ending formula, for hooks.pick (shrunk towards the channel average; rarely tried formulas get an exploration bonus)."""
    from . import learning
    rows = dataset()
    if not _ready(rows):
        return None
    return learning.formula_weights(rows, list(hooks.HOOKS), list(hooks.ENDINGS))


def _name(r: dict) -> str:
    pct, v = _ret(r), r.get("views7") or r.get("views") or 0
    return f"{r['topic']} ({'' if pct is None else format(pct, '.0f') + '% watched, '}{v} views)"


def _traits(rs: list[dict]) -> str:
    n = len(rs)
    pc = lambda k: round(100 * sum(1 for r in rs if r.get(k)) / n)
    return f"{round(sum(r['hook_words'] for r in rs) / n)} words on average, {pc('hook_number')}% with a number, {pc('hook_contrast')}% with a contradiction, {pc('hook_question')}% a question"


def hints(kind: str, rows: list[dict] | None = None) -> str:
    """A few lines for the prompts of the AI steps. They describe CHARACTERISTICS and tendencies with their sample size, never texts to copy, and
    only MEDIUM/HIGH insights are worded as something to follow; LOW ones are named as 'still being tested'. '' until there is data or when learning is off."""
    if os.getenv("LEARN", "1") == "0":
        return ""
    from . import learning
    rows = dataset() if rows is None else rows
    sc = _scored(rows)
    if len(sc) < int(os.getenv("LEARN_MIN_VIDEOS", "8") or 8):
        return ""
    sure = learning.rules()
    parts: list[str] = []
    if kind == "topic":
        order = sorted(sc, key=lambda r: -r["perf"])
        top, bot = order[:3], (order[-2:][::-1] if len(order) >= 8 else [])
        parts.append("What viewers did on this channel (its own YouTube data, small sample, a tendency not a law). Held viewers best: " + "; ".join(_name(r) for r in top) + "."
                     + ((" Weakest: " + "; ".join(_name(r) for r in bot) + ".") if bot else ""))
        parts += [f"Kind of mystery '{i['value']}' scored higher ({i['confidence']} evidence, {i['group_n']} videos)." for i in sure if i["dim"] == "kind"]
        parts.append("Propose NEW topics that share what the best ones had (a concrete mystery, a strong visual), not the same cases again, and keep variety across kinds.")
    elif kind == "hook":
        n = len(sc)
        third = max(3, n // 3)
        order = sorted((r for r in sc if r.get("hook_line")), key=lambda r: -r["perf"])
        if len(order) >= 2 * third:
            parts.append(f"Hooks of the best-held videos: {_traits(order[:third])}. Hooks of the weakest: {_traits(order[-third:])}. (Small sample: a tendency.)")
        parts += [f"{i['label']}: '{i['value']}' scored higher ({i['confidence']} evidence, {i['group_n']} vs {i['rest_n']} videos)." for i in sure if i["group"] == "hook"]
        if parts:
            parts.append("Use these characteristics, never copy or reword an earlier hook: every hook is new and about THIS story.")
    elif kind == "storyboard":
        parts = [f"{i['label']}: '{i['value']}' went with higher scores ({i['confidence']} evidence, {i['group_n']} vs {i['rest_n']} videos; correlation, other things changed too)."
                 for i in sure if i["group"] == "animation"]
        parts += [f"Viewers left faster than usual during {f['label'].lower()} = '{f['value']}' shots ({f['videos']} videos, {f['confidence']}): make those shots shorter or more eventful."
                  for f in learning.items("shot") if f["confidence"] in ("MEDIUM", "HIGH") and f["direction"] == "leave faster"]
        if parts:
            parts.insert(0, "What your viewers' retention says about the film style (tendencies; follow them when they do not conflict with the story):")
    return "\n".join(parts)


def lessons(n: int = 3) -> str:
    """Used by the topic agent."""
    return hints("topic")


# ───────────── export ─────────────
PREFERRED = ["id", "topic", "youtube_id", "published", "privacy", "views", "views7", "avg_pct", "pct7", "avg_sec", "likes", "comments", "shares", "subs",
             "perf", "kind", "hook_line"]


def export_csv() -> str:
    rows = dataset()
    cols = PREFERRED + sorted({k for r in rows for k in r} - set(PREFERRED) - {"curve"})
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return "\ufeff" + buf.getvalue()


def export_json() -> str:
    rows = dataset()
    return json.dumps({"exported": dt.datetime.now(dt.timezone.utc).isoformat(), "videos": rows, "insights": insights(rows)}, indent=2, ensure_ascii=False, default=str)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="YouTube stats of your videos")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("refresh")
    r = sub.add_parser("retention", help="where the viewers of each video leave (the line and the shot on screen)")
    r.add_argument("--job", type=int, default=None)
    a = ap.parse_args(argv)
    if a.cmd == "refresh":
        print(refresh())
        return 0
    rr = [x for x in retention_rows() if a.job in (None, x["id"])]
    if not rr:
        print("No retention curves yet: refresh the stats (videos need 2 days and 20 views, and the Analytics permission).")
        return 0
    for x in rr:
        print(f"\n#{x['id']} {x['topic']}  ({x['views']} views, {x['duration']} s): {round(100 * x['stay_3s'])}% still watching at 3 s, {round(100 * x['stay_half'])}% at half, {round(100 * x['end'])}% at the end")
        for d in x["drops"]:
            print(f"   -{round(100 * d['loss'])}% at {d['t']} s  [{d['shot']}]  {d['line']}")
    s = retention_summary(rr)
    print(f"\nAll {s['videos']} videos: {round(100 * s['stay_3s'])}% at 3 s, {round(100 * s['stay_half'])}% at half; the biggest drop is typically at {s['typical_biggest_drop_s']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

