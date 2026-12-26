import json
import sys
from pathlib import Path

import pytest

from assignment import Decision, Engine, Experiment, ExposureLog, equal_split
from assignment.analysis import MetricSpec, analyze

ROOT = Path(__file__).parents[1]
AB = equal_split(["control", "treatment"])
OEC = MetricSpec("buy", "buy", role="oec")


def seen(unit, variant, reason="assigned"):
    return Decision("a", unit, variant, reason)


def exp(variants=AB):
    return Experiment("a", "main", variants)


def filled(n=1_000, variants=("control", "treatment"), ts=100.0):
    log = ExposureLog()
    log.log_many([(seen(f"{v}{i}", v), ts) for v in variants for i in range(n)])
    return log


def buys(variant, n, ts=200.0):
    return [(f"{variant}{i}", "buy", ts, 1.0) for i in range(n)]


def test_keeps_earliest_exposure_even_if_events_arrive_late():
    log = ExposureLog()
    for ts in (50.0, 10.0, 90.0):
        assert log.log(seen("u", "control"), ts)
    assert log.read("a").first == {"u": ("control", 10.0)}


def test_users_outside_the_test_are_not_logged():
    log = ExposureLog()
    assert not log.log(seen("u", None, "not_in_traffic"), 1.0)
    assert log.read("a").first == {}


def test_overrides_and_mixed_users_are_excluded():
    log = ExposureLog()
    log.log(seen("qa", "treatment", "override"), 1.0)
    log.log(seen("mixed", "control"), 1.0)
    log.log(seen("mixed", "treatment"), 2.0)
    log.log(seen("ok", "control"), 1.0)
    got = log.read("a")
    assert set(got.first) == {"ok"}
    assert got.excluded == {"qa": "override", "mixed": "saw two variants"}


def test_log_survives_reopening(tmp_path):
    log = ExposureLog(tmp_path / "e.db")
    log.log(seen("u", "control"), 1.0)
    log.close()
    assert "u" in ExposureLog(tmp_path / "e.db").read("a").first


def test_ship_and_dont_ship():
    log = filled()
    for control, treatment, want in ((100, 160, "ship"), (160, 100, "don't ship")):
        events = buys("control", control) + buys("treatment", treatment)
        r = analyze(exp(), log.read("a"), events, [OEC], planned_per_arm=1_000)
        assert r.decision == want
        assert r.scorecards["treatment"]["buy"].value_a == control / 1_000


def test_no_ship_decision_before_the_planned_size():
    events = buys("control", 100) + buys("treatment", 160)
    r = analyze(exp(), filled().read("a"), events, [OEC], planned_per_arm=1_001)
    assert r.decision == "keep running"


def test_sample_ratio_mismatch_is_flagged_at_any_time():
    log = filled(1_000, ("control",))
    log.log_many([(seen(f"treatment{i}", "treatment"), 1.0) for i in range(800)])
    r = analyze(exp(), log.read("a"), buys("treatment", 300), [OEC], planned_per_arm=9_999)
    assert r.decision == "invalid"


def test_outcomes_before_exposure_or_from_strangers_do_not_count():
    events = buys("control", 500, ts=99.0) + buys("stranger", 500) + buys("control", 3, ts=100.0)
    r = analyze(exp(), filled().read("a"), events, [OEC], planned_per_arm=1_000)
    assert r.scorecards["treatment"]["buy"].value_a == 3 / 1_000


def test_window_gives_everyone_the_same_time():
    log = filled(1_000, ts=100.0)
    log.log(seen("late", "control"), 195.0)
    events = buys("control", 10, ts=109.0) + buys("control", 50, ts=110.0)
    r = analyze(exp(), log.read("a"), events, [OEC], 1_000, window=10, as_of=200)
    assert r.excluded == {"window still open": 1}
    assert r.scorecards["treatment"]["buy"].value_a == 10 / 1_000


def test_repeat_events_count_once_for_rates_and_add_up_for_means():
    events = [("control0", "buy", 200.0, 5.0)] * 3
    revenue = MetricSpec("revenue", "buy", kind="mean")
    r = analyze(exp(), filled().read("a"), events, [OEC, revenue], 1_000)
    card = r.scorecards["treatment"]
    assert card["buy"].value_a == 1 / 1_000
    assert card["revenue"].value_a == pytest.approx(15 / 1_000)


def test_covariate_turns_on_cuped():
    log = filled(500)
    before = {f"{v}{i}": float(i % 7) for v in AB for i in range(500)}
    events = [(u, "buy", 200.0, x + int(u[-1]) / 10) for u, x in before.items()]
    spec = MetricSpec("revenue", "buy", kind="mean", role="oec")
    adjusted = MetricSpec("revenue", "buy", kind="mean", role="oec", covariate=before)
    plain, cuped = (
        analyze(exp(), log.read("a"), events, [s], 500).scorecards["treatment"]["revenue"]
        for s in (spec, adjusted)
    )
    assert cuped.cuped
    assert cuped.ci_high - cuped.ci_low < 0.5 * (plain.ci_high - plain.ci_low)


def test_three_arms_use_a_stricter_level():
    arms = equal_split(["control", "b", "c"])
    log = filled(1_000, tuple(arms))
    r = analyze(exp(arms), log.read("a"), buys("c", 100), [OEC], 1_000)
    assert set(r.scorecards) == {"b", "c"}
    assert r.scorecards["c"].alpha == 0.025
    assert r.scorecards["c"].decision == "ship"
    assert r.decision == "ship"


def test_empty_experiment_keeps_running():
    assert analyze(exp(), ExposureLog().read("a"), [], [OEC], 100).decision == "keep running"


def test_bad_input():
    read = filled(5).read("a")
    with pytest.raises(ValueError):
        MetricSpec("x", "x", kind="median")
    with pytest.raises(ValueError):
        MetricSpec("x", "x", covariate={})
    with pytest.raises(ValueError):
        analyze(exp(), read, [], [OEC], planned_per_arm=0)
    with pytest.raises(ValueError):
        analyze(exp(), read, [], [OEC], 10, window=5)


def test_example_pipeline_runs_through_the_real_engine():
    sys.path.insert(0, str(ROOT / "examples"))
    from end_to_end import simulate

    assert simulate(seed=1).decision == "ship"
    assert simulate(seed=1, lift=0.0, lost=0.15).decision == "invalid"


def test_readout_vectors_match_the_scorecard():
    """demo/engine.js is checked against the same file."""
    for v in json.loads((ROOT / "tests" / "readouts.json").read_text()):
        log = ExposureLog()
        log.log_many(
            [(seen(f"{a}{i}", a), 1.0) for a, n in zip(AB, v["n"], strict=True) for i in range(n)]
        )
        events = buys("control", v["x"][0]) + buys("treatment", v["x"][1])
        r = analyze(exp(), log.read("a"), events, [OEC], v["planned"])
        assert r.decision == v["decision"]
        assert r.scorecards["treatment"]["buy"].p_value == pytest.approx(v["p"])


def test_engine_to_log_to_analysis():
    engine = Engine()
    e = engine.add(Experiment("a", "main", AB))
    engine.ramp("a", 5_000)
    log = ExposureLog()
    logged = log.log_many([(engine.assign("a", f"u{i}"), 1.0) for i in range(4_000)])
    r = analyze(e, log.read("a"), [("u1", "buy", 2.0, 1.0)], [OEC], 100)
    assert sum(r.counts.values()) == logged
    assert r.decision == "inconclusive"
