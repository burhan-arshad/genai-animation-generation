"""Keeping the system alive: a daily backup of the databases and the settings, a disk-space guard, and a watchdog for stages that hang.

  python -m shorts_agent.backup            (see backup.py)
  python -m shorts_agent.health            free disk space and the age of the last backup
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from .config import PROJECTS_ROOT


def free_gb(path: Path | None = None) -> float:
    p = Path(path or PROJECTS_ROOT)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def min_free_gb() -> float:
    try:
        return float(os.getenv("DISK_MIN_GB") or 3)
    except ValueError:
        return 3.0


def disk_guard(notes: list[str]) -> bool:
    """True = enough space to make videos. When it runs low, the heavy folders of videos that are already uploaded are cleaned (their stats are saved first)."""
    need = min_free_gb()
    if free_gb() >= need:
        return True
    notes.append(f"Disk space is low ({free_gb():.1f} GB free, {need:g} GB needed): cleaning the folders of uploaded videos.")
    try:
        from . import cleanup
        cleanup.apply("slim", 0)
    except Exception as e:
        notes.append(f"The cleanup failed ({type(e).__name__}): {str(e)[:120]}")
    if free_gb() >= need:
        return True
    notes.append(f"Still only {free_gb():.1f} GB free: no new video is made until there is more space (free some disk space or lower DISK_MIN_GB in .env).")
    return False


# ───────────── the watchdog ─────────────
STAGE_MINUTES = {"voice": 25, "words": 20, "check": 10, "cues": 10, "mix": 15, "video": 120}


def stage_timeout(label: str) -> float:
    """Seconds a stage may take before it is stopped as hung. STAGE_TIMEOUT_<LABEL>=minutes or STAGE_TIMEOUT_MIN=minutes; episodes of a series get STAGE_TIMEOUT_SCALE times more."""
    def num(name: str) -> float | None:
        try:
            v = float(os.getenv(name) or "")
            return v if v > 0 else None
        except ValueError:
            return None
    mins = num(f"STAGE_TIMEOUT_{label.upper()}") or num("STAGE_TIMEOUT_MIN") or STAGE_MINUTES.get(label, 60)
    return mins * 60 * (num("STAGE_TIMEOUT_SCALE") or 1)


def kill_tree(p: subprocess.Popen) -> None:
    """Stop a process and everything it started (Chrome too)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=30)
        else:
            import signal
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except Exception:
        pass
    try:
        p.kill()
    except Exception:
        pass


def main() -> int:
    from . import backup
    print(f"free disk space: {free_gb():.1f} GB (needed: {min_free_gb():g} GB)")
    last = backup.latest()
    print(f"last backup: {last.name if last else 'none yet'}  (python -m shorts_agent.backup)")
    return 0 if free_gb() >= min_free_gb() else 1


if __name__ == "__main__":
    sys.exit(main())
