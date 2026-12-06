import datetime as dt
import sqlite3
import sys
import time

import pytest

from shorts_agent import backup, health, llm, runner, store


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.delenv("BACKUP", raising=False)
    monkeypatch.delenv("BACKUP_KEEP", raising=False)
    for n, f in (("jobs", store), ("usage", llm)):
        p = tmp_path / f"{n}.db"
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE t(x)")
        con.execute("INSERT INTO t VALUES (?)", (n,))
        con.commit()
        con.close()
        monkeypatch.setattr(f, "DB", p)
    return tmp_path


def test_a_backup_holds_whole_copies_of_the_databases_and_no_secrets(env):
    out = backup.backup(today=dt.date(2026, 12, 1))
    assert out.name == "2026-12-01"
    for n in ("jobs", "usage"):
        assert sqlite3.connect(out / f"{n}.db").execute("SELECT x FROM t").fetchone() == (n,)
    assert (out / "brand" / "brand.json").exists() and (out / "niches").is_dir()
    names = {p.name for p in out.rglob("*")}
    assert not names & {".env", "token.json", "client_secret.json"}


def test_only_the_last_days_are_kept_and_a_day_is_replaced(env):
    for d in range(1, 6):
        backup.backup(keep=3, today=dt.date(2026, 12, d))
    assert [p.name for p in sorted((env / "backups").iterdir())] == ["2026-12-03", "2026-12-04", "2026-12-05"]
    backup.backup(keep=3, today=dt.date(2026, 12, 5))
    assert len(list((env / "backups").iterdir())) == 3 and backup.latest().name == "2026-12-05"


def test_the_assistant_makes_one_backup_a_day_and_it_can_be_switched_off(env, monkeypatch):
    assert backup.daily() is not None and backup.daily() is None
    monkeypatch.setenv("BACKUP", "0")
    shutil_target = env / "backups"
    for p in list(shutil_target.iterdir()):
        __import__("shutil").rmtree(p)
    assert backup.daily() is None and not any(shutil_target.iterdir())


def test_low_disk_space_cleans_up_and_stops_production_only_if_that_is_not_enough(monkeypatch):
    from shorts_agent import cleanup
    monkeypatch.setenv("DISK_MIN_GB", "5")
    free = iter([2.0, 2.0, 9.0])
    monkeypatch.setattr(health, "free_gb", lambda p=None: next(free))
    called = []
    monkeypatch.setattr(cleanup, "apply", lambda mode, days=None: called.append((mode, days)) or {})
    notes: list[str] = []
    assert health.disk_guard(notes) is True and called == [("slim", 0)] and "Disk space is low" in notes[0]
    monkeypatch.setattr(health, "free_gb", lambda p=None: 1.0)
    notes = []
    assert health.disk_guard(notes) is False and "no new video is made" in notes[-1]
    monkeypatch.setattr(health, "free_gb", lambda p=None: 50.0)
    assert health.disk_guard([]) is True


def test_stage_timeouts(monkeypatch):
    for n in ("STAGE_TIMEOUT_VIDEO", "STAGE_TIMEOUT_MIN", "STAGE_TIMEOUT_SCALE"):
        monkeypatch.delenv(n, raising=False)
    assert health.stage_timeout("video") == 120 * 60 and health.stage_timeout("voice") == 25 * 60 and health.stage_timeout("something") == 60 * 60
    monkeypatch.setenv("STAGE_TIMEOUT_MIN", "10")
    assert health.stage_timeout("video") == 10 * 60
    monkeypatch.setenv("STAGE_TIMEOUT_VIDEO", "30")
    monkeypatch.setenv("STAGE_TIMEOUT_SCALE", "4")
    assert health.stage_timeout("video") == 30 * 60 * 4
    monkeypatch.setenv("STAGE_TIMEOUT_MIN", "nonsense")
    assert health.stage_timeout("words") == 20 * 60 * 4


def test_a_stage_that_hangs_is_stopped_and_logged(tmp_path, monkeypatch):
    monkeypatch.setenv("STAGE_TIMEOUT_CUES", "0.02")                      # 1.2 seconds
    monkeypatch.delenv("STAGE_TIMEOUT_SCALE", raising=False)
    t0 = time.time()
    with pytest.raises(runner.StageError, match="did not finish in 0 minutes and was stopped"):
        runner.run_stage("cues", [sys.executable, "-c", "import time; time.sleep(60)"], tmp_path)
    assert time.time() - t0 < 20 and "STOPPED" in (tmp_path / "logs" / "cues.log").read_text(encoding="utf-8")


def test_a_stage_that_finishes_still_works(tmp_path):
    assert runner.run_stage("cues", [sys.executable, "-c", "print('all fine')"], tmp_path, must_contain="all fine") >= 0
    with pytest.raises(runner.StageError):
        runner.run_stage("cues", [sys.executable, "-c", "import sys; sys.exit(3)"], tmp_path)


def test_the_windows_scripts_are_in_the_repo():
    from shorts_agent.config import REPO
    on = (REPO / "install_autostart.bat").read_text(encoding="utf-8")
    assert "schtasks /Create" in on and "ONLOGON" in on and "start_ui.bat" in on and "schtasks /Delete" in (REPO / "remove_autostart.bat").read_text(encoding="utf-8")
