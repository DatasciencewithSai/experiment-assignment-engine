"""From exposures and outcome events to a ship decision, using the `abtest` scorecard.

Needs the analysis extra: pip install -e ".[analysis]"
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from abtest.scorecard import Metric, ScorecardResult, scorecard

from .engine import Experiment
from .exposure import Exposures

Outcome = tuple[str, str, float, float]  # unit id, event name, time, value


@dataclass(frozen=True)
class MetricSpec:
    """How to turn outcome events into one number per user."""

    name: str
    event: str
    kind: str = "proportion"  # proportion: did it happen | mean: sum of the values
    role: str = "secondary"  # oec | guardrail | secondary
    higher_is_better: bool = True
    margin: float | None = None
    covariate: Mapping[str, float] | None = None  # pre-experiment value per user, turns on CUPED

    def __post_init__(self) -> None:
        if self.kind not in ("proportion", "mean"):
            raise ValueError("kind must be 'proportion' or 'mean'")
        if self.covariate is not None and self.kind != "mean":
            raise ValueError("a covariate needs kind='mean'")


@dataclass(frozen=True)
class Readout:
    decision: str  # keep running | invalid | ship | don't ship | inconclusive
    counts: dict[str, int]  # analyzed users per variant
    planned_per_arm: int
    excluded: dict[str, int]  # reason -> users
    scorecards: dict[str, ScorecardResult]  # one per treatment, each against control


def analyze(
    exp: Experiment,
    exposures: Exposures,
    outcomes: Iterable[Outcome],
    metrics: list[MetricSpec],
    planned_per_arm: int,
    alpha: float = 0.05,
    window: float | None = None,
    as_of: float | None = None,
) -> Readout:
    """Read an experiment.

    Only outcomes at or after a user's first exposure count. With `window`, each user gets the same
    length of time after exposure, and users whose window is still open at `as_of` are left out.

    The scorecard tests are fixed-horizon, so there is no ship decision until every arm reaches
    `planned_per_arm`. A sample ratio mismatch is reported at any time.
    """
    if planned_per_arm < 2:
        raise ValueError("planned_per_arm must be at least 2")
    if window is not None and (window <= 0 or as_of is None):
        raise ValueError("window must be positive and needs as_of")
    names = list(exp.variants)
    excluded: dict[str, int] = defaultdict(int)
    for reason in exposures.excluded.values():
        excluded[reason] += 1

    units = exposures.first
    if window is not None:
        units = {u: (v, ts) for u, (v, ts) in units.items() if ts + window <= as_of}
        if len(units) < len(exposures.first):
            excluded["window still open"] = len(exposures.first) - len(units)
    arms: dict[str, list[str]] = {name: [] for name in names}
    for unit, (variant, _) in units.items():
        arms[variant].append(unit)
    counts = {name: len(arms[name]) for name in names}
    if min(counts.values()) < 2:
        return Readout("keep running", counts, planned_per_arm, dict(excluded), {})

    totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    seen: dict[str, set[str]] = defaultdict(set)
    for unit, event, ts, value in outcomes:
        if unit not in units:
            continue
        start = units[unit][1]
        if ts >= start and (window is None or ts < start + window):
            totals[event][unit] += value
            seen[event].add(unit)

    def build(spec: MetricSpec, treatment: str) -> Metric:
        a, b = arms[names[0]], arms[treatment]
        common = dict(role=spec.role, higher_is_better=spec.higher_is_better, margin=spec.margin)
        if spec.kind == "proportion":
            hit = seen[spec.event]
            return Metric.proportion(
                spec.name,
                sum(u in hit for u in a),
                len(a),
                sum(u in hit for u in b),
                len(b),
                **common,
            )
        value = totals[spec.event]
        if spec.covariate is not None:
            common["covariate_a"] = [spec.covariate.get(u, 0.0) for u in a]
            common["covariate_b"] = [spec.covariate.get(u, 0.0) for u in b]
        return Metric.mean(
            spec.name, [value.get(u, 0.0) for u in a], [value.get(u, 0.0) for u in b], **common
        )

    treatments = names[1:]
    cards = {
        t: scorecard(
            [build(m, t) for m in metrics],
            alpha=alpha / len(treatments),  # Bonferroni across treatment arms
            sample_counts=[counts[n] for n in names],
            expected_ratios=[exp.variants[n] for n in names],
        )
        for t in treatments
    }
    decisions = {c.decision for c in cards.values()}
    if "invalid" in decisions:
        decision = "invalid"
    elif min(counts.values()) < planned_per_arm:
        decision = "keep running"
    else:
        # With several treatments: ship if any qualifies. See each scorecard for which one.
        decision = next(d for d in ("ship", "inconclusive", "don't ship") if d in decisions)
    return Readout(decision, counts, planned_per_arm, dict(excluded), cards)
