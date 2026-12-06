"""Runs the engine pack's pipeline (voice, word timing, check, cues, mix, render) on a project folder, stage by stage."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from .config import SKILL_DIR, SKILL_PY, proc_flags, render_env


class StageError(RuntimeError):
    pass

def only_noise(out: str) -> bool:
    """capture.mjs said CHECK FAILED but every complaint is harmless browser noise (an aborted request, a favicon)."""
    if "CHECK FAILED" not in out:
        return False
    real = [l for l in out.splitlines() if l.startswith(("EXCEPTION", "ERROR", "HTTP ", "boot failed")) or (l.startswith("LOG ") and "favicon" not in l)]
    return not real

def run_stage(label: str, cmd: list[str], cwd: Path, must_contain: str | None = None) -> float:
    """Run one stage, save its log, raise StageError on failure. Returns seconds taken."""
    print(f"[{label}] running ...", flush=True)
    start = time.time()
    env = {**os.environ, **render_env("preview" if label == "check" else None, project=cwd)}   # the check only looks for errors: draw it tiny
    from .health import kill_tree, stage_timeout
    limit = stage_timeout(label)
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env,
                            creationflags=proc_flags(), start_new_session=(os.name != "nt"))
    try:
        out, err = proc.communicate(timeout=limit)
    except subprocess.TimeoutExpired:                        # a render that hangs must not block the assistant for ever
        kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=20)
        except Exception:
            out, err = "", ""
        (cwd / "logs").mkdir(exist_ok=True)
        (cwd / "logs" / f"{label}.log").write_text(f"$ {' '.join(cmd)}\n\nSTOPPED: no answer after {limit / 60:.0f} minutes\n\n{out}\n--- stderr ---\n{err}", encoding="utf-8")
        raise StageError(f"stage '{label}' did not finish in {limit / 60:.0f} minutes and was stopped (hung?). Raise STAGE_TIMEOUT_{label.upper()} (minutes) in .env if the stage is just slow.")
    p = subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    secs = time.time() - start
    log_dir = cwd / "logs"
    log_dir.mkdir(exist_ok=True)
    (log_dir / f"{label}.log").write_text(f"$ {' '.join(cmd)}\n\n{p.stdout}\n--- stderr ---\n{p.stderr}", encoding="utf-8")
    if p.returncode != 0:
        raise StageError(f"stage '{label}' failed (exit {p.returncode}). See logs/{label}.log")
    if must_contain and must_contain not in p.stdout and not (label == "check" and only_noise(p.stdout)):
        raise StageError(f"stage '{label}' did not print '{must_contain}'. See logs/{label}.log")
    print(f"[{label}] ok in {secs:.1f}s", flush=True)
    return secs


def build_stages(project: Path, out_name: str):
    node, capture = "node", ["tools/capture.mjs"]
    return [
        ("voice", [str(SKILL_PY), str(SKILL_DIR / "scripts" / "voice.py"), str(project)], None),
        ("words", [str(SKILL_PY), str(SKILL_DIR / "scripts" / "words.py"), str(project)], None),
        ("check", [node, *capture, "check"], "CHECK OK"),
        ("cues", [node, *capture, "cues"], None),
        ("mix", [str(SKILL_PY), "tools/mix.py", "."], None),
        ("video", [node, *capture, "video", f"renders/{out_name}.mp4"], None),
    ]


def run_pipeline(project: Path, out_name: str = "out", only: list[str] | None = None) -> Path:
    project = project.resolve()
    (project / "renders").mkdir(exist_ok=True)
    timings: dict[str, float] = {}
    for label, cmd, must in build_stages(project, out_name):
        if only and label not in only:
            continue
        if label == "video":
            from .render import render_parallel, workers
            if workers() > 1:
                timings[label] = render_parallel(project, out_name)
                continue
        if label == "voice":
            from . import gemini_voice, lang
            marker = project / "data" / "voice_fallback.txt"
            marker.unlink(missing_ok=True)                 # written again below only if the Gemini voice fails for this video
            code = lang.code() if lang.code() != "en" else lang.script_code(project)
            if code != "en":                              # Kokoro cannot speak Urdu or Hindi: never fall back to it, for the channel setting or for a translated script
                if not gemini_voice.wanted():
                    raise RuntimeError(f"{lang.info(code)['label']} videos need the Gemini voice: set the voice engine to Gemini (Brand tab) and GEMINI_API_KEY in .env")
                timings[label] = gemini_voice.synthesize(project)
                from .brand import apply_voice_fx
                apply_voice_fx(project)
                continue
            if gemini_voice.wanted():
                try:
                    timings[label] = gemini_voice.synthesize(project)
                    from .brand import apply_voice_fx
                    apply_voice_fx(project)
                    continue
                except (Exception, SystemExit) as e:
                    print(f"[voice] the Gemini voice failed ({type(e).__name__}: {str(e)[:220]}): using the local Kokoro voice for this video", flush=True)
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    marker.write_text(f"{type(e).__name__}: {str(e)[:300]}", encoding="utf-8")      # the assistant holds a video like this (no emotions)
        timings[label] = run_stage(label, cmd, project, must)
        if label == "voice":
            from .brand import apply_voice_fx
            apply_voice_fx(project)
    print("\nTimings:", {k: round(v, 1) for k, v in timings.items()})
    return project / "renders" / f"{out_name}.mp4"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("--name", default="out")
    ap.add_argument("--only", nargs="*", help="e.g. --only voice words")
    args = ap.parse_args()
    try:
        print("Output:", run_pipeline(args.project, args.name, args.only))
    except StageError as e:
        print("FAILED:", e)
        sys.exit(1)
