"""Pacing (pacing.py): cutting long shots, unfreezing cameras, close-up share. Pure functions on shot dicts, no rendering."""
from shorts_agent import pacing as P


def shot(at, end, **kw):
    d = {"set": "sea", "framing": "wide", "camera": "push_in", "focus_x": 50, "transition": "whip", "effect": "shake", "fx": "", "note": "n", "at": at, "end": end,
         "actors": [{"who": "a", "x0": 30, "x1": 60, "d": 1, "talk": True, "beats": [{"t": at + 0.5}, {"t": end - 0.5}], "t0": at}],
         "props": [{"name": "ship", "x": 50, "d": 0, "s": 1, "t0": at + 0.2, "move": "rise"}, {"name": "crate", "x": 70, "d": 1, "s": 1, "t0": end - 1.0, "move": "drop"}],
         "callouts": [{"text": "1848", "t": at + 0.3, "style": "label", "dur": 2}, {"text": "LATE", "t": end - 1.2, "style": "pop", "dur": 1}]}
    d.update(kw)
    return d


def test_a_long_shot_is_cut_at_a_spoken_line_and_the_story_carries_on():
    shots = [shot(10, 14.4), shot(14.4, 16)]
    cuts = P.split_long_shots(shots, [12.2, 14.4], 3.6)
    assert cuts == 1 and len(shots) == 3
    a, b, c = shots
    assert (a["at"], a["end"], b["at"], b["end"]) == (10, 12.2, 12.2, 14.4)          # the cut is on the start of a line
    assert b["framing"] != a["framing"] and b["camera"] != a["camera"] and b["transition"] == "cut" and b["effect"] == ""
    assert a["actors"][0]["x1"] == b["actors"][0]["x0"]                                 # the walk goes on from where it stopped
    assert [x["t"] for x in a["actors"][0]["beats"]] == [10.5] and [x["t"] for x in b["actors"][0]["beats"]] == [13.9]
    assert [p["name"] for p in a["props"]] == ["ship"] and [p["name"] for p in b["props"]] == ["ship", "crate"]
    assert b["props"][0]["move"] == "none" and b["props"][0]["t0"] < b["at"]            # already on screen: it does not pop a second time
    assert [x["text"] for x in a["callouts"]] == ["1848"] and [x["text"] for x in b["callouts"]] == ["LATE"]
    assert c["at"] == 14.4                                                                # the next shot is untouched


def test_short_shots_and_a_zero_limit_change_nothing():
    shots = [shot(0, 3.0), shot(3.0, 6.0)]
    assert P.split_long_shots(shots, [], 3.6) == 0 and len(shots) == 2
    assert P.split_long_shots(shots, [], 0) == 0
    assert P.split_long_shots([shot(0, 2.5)], [], 1.0) == 0                              # a piece must stay readable (1.4 s)


def test_the_first_seconds_use_the_tighter_limit():
    shots = [shot(2, 6.0), shot(12, 16.0)]
    P.split_long_shots(shots, [], 4.5, early_max_s=3.4, early_until=8.0)
    assert len(shots) == 3 and shots[0]["end"] < 6.0                                      # the early shot (4 s) was cut, the later one (4 s) was not


def test_a_frozen_camera_drifts_only_when_it_lasts():
    shots = [shot(0, 3.0, camera="static"), shot(3, 4.0, camera="static"), shot(4, 7, camera="drift")]
    assert P.unfreeze_cameras(shots, 1.5) == 1
    assert shots[0]["camera"] == "drift" and shots[1]["camera"] == "static"


def test_closeups_only_on_a_single_person_and_never_next_to_each_other():
    shots = [shot(i * 3, i * 3 + 3, framing="medium", actors=[{"who": "a", "x0": 40, "x1": 40, "d": 1, "beats": []}]) for i in range(8)]
    shots[3]["actors"].append({"who": "b", "x0": 70, "x1": 70, "d": 1, "beats": []})
    P.enforce_closeups(shots, 0.25, 0.4)
    close = [i for i, s in enumerate(shots) if s["framing"] == "close"]
    assert len(close) >= 2 and 3 not in close and all(b - a > 1 for a, b in zip(close, close[1:]))
    P.enforce_closeups(shots, 0.0, 0.125)
    assert sum(1 for s in shots if s["framing"] == "close") <= 1


def test_apply_follows_the_strategy_knobs():
    shots = [shot(10, 15.0, camera="static")]
    assert P.apply(shots, [], {"target_shot_s": 0, "max_shot_s": 6.2, "static_max_s": 1.5}) and shots[0]["camera"] == "drift" and len(shots) == 1
    shots = [shot(10, 15.0)]
    notes = P.apply(shots, [], {"target_shot_s": 3.0, "max_shot_s": 3.6, "static_max_s": 1.5})
    assert any("cut in pieces" in n for n in notes) and max(s["end"] - s["at"] for s in shots) <= 3.6 + 1e-6
