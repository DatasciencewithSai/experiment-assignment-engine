import pytest

from assignment import (
    ControlPlane,
    Engine,
    Experiment,
    ExposureLog,
    RolloutPlan,
    Snapshot,
    equal_split,
)

AB = equal_split(["control", "b"])
HEALTHY = Snapshot([1_000, 1_000], [50, 50])


def plan(stages=((500, 2), (5_000, 1), (10_000, 1))):
    return RolloutPlan([list(s) for s in stages], guardrail_base=0.05)


def platform(path=None, variants=AB):
    p = ControlPlane(path=path)
    p.create(Experiment("a", "main", variants), plan())
    p.start("a")
    return p


def test_healthy_rollout_climbs_only_after_enough_days():
    p = platform()
    actions = [p.review("a", HEALTHY, at=d).action for d in range(1, 6)]
    assert actions == ["hold", "advance", "advance", "hold", "hold"]
    assert p.engine.experiments["a"].traffic == 10_000


def test_harm_rolls_back_and_everyone_gets_the_default():
    p = platform()
    r = p.review("a", Snapshot([1_000, 1_000], [50, 150]))
    assert (r.action, r.reason) == ("rollback", "guardrail harmed by b")
    assert p.engine.assign("a", "u").variant is None
    assert p.engine.free("main") == 10_000
    with pytest.raises(ValueError, match="only a running"):
        p.review("a", HEALTHY)
    with pytest.raises(ValueError, match="only a draft"):
        p.start("a")


def test_fewer_errors_is_not_harm():
    assert platform().review("a", Snapshot([1_000, 1_000], [150, 50])).action == "hold"


def test_broken_split_rolls_back_before_the_guardrail_is_read():
    r = platform().review("a", Snapshot([1_000, 800], [50, 200]))
    assert (r.action, r.reason) == ("rollback", "sample ratio mismatch")


def test_harm_in_any_arm_of_a_three_way_test():
    p = platform(variants=equal_split(["control", "b", "c"]))
    r = p.review("a", Snapshot([1_000, 1_000, 1_000], [50, 50, 150]))
    assert r.reason == "guardrail harmed by c"


def test_too_little_data_holds():
    assert platform().review("a", Snapshot([4, 4], [0, 4])).action == "hold"
    assert platform().review("a", Snapshot([0, 0], [0, 0])).action == "hold"


def test_cannot_start_without_room_in_the_layer():
    p = platform()
    for _ in range(3):
        p.review("a", HEALTHY)
    p.create(Experiment("b", "main", AB), plan())
    with pytest.raises(ValueError, match="0 free"):
        p.start("b")
    p.rollback("a", "manual")
    p.start("b")
    assert p.engine.assign("b", "u").reason in ("assigned", "not_in_traffic")


def test_launch_gives_everyone_the_winner_and_keeps_the_log_clean():
    p, log = platform(), ExposureLog()
    p.launch("a", "b")
    got = [p.engine.assign("a", f"u{i}") for i in range(200)]
    assert {(d.variant, d.reason, d.in_analysis) for d in got} == {("b", "launched", False)}
    assert log.log_many([(d, 1.0) for d in got]) == 0
    assert p.engine.free("main") == 10_000
    with pytest.raises(ValueError):
        p.launch("a", "b")


def test_launch_respects_targeting_and_holdout():
    e = Engine(holdout=5_000)
    rule = [{"attribute": "country", "op": "eq", "value": "US"}]
    e.add(Experiment("a", "main", AB, targeting=rule))
    e.ramp("a", 100)
    e.launch("a", "b")
    assert e.assign("a", "u").reason == "not_targeted"
    seen = {e.assign("a", f"u{i}", {"country": "US"}).reason for i in range(100)}
    assert seen == {"launched", "holdout"}


def test_registry_survives_a_restart(tmp_path):
    path = tmp_path / "registry.json"
    p = platform(path)
    p.review("a", HEALTHY)
    p.review("a", HEALTHY)
    again = ControlPlane(path=path)
    assert again.history == p.history
    assert again.records == p.records
    assert again.engine.to_dict() == p.engine.to_dict()
    assert again.review("a", HEALTHY).action == "advance"
    again.launch("a", "b")
    assert ControlPlane(path=path).engine.assign("a", "u").variant == "b"


def test_a_held_day_is_saved_too(tmp_path):
    path = tmp_path / "registry.json"
    platform(path).review("a", HEALTHY)
    assert ControlPlane(path=path).records["a"].days_in_stage == 1


@pytest.mark.parametrize(
    "stages", [[], [[0, 1]], [[500, 0]], [[500, 1], [400, 1]], [[500, 1], [10_001, 1]]]
)
def test_bad_stages(stages):
    with pytest.raises(ValueError):
        RolloutPlan(stages, 0.05)


def test_create_needs_a_clean_draft():
    with pytest.raises(ValueError, match="draft"):
        ControlPlane().create(Experiment("a", "m", AB, status="running", slots=[[0, 5]]), plan())
    with pytest.raises(ValueError, match="winner"):
        Experiment("a", "m", AB, status="launched")
