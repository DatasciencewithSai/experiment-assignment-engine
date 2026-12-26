"""One simulated paywall test from plan to decision. Run: python examples/end_to_end.py

Only 40% of users ever reach the paywall. The new one truly lifts purchases from 10% to 11.5%.
"""

from __future__ import annotations

import random

from abtest import sample_size_proportions

from assignment import Engine, Experiment, ExposureLog, equal_split
from assignment.analysis import MetricSpec, Readout, analyze

BASE, LIFT, REACH, ELSEWHERE, CANCEL = 0.10, 0.15, 0.40, 0.03, 0.02
DAY = 86_400.0
METRICS = [
    MetricSpec("purchase rate", "purchase", role="oec"),
    MetricSpec("cancel rate", "cancel", role="guardrail", higher_is_better=False),
]


def simulate(
    seed: int = 1, lift: float = LIFT, log_at: str = "exposure", lost: float = 0.0
) -> Readout:
    """log_at='assignment' logs everyone. `lost`: share of treatment exposures never logged."""
    rng = random.Random(seed)

    # 1. Plan
    per_arm = sample_size_proportions(BASE, LIFT, relative=True)
    users = [f"user-{seed}-{i}" for i in range(round(2 * per_arm / REACH * 1.05))]

    # 2. Assign
    engine = Engine()
    exp = engine.add(
        Experiment(f"paywall_{seed}", "paywall", equal_split(["control", "treatment"]))
    )
    engine.ramp(exp.key, 10_000)

    # 3. Expose, 4. collect outcomes
    log, exposed, outcomes = ExposureLog(), [], []
    for user in users:
        decision = engine.assign(exp.key, user)
        treated = decision.variant == "treatment"
        arrives = rng.random() * 14 * DAY
        reaches = rng.random() < REACH
        dropped = treated and rng.random() < lost
        if (reaches or log_at == "assignment") and not dropped:
            exposed.append((decision, arrives))
        rate = BASE * (1 + lift * treated) if reaches else ELSEWHERE
        if rng.random() < rate:
            outcomes.append((user, "purchase", arrives + DAY, 1.0))
        if rng.random() < CANCEL:
            outcomes.append((user, "cancel", arrives + 2 * DAY, 1.0))
    log.log_many(exposed)

    # 5. Analyze and decide
    return analyze(
        exp, log.read(exp.key), outcomes, METRICS, per_arm, window=7 * DAY, as_of=21 * DAY
    )


if __name__ == "__main__":
    result = simulate()
    print(f"Planned: {result.planned_per_arm:,} exposed users per arm")
    print("Analyzed:", ", ".join(f"{k} {v:,}" for k, v in result.counts.items()))
    print(result.scorecards["treatment"].to_markdown())
