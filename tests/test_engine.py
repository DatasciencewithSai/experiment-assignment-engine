import json
from collections import Counter
from itertools import product
from pathlib import Path

import pytest

from assignment import Engine, Experiment, equal_split, srm_p_value

AB = equal_split(["control", "treatment"])
USERS = [f"user-{i}" for i in range(20_000)]


def engine(traffic=10_000, **kw):
    e = Engine()
    e.add(Experiment("a", "main", AB, **kw))
    e.ramp("a", traffic)
    return e


def test_same_user_same_answer_after_reload():
    e = engine(5_000)
    again = Engine.from_dict(json.loads(json.dumps(e.to_dict())))
    assert all(e.assign("a", u) == again.assign("a", u) for u in USERS[:2_000])


def test_split_and_traffic_match_config():
    e = engine(5_000)
    counts = Counter(e.assign("a", u).variant for u in USERS)
    assert srm_p_value([counts["control"], counts["treatment"]], [1, 1]) > 0.001
    assert srm_p_value([counts[None], len(USERS) - counts[None]], [1, 1]) > 0.001


def test_ramp_never_moves_an_enrolled_user():
    e = engine(1_000)
    before = {u: e.assign("a", u).variant for u in USERS}
    for step in (2_500, 5_000, 10_000):
        e.ramp("a", step)
        after = {u: e.assign("a", u).variant for u in USERS}
        assert all(after[u] == v for u, v in before.items() if v)
        before = after
    assert None not in before.values()


def test_same_layer_is_mutually_exclusive():
    e = engine(5_000)
    e.add(Experiment("b", "main", AB))
    e.ramp("b", 5_000)
    for u in USERS[:5_000]:
        assert (e.assign("a", u).variant is None) != (e.assign("b", u).variant is None)
    e.add(Experiment("c", "main", AB))
    with pytest.raises(ValueError, match="0 free buckets"):
        e.ramp("c", 1)


def test_different_layers_overlap_independently():
    e = engine()
    e.add(Experiment("b", "other", AB))
    e.ramp("b", 10_000)
    counts = Counter((e.assign("a", u).variant, e.assign("b", u).variant) for u in USERS)
    cells = [counts[c] for c in product(AB, AB)]
    assert srm_p_value(cells, [1] * 4) > 0.001


def test_stopping_frees_traffic_and_cannot_restart():
    e = engine()
    e.stop("a")
    assert e.assign("a", "u").reason == "not_running"
    e.add(Experiment("b", "main", AB))
    e.ramp("b", 10_000)
    with pytest.raises(ValueError, match="cannot restart"):
        e.ramp("a", 10_000)


def test_override_targeting_and_holdout():
    e = Engine(holdout=1_000)
    rule = [{"attribute": "country", "op": "in", "value": ["US"]}]
    e.add(Experiment("a", "main", AB, targeting=rule, overrides={"qa": "treatment"}))
    e.ramp("a", 10_000)
    qa = e.assign("a", "qa")
    assert (qa.variant, qa.in_analysis) == ("treatment", False)
    assert e.assign("a", "u").reason == "not_targeted"
    assert e.assign("a", "u", {"country": "FR"}).reason == "not_targeted"
    held = sum(e.assign("a", u, {"country": "US"}).reason == "holdout" for u in USERS)
    assert srm_p_value([held, len(USERS) - held], [1, 9]) > 0.001


def test_holdout_is_the_same_users_for_every_experiment():
    e = Engine(holdout=1_000)
    for key, layer in (("a", "x"), ("b", "y")):
        e.add(Experiment(key, layer, AB))
        e.ramp(key, 10_000)
    for u in USERS[:3_000]:
        assert (e.assign("a", u).reason == "holdout") == (e.assign("b", u).reason == "holdout")


def test_traffic_cannot_shrink():
    with pytest.raises(ValueError, match="only grow"):
        engine(5_000).ramp("a", 1_000)


def test_reused_salt_is_rejected():
    e = engine()
    with pytest.raises(ValueError, match="already used"):
        e.add(Experiment("b", "other", AB, salt="exp.a"))


@pytest.mark.parametrize(
    "kw",
    [
        {"variants": {"control": 10_000}},
        {"variants": {"control": 5_000, "treatment": 4_000}},
        {"variants": {"control": 0, "treatment": 10_000}},
        {"key": "a:b"},
        {"slots": [[5, 5]]},
        {"slots": [[0, 10_001]]},
        {"targeting": [{"attribute": "x", "op": "regex", "value": 1}]},
        {"overrides": {"qa": "nope"}},
        {"status": "paused"},
    ],
)
def test_bad_config(kw):
    with pytest.raises(ValueError):
        Experiment(**{"key": "a", "layer": "main", "variants": AB, **kw})


def test_overlapping_slots_in_loaded_config_are_rejected():
    exps = [
        {"key": k, "layer": "l", "variants": AB, "slots": s, "status": "running"}
        for k, s in (("a", [[0, 6_000]]), ("b", [[5_999, 7_000]]))
    ]
    with pytest.raises(ValueError, match="share traffic"):
        Engine.from_dict({"experiments": exps})


def test_equal_split_uses_every_bucket():
    assert equal_split(["a", "b", "c"]) == {"a": 3_334, "b": 3_333, "c": 3_333}


def test_example_config_loads():
    path = Path(__file__).parents[1] / "examples" / "config.json"
    assert len(Engine.load(path).experiments) == 3
