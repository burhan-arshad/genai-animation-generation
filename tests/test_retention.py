import json
import shutil

import pytest

from shorts_agent import analytics as A, store
from tests.test_improvements import db, make_job  # noqa: F401  (the fixture and the helper that build a project folder)
from tests.test_learning import row

TL = {"lines": [[0.3, 3.0, "Nobody saw the giant arrive."], [3.1, 6.0, "It was gone by morning."], [6.1, 40.0, "The rest of the story."]],
      "shots": [[0.0, "close", "study", "push_in"], [3.0, "wide", "street", "static"]]}


def curve(drop_at=7, drop=0.3):
    c, v = [], 1.0
    for k in range(100):
        v -= drop if k == drop_at else 0.004
        c.append(round(v, 4))
    return c


def test_the_report_finds_the_biggest_drop_and_what_was_on_screen():
    rep = A.retention_report(curve(), 40.0, TL)
    big = max(rep["drops"], key=lambda d: d["loss"])
    assert big["t"] == 3.2 and big["loss"] == pytest.approx(0.304, abs=0.01)
    assert big["line"] == "It was gone by morning." and big["shot"] == "wide/street"
    assert rep["stay_3s"] > rep["stay_10s"] > rep["end"] and 0 < rep["stay_half"] < rep["stay_3s"]
    assert A.retention_report([], 40.0) == {} and A.retention_report(curve(), 0) == {}


def test_a_flat_curve_has_no_drops():
    assert A.retention_report([1.0 - 0.002 * k for k in range(100)], 30.0)["drops"] == []


def test_the_curve_is_asked_from_youtube_and_sorted():
    calls = {}

    class Q:
        def execute(self):
            return {"rows": [[0.02, 0.9], [0.01, 0.95]] + [[k / 100, 0.9 - k / 200] for k in range(3, 101)]}

    class Reports:
        def query(self, **kw):
            calls.update(kw)
            return Q()

    class An:
        def reports(self):
            return Reports()

    c = A.fetch_curve(An(), "VID", "2026-11-01", "2026-12-01")
    assert c[0] == 0.95 and c[1] == 0.9 and len(c) == 100
    assert calls["dimensions"] == "elapsedVideoTimeRatio" and calls["metrics"] == "audienceWatchRatio" and calls["filters"] == "video==VID" and calls["ids"] == "channel==MINE"

    class Few(Q):
        def execute(self):
            return {"rows": [[0.5, 0.5]]}

    class R2(Reports):
        def query(self, **kw):
            return Few()

    class An2(An):
        def reports(self):
            return R2()

    assert A.fetch_curve(An2(), "VID", "a", "b") is None


def add_stats(job_id, c):
    con = A._con()
    con.execute("INSERT OR REPLACE INTO stats(job_id, views, likes, comments, avg_pct, avg_sec, published, privacy, curve) VALUES(?,?,?,?,?,?,?,?,?)",
                (job_id, 120, 3, 2, 45.0, 18.0, "2026-11-20T10:00:00Z", "public", json.dumps(c)))
    con.commit()


def test_the_dashboard_rows_name_the_line_even_after_the_project_folder_is_cleaned(db):  # noqa: F811
    job, p = make_job(db, "The Cardiff Giant")
    (p / "data" / "lines.json").write_text(json.dumps({"lines": [{"i": i, "start": a, "end": b, "text": t} for i, (a, b, t) in enumerate(TL["lines"])]}))
    (p / "story.json").write_text(json.dumps({"duration": 40, "shots": [{"at": a, "framing": f, "set": s, "camera": c} for a, f, s, c in TL["shots"]]}))
    add_stats(job["id"], curve())
    assert A.snapshot(store.get_job(job["id"])) is True
    rr = A.retention_rows()
    assert rr and max(rr[0]["drops"], key=lambda d: d["loss"])["line"] == "It was gone by morning."
    shutil.rmtree(p)                                                       # a cleanup
    rr2 = A.retention_rows()
    assert rr2 == rr
    s = A.retention_summary(rr2)
    assert s["videos"] == 1 and s["typical_biggest_drop_s"] == 3.2
    csv_text = A.export_csv()
    assert "curve" not in csv_text.splitlines()[0]
    assert json.loads(A.export_json())["insights"]["retention"]["videos"] == 1


def test_comments_per_100_views_are_compared_by_the_way_a_video_ends():
    rows = [row(i, 80, 100, end_type="open_question", comments=6) for i in range(4)] + [row(i + 10, 40, 100, end_type="reveal_last", comments=0) for i in range(4)]
    A.with_perf(rows)
    g = {x["key"]: x for x in A.insights(rows)["groups"]}["end_type"]
    by = {v["value"]: v for v in g["values"]}
    assert by["open_question"]["comments_per_100"] == 6.0 and by["reveal_last"]["comments_per_100"] == 0.0


def test_the_command_line_report(db, capsys):  # noqa: F811
    job, p = make_job(db, "The Cardiff Giant")
    (p / "data" / "lines.json").write_text(json.dumps({"lines": [{"i": i, "start": a, "end": b, "text": t} for i, (a, b, t) in enumerate(TL["lines"])]}))
    add_stats(job["id"], curve())
    assert A.main(["retention"]) == 0
    out = capsys.readouterr().out
    assert "still watching at 3 s" in out and "It was gone by morning." in out


# ───────────── a failed retention request is not silent ─────────────
def got(vid="V1", views=50, privacy="public", days=5):
    import datetime as dt
    pub = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {vid: {"views": views, "privacy": privacy, "published": pub}}


class FakeAn:
    def __init__(self, rows=None, error=None):
        self.rows, self.error, self.asked = rows, error, []

    def reports(self):
        return self

    def query(self, **kw):
        self.asked.append(kw["filters"])
        return self

    def execute(self):
        if self.error:
            raise self.error
        return {"rows": self.rows}


def test_only_public_videos_of_two_days_and_twenty_views_are_asked_for_a_curve():
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    g = {**got("A"), **got("B", views=5), **got("C", privacy="private"), **got("D", days=1)}
    an = FakeAn(rows=[[k / 100, 0.9 - k / 200] for k in range(1, 101)])
    assert A.fetch_curves(an, g, now, now.date()) == (1, 1, []) and an.asked == ["video==A"] and len(json.loads(g["A"]["curve"])) == 100 and "curve" not in g["B"]


def test_an_error_of_the_api_is_kept_and_shown(tmp_path, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(A, "STATUS_FILE", tmp_path / "status.json")
    now = dt.datetime.now(dt.timezone.utc)
    g = got("A")
    tried, saved, errs = A.fetch_curves(FakeAn(error=RuntimeError("Forbidden: no permission for audienceWatchRatio")), g, now, now.date())
    assert (tried, saved) == (1, 0) and "Forbidden" in errs[0] and "curve" not in g["A"]
    A.set_curve_status(tried, saved, errs[0])
    assert A.curve_status()["error"].startswith("RuntimeError: Forbidden") and A.curve_status()["tried"] == 1
    assert A.insights([row(1, 50, 100)])["retention_status"]["tried"] == 1
    monkeypatch.setattr(A, "STATUS_FILE", tmp_path / "missing.json")
    assert A.curve_status() == {}


def test_too_few_rows_from_youtube_is_not_an_error_but_no_curve():
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    g = got("A")
    assert A.fetch_curves(FakeAn(rows=[[0.5, 0.5]]), g, now, now.date()) == (1, 0, [])
