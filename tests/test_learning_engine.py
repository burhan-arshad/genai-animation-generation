"""The learning engine (learning.py, stats_lib.py): honest scores for small data, confidence levels, experiments, the strategy of a video,
retention-to-shot attribution. No YouTube, no network: rows and an isolated jobs.db."""
import datetime as dt
import math
import random

import pytest

from shorts_agent import learning as L
from shorts_agent import stats_lib as S
from shorts_agent import store
from shorts_agent.analytics_dims import DIMS

NOW = dt.datetime(2026, 12, 15, tzinfo=dt.timezone.utc)


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "jobs.db")


def row(i, pct=40.0, views=200, age=20, **kw):
    r = {"id": i, "topic": f"Case {i}", "privacy": "public", "published": (NOW - dt.timedelta(days=age)).isoformat(), "views": views, "views7": views,
         "avg_pct": pct, "pct7": pct, "likes": 5, "comments": 1, "shares": 1, "kind": "hoax", "has_features": 1, "hook_words": 8, "hook_number": 0, "hook_contrast": 0,
         "hook_question": 0, "hook_year_first": 0, "end_question": 0, "avg_shot_s": 3.0, "moving_props": 3, "night_pct": 50, "closeup_pct": 10, "callouts": 4,
         "duration": 40, "music": "mystery", "voice": "Charon", "hook_line": "x", "hook_type": "", "end_type": "", "published_hour": 18}
    r.update(kw)
    return r


# ---- the score ----
def test_missing_retention_is_not_zero():
    rows = [row(i, 40 + i, 100 + 10 * i) for i in range(10)] + [row(99, 0.0, 2)]      # 2 viewers, 0% watched: not enough viewers to say anything
    L.score_rows(rows, NOW)
    tiny = rows[-1]
    assert tiny["perf_parts"]["ret"] is None and tiny["perf_parts"]["eng"] is None and tiny["perf"] is not None
    assert tiny["perf_parts"]["views"] < 0.2                  # but its (very few) views still count


def test_a_few_viewers_do_not_make_a_champion():
    rows = [row(i, 40, 300) for i in range(12)] + [row(50, 95.0, 12), row(51, 60.0, 900)]
    L.score_rows(rows, NOW)
    a, b = rows[-2], rows[-1]                                  # 12 viewers at 95% vs 900 viewers at 60%
    assert b["ret_shrunk"] > a["ret_shrunk"] or a["ret_shrunk"] < 70      # shrunk towards the channel: 95% on 12 viewers is not believed
    assert b["perf"] > a["perf"]


def test_one_viral_video_cannot_dominate():
    rows = [row(i, 40, 100 + i) for i in range(10)] + [row(77, 40, 5_000_000)]
    L.score_rows(rows, NOW)
    p = sorted(r["perf"] for r in rows)
    assert p[-1] - p[-2] < 0.25                                # ranks: a million views more is not a million times better


def test_young_videos_are_provisional_and_private_ones_are_not_scored():
    rows = [row(i, 40 + i, 100 + i) for i in range(6)] + [row(70, 90, 900, age=3), row(71, 90, 900, privacy="private"), row(72, 90, 900, age=1)]
    L.score_rows(rows, NOW)
    young, private, newborn = rows[-3:]
    assert young["perf"] is not None and young["provisional"] and not young["mature"]
    assert private["perf"] is None and newborn["perf"] is None
    assert young not in L.mature_scored(rows)


def test_raw_metrics_are_never_changed():
    rows = [row(i, 40 + i, 100 + i) for i in range(6)]
    before = [(r["views"], r["avg_pct"], r["likes"]) for r in rows]
    L.score_rows(rows, NOW)
    assert [(r["views"], r["avg_pct"], r["likes"]) for r in rows] == before


# ---- statistics ----
def test_shrink_pulls_small_samples_to_the_prior():
    assert abs(S.shrink(100, 2, 40, 40) - 40) < 5 and abs(S.shrink(60, 4000, 40, 40) - 60) < 1


def test_bh_q_values_are_never_smaller_than_p_and_monotone():
    ps = [0.001, 0.02, 0.04, 0.3, 0.9]
    q = S.bh_qvalues(ps)
    assert all(x >= p for x, p in zip(q, ps)) and q == sorted(q)


def test_compare_is_deterministic():
    a, b = [0.8, 0.7, 0.9, 0.75, 0.85], [0.3, 0.4, 0.35, 0.5, 0.45]
    assert S.compare(a, b) == S.compare(a, b) and S.compare(a, b)["p"] < 0.05


def test_confidence_needs_sample_size_effect_and_statistics():
    ci = (0.1, 0.4)
    assert S.confidence(3, 30, 0.5, 0.001, 0.001, ci, ci) == "LOW"            # a big effect on 3 videos
    assert S.confidence(10, 10, 0.2, 0.03, 0.1, ci, ci) == "MEDIUM"
    assert S.confidence(20, 20, 0.2, 0.01, 0.04, ci, ci) == "HIGH"
    assert S.confidence(20, 20, 0.2, 0.2, 0.5, ci, ci) == "LOW"                # a big sample but no statistical support


# ---- insights ----
def _two_kinds(n_each, gap):
    rnd = random.Random(1)
    good = [row(i, 55 + rnd.random() * 5, 400 + rnd.randint(0, 80), kind="hoax") for i in range(n_each)]
    bad = [row(100 + i, 55 - gap + rnd.random() * 5, 400 - gap * 6 + rnd.randint(0, 80), kind="vanished") for i in range(n_each)]
    rows = good + bad
    L.score_rows(rows, NOW)
    return rows


def test_a_clear_difference_on_few_videos_is_low_and_on_many_videos_is_not():
    few = [c for c in L.analyze(_two_kinds(4, 20), DIMS) if c["dim"] == "kind"]
    many = [c for c in L.analyze(_two_kinds(20, 20), DIMS) if c["dim"] == "kind"]
    assert few[0]["confidence"] == "LOW" and few[0]["group_n"] == 4
    assert many[0]["confidence"] in ("MEDIUM", "HIGH") and many[0]["value"] == "hoax" and many[0]["direction"] == "better"
    assert {"effect", "p", "q", "ci80", "ci90", "group_evidence", "note"} <= set(many[0])


def test_insights_say_what_moves_together_with_them():
    rows = [row(i, 60, 500, kind="hoax", duration=30, avg_shot_s=2.0) for i in range(10)] + [row(50 + i, 40, 200, kind="vanished", duration=50, avg_shot_s=4.0) for i in range(10)]
    L.score_rows(rows, NOW)
    c = next(x for x in L.analyze(rows, DIMS) if x["dim"] == "kind" and x["value"] == "hoax")
    assert c["confounds"] and "cannot be credited alone" in c["note"]


def test_only_medium_and_high_insights_are_rules_and_weakened_ones_are_rejected():
    L.save_insights(L.analyze(_two_kinds(20, 20), DIMS))
    assert any(r["dim"] == "kind" and r["value"] == "hoax" for r in L.rules())
    L.save_insights(L.analyze(_two_kinds(4, 20), DIMS))                         # the evidence shrinks: the rule must not survive
    assert not any(r["dim"] == "kind" for r in L.rules())
    rejected = [i for i in L.items("insight") if i["status"] == "rejected"]
    assert rejected and all(i["confidence"] == "LOW" for i in rejected)
    assert any(h for h in L._con().execute("SELECT * FROM learn_history WHERE kind='insight'"))      # the change is on record


# ---- experiments ----
def test_experiments_run_one_at_a_time_with_balanced_arms():
    e = L.ensure_experiment()
    assert e["var"] == "intro_lines" and L.ensure_experiment()["id"] == e["id"]
    arms = []
    for job in range(1, 9):
        s = L.job_strategy(job, [], kind="hoax")
        arms.append(s["experiment"]["arm"])
    assert abs(arms.count("control") - arms.count("short_intro")) <= 1
    s = L.strategy_of(1)
    assert s["decisions"] and s["experiment"]["var"] == "intro_lines"
    knobs = L.strategy_of(next(j for j, a in enumerate(arms, 1) if a == "short_intro"))["knobs"]
    assert knobs["intro_lines_max"] == 1


def _finish(arm_perf):
    """jobs 1..n are assigned to the running experiment; give them scores"""
    rows = []
    for job, perf in arm_perf.items():
        r = row(job, 50, 300)
        r.update(perf=perf, mature=True)
        rows.append(r)
    return rows


def test_an_experiment_never_concludes_before_every_arm_has_enough_videos():
    L.ensure_experiment()
    for job in range(1, 5):
        L.job_strategy(job, [], kind="hoax")
    rows = _finish({1: 0.9, 2: 0.1, 3: 0.9, 4: 0.1})
    out = L.evaluate_experiments(rows)
    assert out[0]["conclusion"] == "continue" and "waiting" in out[0]["result"]
    assert L.running_experiment() is not None


def test_a_clear_result_concludes_and_a_lucky_one_does_not():
    L.ensure_experiment()
    for job in range(1, 13):
        L.job_strategy(job, [], kind="hoax")
    arm = {j: L.strategy_of(j)["experiment"]["arm"] for j in range(1, 13)}
    rnd = random.Random(3)
    clear = _finish({j: (0.75 if arm[j] == "short_intro" else 0.35) + rnd.random() * 0.05 for j in arm})
    out = L.evaluate_experiments(clear)
    assert out[0]["conclusion"] == "supported"
    adopted = L.adopted()
    assert adopted and adopted[0]["knobs"] == {"intro_lines_max": 1} and adopted[0]["confidence"] == "MEDIUM"
    nxt = L.ensure_experiment()                                   # the next variable, one at a time
    assert nxt["var"] == "shot_pacing"
    assert L.job_strategy(99, [], kind="hoax")["knobs"]["intro_lines_max"] == 1       # the adopted result is now a default


def test_no_clear_difference_is_a_result_too():
    L.ensure_experiment()
    for job in range(1, 17):
        L.job_strategy(job, [], kind="hoax")
    rnd = random.Random(5)
    flat = _finish({j: 0.5 + (rnd.random() - 0.5) * 0.1 for j in range(1, 17)})
    assert L.evaluate_experiments(flat)[0]["conclusion"] in ("no_clear_difference", "continue")


# ---- strategy ----
def test_the_strategy_records_every_decision_and_what_each_stage_applied():
    s = L.job_strategy(5, [], kind="code")
    assert s["knobs"]["intro_lines_max"] in (1, 3) and s["decisions"][0]["source"] == "default"
    L.record_applied(5, "storyboard", {"story_starts_at_s": 4.2})
    assert L.strategy_of(5)["applied"]["storyboard"]["story_starts_at_s"] == 4.2


def test_strategy_text_is_instructions_not_examples():
    t = L.strategy_text({**L.DEFAULT_KNOBS, "intro_lines_max": 1, "target_shot_s": 3.0, "max_shot_s": 3.6}, "storyboard")
    assert "intro_lines" in t and "3.6" in t and L.strategy_text(L.DEFAULT_KNOBS, "storyboard") == ""
    assert "8 words" in L.strategy_text({**L.DEFAULT_KNOBS, "hook_max_words": 8}, "hook")


def test_kind_choice_keeps_variety():
    for seed in range(30):
        kind, why = L.choose_kind([], ["hoax", "code", "hoax"], ["hoax", "code", "theft", "vanished"], seed)
        assert kind not in ("hoax", "code")                       # never the kind of the last two videos


def test_formula_weights_do_not_trust_one_lucky_video():
    rows = [row(i, 50, 300, hook_type="a") for i in range(10)]
    L.score_rows(rows, NOW)
    for r in rows[:9]:
        r["perf"] = 0.5
    rows[9]["perf"] = 0.99
    rows[9]["hook_type"] = "b"
    w = L.formula_weights(rows, ["a", "b", "c"], [])["hooks"]
    assert w["c"] > w["a"]                                        # never tried: explored
    assert w["b"] < 0.9                                           # one lucky video (0.99) is shrunk, not believed


# ---- where viewers leave ----
def _video(i, leaky_story, n_shots=6):
    dur = 40.0
    shots = []
    t = 0.0
    for k in range(n_shots):
        d = 6.0
        shots.append([t, "medium", "study" if k < 2 else "sea", "static" if (k == 3 and leaky_story) else "push_in", t + d, 1, 1, 1, 1, "day", ""])
        t += d
    curve, v = [], 1.1
    for p in range(100):
        sec = (p + 1) / 100 * dur
        k = min(n_shots - 1, int(sec // 6))
        v -= 0.006 + (0.012 if (k == 3 and leaky_story) else 0)
        curve.append(round(max(v, 0.02), 4))
    return {"id": i, "duration": dur, "curve": curve, "timeline": {"shots": shots}}


def test_shot_attribution_finds_the_shots_viewers_leave_in():
    vids = [_video(i, True) for i in range(14)]
    f = {x["key"]: x for x in L.shot_findings(vids)}
    st = f["static:yes"]
    assert st["direction"] == "leave faster" and st["excess_pp_per_s"] > 0.3 and st["videos"] == 14 and st["confidence"] in ("MEDIUM", "HIGH")
    assert "Correlation" in st["note"]
    few = {x["key"]: x for x in L.shot_findings(vids[:3])}
    assert all(x["confidence"] == "LOW" for x in few.values())


def test_old_snapshots_with_four_fields_still_work():
    v = _video(1, False)
    v["timeline"]["shots"] = [s[:4] for s in v["timeline"]["shots"]]
    assert L.shot_table([v]) is not None


def test_the_drop_pattern_needs_several_videos():
    mk = lambda i, t: {"id": i, "drops": [{"t": t, "loss": 0.1}]}
    assert L.drop_pattern([mk(1, 5.0), mk(2, 5.5)]) is None
    p = L.drop_pattern([mk(i, 5.0 + i * 0.2) for i in range(8)] + [mk(20, 20.0)])
    assert p["videos_in_window"] >= 7 and p["confidence"] in ("MEDIUM", "HIGH")


def test_update_runs_the_whole_loop_and_keeps_history():
    rows = _two_kinds(20, 20)
    out = L.update(rows, DIMS, [_video(i, True) for i in range(8)], [])
    assert out["insights"] > 0 and out["shot_findings"] > 0 and L.items("insight") and L.items("shot")
    rep = L.report(rows)
    assert rep["insights"]["supported"] and "history" in rep and rep["experiments"] == []
