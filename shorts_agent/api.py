
"""FastAPI dashboard + control API. Settings, niches, brand, YouTube and the daily automation are managed from the web UI.
Local by default (127.0.0.1). To expose it online set HOST=0.0.0.0 AND DASHBOARD_PASSWORD in .env (and put HTTPS in front)."""
from __future__ import annotations

import base64
import json
import os
import re
import secrets as pysecrets
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel

from . import analytics,autopilot, automation, brand, cleanup, launch, niche, settings, store, styles, series
from .config import HOME, REPO, _path
from .pipeline import FLOW, STAGE_NAME
from .uploader import CLIENT, TOKEN

WEB = Path(__file__).resolve().parent / "web"
LOG = REPO / "logs" / "worker.log"
app = FastAPI(title="shorts-agent")
WORKER: dict = {"proc": None, "cmd": None, "started": None, "stopped": False}
COMMANDS = {
    "run": ["-m", "shorts_agent.pipeline", "run", "--limit", "1"],
    "upload": ["-m", "shorts_agent.uploader", "run"],
    "login": ["-m", "shorts_agent.uploader", "login"],
    "preview": ["-m", "shorts_agent.preview"],
    "assistant": ["-m", "shorts_agent.autopilot", "--once", "--force"],
    "series": ["-m", "shorts_agent.series", "plan"],
}
VOICES = ["am_adam", "am_michael", "bf_emma", "bm_daniel", "bm_fable", "bm_george", "bm_lewis"]
PROTECTED = {"history"}


@app.middleware("http")
async def gate(request: Request, call_next):
    pw = os.getenv("DASHBOARD_PASSWORD")
    if pw:
        ok = False
        h = request.headers.get("authorization", "")
        if h.lower().startswith("basic "):
            try:
                given = base64.b64decode(h[6:]).decode("utf-8").partition(":")[2]
                ok = pysecrets.compare_digest(given.encode(), pw.encode())
            except Exception:
                ok = False
        if not ok:
            return Response("Password required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="shorts-agent"'})
    return await call_next(request)


def _root() -> Path:
    return _path("PROJECTS_ROOT", HOME / "faceless-shorts")


def _project(job: dict) -> Path:
    return _root() / job["slug"]


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _running() -> bool:
    p = WORKER["proc"]
    return p is not None and p.poll() is None


def _kill_tree(proc) -> None:
    """Stop the worker and everything it started (ffmpeg, node...)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def _rm_files(job: dict) -> None:
    slug = job.get("slug")
    if not slug:
        return
    root = _root().resolve()
    p = (root / slug).resolve()
    if p.parent == root and p.exists():          # never delete anything outside the projects folder
        shutil.rmtree(p, ignore_errors=True)


@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB / "index.html").read_text(encoding="utf-8")


# ───────────── settings ─────────────
class Values(BaseModel):
    values: dict[str, str]


@app.get("/api/settings")
def get_settings():
    return settings.read()


@app.put("/api/settings")
def put_settings(b: Values):
    errs = settings.update(b.values)
    if errs:
        raise HTTPException(400, "; ".join(errs))
    return {"saved": True}


class KeyTest(BaseModel):
    provider: str = ""


@app.post("/api/settings/test")
def test_ai(b: KeyTest | None = None):
    if b and b.provider.strip():                      # the Test button next to one key
        from . import settings as S
        ok, msg = S.test_key(b.provider)
        return {"ok": ok, "msg": msg}
    from . import llm
    llm._client = None
    try:
        spec = llm._models_for("script")[0]
    except Exception as e:
        return {"ok": False, "msg": str(e)}
    ok, msg = llm.ping(spec)
    return {"ok": ok, "msg": f"{spec}: {msg}"}


@app.get("/api/health")
def health():
    """Runs the doctor in a fresh process, so it sees the newest .env."""
    p = subprocess.run([sys.executable, "-m", "shorts_agent.doctor"], cwd=REPO, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=90, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    out = []
    for line in p.stdout.splitlines():
        m = re.match(r"\[( OK |WARN|FAIL)\] (.*)", line)
        if m:
            label, _, detail = m.group(2).partition(": ")
            out.append({"level": m.group(1).strip().lower(), "label": label, "detail": detail})
    return out


# ───────────── niches ─────────────
@app.get("/api/niches")
def niches():
    out = []
    for n in niche.available():
        d = _read_json(niche.DIR / f"{n}.json") or {}
        out.append({"name": n, "label": d.get("label", ""), "mode": (d.get("props") or {}).get("mode", "library"),
                    "protected": n in PROTECTED})
    return out


@app.get("/api/niches/{name}")
def niche_text(name: str):
    p = niche.DIR / f"{name}.json"
    if name not in niche.available():
        raise HTTPException(404, "no such niche")
    return {"text": p.read_text(encoding="utf-8")}


class Text(BaseModel):
    text: str


@app.put("/api/niches/{name}")
def niche_save(name: str, b: Text):
    if name not in niche.available():
        raise HTTPException(404, "no such niche")
    try:
        data = json.loads(b.text)
    except ValueError as e:
        raise HTTPException(400, f"Not valid JSON: {e}")
    errs = settings.save_niche(name, data)
    if errs:
        raise HTTPException(400, "; ".join(errs))
    return {"saved": True}


class NewNiche(BaseModel):
    name: str
    label: str
    theme: str
    topics: str
    objects: str = ""
    avoid: str = ""


@app.post("/api/niches")
def niche_create(b: NewNiche):
    name = b.name.strip().lower()
    if name in niche.available():
        raise HTTPException(400, "a niche with this name already exists")
    if not (b.label.strip() and b.theme.strip() and b.topics.strip()):
        raise HTTPException(400, "fill in the description, what to draw and the topics")
    errs = settings.save_niche(name, settings.build_niche(name, b.label.strip(), b.theme.strip(), b.topics.strip(), b.objects, b.avoid))
    if errs:
        raise HTTPException(400, "; ".join(errs))
    return {"created": name}


@app.delete("/api/niches/{name}")
def niche_delete(name: str):
    if name in PROTECTED:
        raise HTTPException(400, "built-in niches cannot be deleted")
    if name == (os.getenv("NICHE") or "history"):
        raise HTTPException(400, "this niche is active: switch to another one first")
    if name not in niche.available():
        raise HTTPException(404, "no such niche")
    (niche.DIR / f"{name}.json").unlink()
    niche.load.cache_clear()
    return {"deleted": name}


# ───────────── jobs ─────────────
@app.get("/api/jobs")
def jobs():
    out = []
    for r in store.db().execute("SELECT * FROM jobs ORDER BY id DESC"):
        d = dict(r)
        d["has_video"] = (_project(d) / "renders" / "final_norm.mp4").exists()
        out.append(d)
    return out


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: int):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "no such job")
    p = _project(job)
    fc = _read_json(p / "factcheck.json") or {}
    claims = fc["history"][-1]["claims"] if fc.get("history") else []
    events = [dict(e) for e in store.db().execute("SELECT * FROM events WHERE job_id=? ORDER BY id", (job_id,))]
    for e in events:
        e["stage_name"] = STAGE_NAME.get(e["stage"], e["stage"])
    return {"job": job, "script": _read_json(p / "script.json"), "fact_status": fc.get("status"),
            "claims": [{k: v for k, v in c.items() if k != "evidence"} for c in claims],
            "qa": _read_json(p / "qa.json"), "vision": _read_json(p / "vision.json"), "events": events,
            "has_video": (p / "renders" / "final_norm.mp4").exists()}


@app.get("/api/jobs/{job_id}/video")
def video(job_id: int):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "no such job")
    for name in ("final_norm.mp4", "final.mp4"):
        f = _project(job) / "renders" / name
        if f.exists():
            return FileResponse(f, media_type="video/mp4")
    raise HTTPException(404, "no video yet")


class NewJob(BaseModel):
    topic: str
    style: str | None = None      # ignored: new jobs always use the active niche


@app.post("/api/jobs")
def add_job(b: NewJob):
    from . import topicgate
    topic = b.topic.strip()
    if len(topic) < 5:
        raise HTTPException(400, "topic too short")
    why = topicgate.check_topic(topic)
    if why:
        raise HTTPException(400, why)
    return {"id": store.add_job(topic, styles.default_key())}


class Clear(BaseModel):
    scope: str                  # failed | uploaded | waiting | all
    files: bool = True


SCOPES = {"failed": ("dropped", "rejected"), "uploaded": ("uploaded",), "waiting": ("queued", "suggested")}


@app.post("/api/jobs/clear")
def jobs_clear(b: Clear):
    if _running():
        raise HTTPException(409, "Stop the running work first")
    if b.scope != "all" and b.scope not in SCOPES:
        raise HTTPException(400, "unknown scope")
    rows = [dict(r) for r in store.db().execute("SELECT * FROM jobs")]
    if b.scope != "all":
        rows = [r for r in rows if r["status"] in SCOPES[b.scope]]
    if b.files:
        for r in rows:
            _rm_files(r)
    store.delete_jobs([r["id"] for r in rows])
    return {"deleted": len(rows)}


@app.delete("/api/jobs/{job_id}")
def job_delete(job_id: int, files: bool = True):
    if _running():
        raise HTTPException(409, "Stop the running work first")
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "no such job")
    if files:
        _rm_files(job)
    store.delete_jobs([job_id])
    return {"deleted": 1}


class Action(BaseModel):
    action: str
    status: str | None = None


@app.post("/api/jobs/{job_id}/action")
def job_action(job_id: int, b: Action):
    if not store.get_job(job_id):
        raise HTTPException(404, "no such job")
    if b.action == "approve":
        store.set_job(job_id, status="queued", error=None, tries=0)
        return {"ok": True}
    if b.action == "reject":
        store.set_job(job_id, status="rejected")
    elif b.action == "retry":
        store.set_job(job_id, error=None, tries=0)
    elif b.action == "reset":
        if b.status not in FLOW:
            raise HTTPException(400, "bad status")
        store.set_job(job_id, status=b.status, error=None, tries=0)
    else:
        raise HTTPException(400, "unknown action")
    return {"ok": True}


class Suggest(BaseModel):
    n: int = 3
    queue: bool = True


@app.post("/api/topics/suggest")
def suggest(b: Suggest):
    from . import topics
    try:
        ideas = topics.suggest(max(1, min(b.n, 6)))
    except (Exception, SystemExit) as e:
        raise HTTPException(502, str(e)[:300])
    ids = [store.add_job(i.topic, styles.default_key(), "suggested") for i in ideas] if b.queue else []
    return {"ideas": [i.model_dump() for i in ideas], "queued": ids}


# ───────────── worker (long jobs run in a separate process) ─────────────
class Start(BaseModel):
    cmd: str
    job: int | None = None
    mode: str | None = None
    topic: str | None = None
    eps: int | None = None


@app.post("/api/worker/start")
def worker_start(b: Start):
    if b.cmd not in COMMANDS:
        raise HTTPException(400, "unknown command")
    if _running():
        raise HTTPException(409, "a worker is already running")
    if b.job and b.cmd in ("run", "preview"):
        j = store.get_job(b.job)
        if j and j["status"] == "suggested":      # pressing "Make this video" = approve it
            store.set_job(b.job, status="queued", error=None, tries=0)
    args = list(COMMANDS[b.cmd])
    if b.cmd in ("run", "upload", "preview") and b.job:
        args += ["--job", str(b.job)]
    if b.cmd == "upload" and b.mode in ("now", "private", "schedule"):
        args += ["--mode", b.mode]
    if b.cmd == "series":
        if not (b.topic or "").strip():
            raise HTTPException(400, "give a topic")
        args += ["--topic", b.topic.strip()] + (["--eps", str(b.eps)] if b.eps else [])
    LOG.parent.mkdir(exist_ok=True)
    f = open(LOG, "wb")
    f.write(f"$ python {' '.join(args)}\n".encode())
    f.flush()
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", **autopilot.env_overrides()}
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen([sys.executable, *args], cwd=REPO, stdout=f, stderr=subprocess.STDOUT, env=env, **kw)
    f.close()
    WORKER.update(proc=proc, cmd=b.cmd, started=time.time(), stopped=False)
    return {"started": b.cmd}


@app.get("/api/worker")
def worker():
    p = WORKER["proc"]
    done = p is not None and p.poll() is not None
    return {"running": _running(), "cmd": WORKER["cmd"], "started": WORKER["started"],
            "returncode": p.poll() if done else None, "stopped": WORKER["stopped"]}


@app.post("/api/worker/stop")
def worker_stop():
    if not _running():
        raise HTTPException(409, "nothing is running")
    _kill_tree(WORKER["proc"])
    WORKER["stopped"] = True
    (REPO / "daily.lock").unlink(missing_ok=True)
    with open(LOG, "ab") as f:
        f.write(b"\n[stopped by user]\n")
    return {"stopped": True}


@app.get("/api/worker/log")
def worker_log(offset: int = 0):
    if not LOG.exists():
        return {"text": "", "offset": 0}
    if offset > LOG.stat().st_size:
        offset = 0
    with open(LOG, "rb") as f:
        f.seek(offset)
        data = f.read(65536)
    return {"text": data.decode("utf-8", "replace"), "offset": offset + len(data)}


# ───────────── test lab: look at the film before the long render ─────────────
@app.post("/api/lab/preview")
def lab_preview(b: NewJob):
    topic = b.topic.strip()
    if len(topic) < 5:
        raise HTTPException(400, "topic too short")
    if _running():
        raise HTTPException(409, "a worker is already running")
    jid = store.add_job(topic, styles.default_key())
    worker_start(Start(cmd="preview", job=jid))
    return {"id": jid}


@app.get("/api/jobs/{job_id}/image/{name}")
def job_image(job_id: int, name: str):
    job = store.get_job(job_id)
    if not job or name not in ("all.jpg", "props.jpg"):
        raise HTTPException(404, "no such picture")
    f = _project(job) / "review" / name
    if not f.exists():
        raise HTTPException(404, "not made yet")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/jobs/{job_id}/plan")
def job_plan(job_id: int):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "no such job")
    p = _project(job)
    story = _read_json(p / "story.json") or {}
    props = (_read_json(p / "props.json") or {}).get("props", [])
    shots = [{"id": s["id"], "at": s["at"], "set": s["set"], "camera": s["camera"], "framing": s["framing"], "note": s.get("note", ""),
              "actors": [f'{a["who"]}:{a["mood"]}' for a in s["actors"]], "props": [x["name"] for x in s.get("props", [])]}
             for s in story.get("shots", [])]
    return {"shots": shots, "props": [{"name": x["name"], "desc": x["desc"], "span": x["span"]} for x in props], "metrics": _read_json(p / "metrics.json")}

# ───────────── assistant ─────────────
@app.get("/api/assistant")
def assistant_get():
    os.environ.update(autopilot.env_overrides())
    return {"fields": autopilot.fields(), "status": autopilot.status(), "task": automation.status(),
            "supported": automation.supported(), "youtube_ready": TOKEN.exists()}


@app.put("/api/assistant")
def assistant_put(b: Values):
    errs = autopilot.save(b.values)
    if errs:
        raise HTTPException(400, "; ".join(errs))
    os.environ.update(autopilot.env_overrides())
    return {"saved": True}


class Sched(BaseModel):
    enabled: bool
    run_time: str = "12:00"


@app.post("/api/assistant/schedule")
def assistant_schedule(b: Sched):
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", b.run_time):
        raise HTTPException(400, "time must look like 12:30")
    if b.enabled:
        if not TOKEN.exists():
            raise HTTPException(400, "Log in to YouTube first (YouTube tab)")
        try:
            automation.install(b.run_time)
        except RuntimeError as e:
            raise HTTPException(500, str(e))
        autopilot.save({"enabled": "1", "run_time": b.run_time})
    else:
        automation.remove()
        autopilot.save({"enabled": "0"})
    return {"ok": True}

# ───────────── channel: launch plan, approvals, results, disk ─────────────
@app.get("/api/launch")
def launch_get():
    return {"pending": launch.pending()}


class Pub(BaseModel):
    when: str = "now"


@app.post("/api/approvals/{job_id}/publish")
def approval_publish(job_id: int, b: Pub):
    os.environ.update(autopilot.env_overrides())
    try:
        return {"note": launch.publish(job_id, b.when)}
    except Exception as e:
        raise HTTPException(400, f"{type(e).__name__}: {str(e)[:300]}")


@app.get("/api/jobs/{job_id}/thumb")
def job_thumb(job_id: int):
    job = store.get_job(job_id)
    f = _project(job) / "thumb.jpg" if job else None
    if not f or not f.exists():
        raise HTTPException(404, "no thumbnail")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

@app.get("/api/series")
def series_list():
    return series.overview()


class SeriesId(BaseModel):
    id: int


@app.post("/api/series/remove")
def series_remove(b: SeriesId):
    return {"removed": series.remove(b.id)}

# ───────────── analytics: what the videos did and what the assistant learns from it ─────────────
@app.get("/api/analytics")
def analytics_get():
    os.environ.update(autopilot.env_overrides())          # the settings of the Assistant tab apply here too
    try:
        rows = analytics.dataset()
        rr = analytics.retention_rows(rows)
        try:
            from . import learning
            learned = learning.report(rows, rr)              # what was learned, how sure, which experiments run, which strategies were applied
        except Exception as e:
            learned = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        return {"rows": rows, "retention": rr, "insights": analytics.insights(rows), "learning": learned,
                "hints": {k: analytics.hints(k, rows) for k in ("topic", "hook", "storyboard")}}
    except Exception as e:
        raise HTTPException(400, f"{type(e).__name__}: {str(e)[:250]}")


@app.post("/api/analytics/refresh")
def analytics_refresh():
    try:
        return analytics.refresh()
    except Exception as e:
        raise HTTPException(400, f"{type(e).__name__}: {str(e)[:250]}")


@app.get("/api/analytics/export")
def analytics_export(fmt: str = "csv"):
    if fmt == "json":
        return Response(analytics.export_json(), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="channel_analytics.json"'})
    return Response(analytics.export_csv(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="channel_analytics.csv"'})


@app.get("/api/disk")
def disk_get():
    return cleanup.scan()


class Clean(BaseModel):
    mode: str
    days: int | None = None


@app.post("/api/cleanup")
def cleanup_run(b: Clean):
    if _running():
        raise HTTPException(409, "Stop the running work first")
    try:
        return cleanup.apply(b.mode, b.days)
    except ValueError as e:
        raise HTTPException(400, str(e))

# ───────────── YouTube ─────────────
@app.get("/api/youtube")
def youtube():
    return {"client": CLIENT.exists(), "token": TOKEN.exists()}


@app.post("/api/youtube/client")
def youtube_client(b: Text):
    try:
        data = json.loads(b.text)
    except ValueError:
        raise HTTPException(400, "This is not a valid JSON file")
    if not isinstance(data, dict) or not ({"installed", "web"} & set(data)):
        raise HTTPException(400, "This does not look like a Google OAuth client file (client_secret.json)")
    CLIENT.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"saved": True}


@app.post("/api/youtube/logout")
def youtube_logout():
    TOKEN.unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/usage")
def usage():
    from . import llm
    return {"models": llm.usage_rows()}


class Reset(BaseModel):
    what: str                    # blocks | counters


@app.post("/api/usage/reset")
def usage_reset(b: Reset):
    from . import llm
    if b.what == "blocks":
        llm.clear_blocks()
    elif b.what == "counters":
        llm.clear_counters()
    else:
        raise HTTPException(400, "unknown")
    return {"ok": True}

@app.get("/api/voices")
def voices():
    found = {p.stem[6:] for p in (REPO / "brand" / "assets").glob("voice_*.wav")}
    return sorted(found | set(VOICES))


@app.get("/api/voices/{name}/audio")
def voice_audio(name: str):
    f = REPO / "brand" / "assets" / f"voice_{name}.wav"
    if not re.fullmatch(r"[a-z]{2}_[a-z]+", name) or not f.exists():
        raise HTTPException(404, "no preview for this voice")
    return FileResponse(f, media_type="audio/wav")


@app.get("/api/gemini_voices")
def gemini_voices(lang: str = "en"):
    from . import gemini_voice as gv
    from .lang import LANGS
    code = lang if lang in LANGS else "en"
    return [{"name": k, "tone": v, "sample": gv.sample_path(k, code).exists()} for k, v in gv.VOICES.items()]


@app.get("/api/gemini_voices/{name}/audio")
def gemini_voice_audio(name: str, lang: str = "en"):
    from . import gemini_voice as gv
    from .lang import LANGS
    f = gv.sample_path(name, lang if lang in LANGS else "en")
    if not re.fullmatch(r"[A-Za-z]+", name) or not f.exists():
        raise HTTPException(404, "no sample for this voice yet")
    return FileResponse(f, media_type="audio/wav")


class VoiceSample(BaseModel):
    persona: str = ""
    intensity: str = ""
    language: str = ""


@app.post("/api/gemini_voices/{name}/sample")
def gemini_voice_sample(name: str, b: VoiceSample):
    from . import gemini_voice as gv
    if name not in gv.VOICES:
        raise HTTPException(404, "unknown voice")
    try:
        gv.sample(name, b.persona.strip() or None, b.intensity if b.intensity in gv.INTENSITY else None, b.language or None)
    except Exception as e:
        raise HTTPException(400, f"The sample could not be made: {str(e)[:200]}")
    return {"ok": True}


@app.get("/api/brand")
def get_brand():
    return {"text": json.dumps(brand.load(), indent=2)}


@app.put("/api/brand")
def put_brand(b: Text):
    try:
        data = json.loads(b.text)
        merged = brand._merge(brand.DEFAULTS, data)
        ch = merged["character"]
        if ch["preset"] not in ch["presets"]:
            raise ValueError("character.preset must be one of the keys of character.presets")
        if ch["appear"] not in ("first", "first_last", "none"):
            raise ValueError("character.appear must be first, first_last or none")
        float(merged["voice"]["speed"])
        if merged["voice"].get("engine", "gemini") not in ("gemini", "kokoro"):
            raise ValueError("voice.engine must be gemini or kokoro")
        from .lang import LANGS
        if merged["voice"].get("language", "en") not in LANGS:
            raise ValueError("voice.language must be en, ur or hi")
        if merged["voice"].get("language", "en") != "en" and merged["voice"].get("engine", "gemini") != "gemini":
            raise ValueError("Urdu and Hindi need the Gemini voice (voice.engine = gemini)")
    except (ValueError, TypeError, KeyError) as e:
        raise HTTPException(400, str(e))
    brand.PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"saved": True}


if __name__ == "__main__":
    import uvicorn
    host = os.getenv("HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost") and not os.getenv("DASHBOARD_PASSWORD"):
        raise SystemExit("Set DASHBOARD_PASSWORD in .env before exposing the dashboard (HOST is not local).")
    uvicorn.run(app, host=host, port=int(os.getenv("PORT", "8000")))

