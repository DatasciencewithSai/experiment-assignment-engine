import json
from dataclasses import replace
from pathlib import Path

import pytest

from assignment import Experiment, ExposureLog, equal_split
from assignment.analysis import MetricSpec, analyze
from assignment.sandbox import Arm, Scenario, binomial8, main, simulate


def same(got, want):
    """Counts, days and verdicts must be identical. Decimals may differ in the last digits by CPU."""
    if isinstance(want, dict):
        assert got.keys() == want.keys()
        for k in want:
            same(got[k], want[k])
    elif isinstance(want, list):
        assert len(got) == len(want)
        for g, w in zip(got, want, strict=True):
            same(g, w)
    elif isinstance(want, float):
        assert got == pytest.approx(want, rel=1e-7, abs=1e-12)
    else:
        assert got == want


def test_saved_runs_still_come_out_the_same():
    """demo/sandbox.js is checked against the same file."""
    path = Path(__file__).with_name("sandbox_runs.json")
    for saved in json.loads(path.read_text())[1:4]:
        s = saved["scenario"]
        s["arms"] = [Arm(**a) for a in s["arms"]]
        s["stages"] = tuple(tuple(x) for x in s["stages"])
        same(json.loads(json.dumps(simulate(Scenario(**s)))), saved["run"])


def test_totals_match_the_exposure_log_and_the_scorecard():
    log, outcomes = ExposureLog(), []
    r = simulate(Scenario(mde=0.2), log, outcomes)
    exp = Experiment("sandbox", "paywall", equal_split(["control", "B"]))
    metrics = [
        MetricSpec("buy", "buy", role="oec"),
        MetricSpec("error", "error", role="guardrail", higher_is_better=False),
    ]
    got = analyze(exp, log.read("sandbox"), outcomes, metrics, r["planned_per_arm"])
    last, card = r["days"][-1], got.scorecards["B"]
    assert list(got.counts.values()) == last["users"]
    assert card["buy"].value_b == last["buyers"][1] / last["users"][1]
    assert card["error"].value_a == last["errors"][0] / last["users"][0]
    assert card["buy"].p_value == pytest.approx(last["p"][0])


def test_simulated_rates_match_what_was_asked_for():
    last = simulate(Scenario([Arm("B", 0.2, 0.4)], mde=0.1, users_per_day=8_000))["days"][-1]
    n, x, bad = last["users"], last["buyers"], last["errors"]
    for got, total, want in (
        (x[0], n[0], 0.10),
        (x[1], n[1], 0.12),
        (bad[0], n[0], 0.05),
        (bad[1], n[1], 0.07),
    ):
        assert abs(got / total - want) < 4 * (want / total) ** 0.5


def test_traffic_share_follows_the_stages():
    shares = [d["share"] for d in simulate(Scenario(mde=0.2))["days"]]
    assert shares[:8] == [500] * 3 + [2_500] * 3 + [5_000] * 2


def test_early_stop_needs_no_more_time_than_the_plan():
    s = Scenario([Arm("B", 0.2)], seed=2)
    planned, early = simulate(s), simulate(replace(s, decide_by="msprt"))
    assert planned["days"] == early["days"]
    assert early["decision"]["result"] == planned["decision"]["result"] == "ship"
    assert early["decision"]["day"] < planned["decision"]["day"]


def test_full_layer_is_refused():
    with pytest.raises(ValueError, match="6000 free"):
        simulate(Scenario(layer="checkout"))


def test_binomial_draw():
    n = 20_000
    mean = sum(binomial8((i + 0.5) / n, 0.42) for i in range(n)) / n
    assert mean == pytest.approx(8 * 0.42, abs=0.01)


@pytest.mark.parametrize(
    "kw",
    [{"arms": []}, {"base": 0.5}, {"arms": [Arm("B", 0.9)]}, {"decide_by": "vibes"}, {"lost": 1}],
)
def test_bad_scenarios(kw):
    with pytest.raises(ValueError):
        Scenario(**kw)


def test_command_line(capsys):
    main(["--lift", "0", "--harm", "2", "--seed", "3"])
    assert "rolled back: guardrail harmed by B" in capsys.readouterr().out
