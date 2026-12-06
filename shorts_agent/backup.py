"""A daily copy of what cannot be made again: the job and usage databases (a consistent copy, even while the program runs), the brand, the assistant's settings and the niche packs.

  python -m shorts_agent.backup [--keep 14]      copies to backups/<date>/ and keeps the last 14 days

The secrets (.env, token.json, client_secret.json) are NOT copied: a backup is meant to be put on a drive or in a cloud folder.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import sqlite3
import sys
from pathlib import Path

from .config import REPO


def root() -> Path:
    return Path(os.getenv("BACKUP_DIR") or REPO / "backups")


def keep_days() -> int:
    try:
        return max(1, int(os.getenv("BACKUP_KEEP") or 14))
    except ValueError:
        return 14


def latest() -> Path | None:
    days = sorted(p for p in root().glob("20??-??-??") if p.is_dir()) if root().exists() else []
    return days[-1] if days else None


def _copy_db(src: Path, dst: Path) -> None:
    a = sqlite3.connect(str(src))
    b = sqlite3.connect(str(dst))
    try:
        a.backup(b)                                     # sqlite's own online backup: a whole, consistent file
    finally:
        b.close()
        a.close()


def backup(keep: int | None = None, today: dt.date | None = None) -> Path:
    """Make today's backup (replaces today's earlier one) and delete the old ones. Returns the folder."""
    from . import llm, store
    day = (today or dt.date.today()).isoformat()
    out = root() / day
    tmp = root() / f".{day}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for src in (Path(store.DB), Path(llm.DB)):
        if src.exists():
            _copy_db(src, tmp / src.name)
    for rel in ("brand/brand.json", "autopilot.json", "overlay"):
        p = REPO / rel
        if p.is_dir():
            shutil.copytree(p, tmp / rel, dirs_exist_ok=True)
        elif p.exists():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, tmp / rel)
    niches = REPO / "niches"
    if niches.exists():
        shutil.copytree(niches, tmp / "niches", dirs_exist_ok=True)
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    days = sorted(p for p in root().glob("20??-??-??") if p.is_dir())
    for old in days[:max(0, len(days) - (keep or keep_days()))]:
        shutil.rmtree(old, ignore_errors=True)
    return out


def daily() -> Path | None:
    """Once a day (BACKUP=0 switches it off): None when today's backup is there already."""
    if os.getenv("BACKUP", "1").strip() == "0":
        return None
    l = latest()
    if l and l.name == dt.date.today().isoformat():
        return None
    return backup()


def main() -> int:
    ap = argparse.ArgumentParser(description="back up the databases and the settings")
    ap.add_argument("--keep", type=int, default=None)
    a = ap.parse_args()
    out = backup(a.keep)
    print(f"backup written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
