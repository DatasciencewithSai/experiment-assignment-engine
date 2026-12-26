"""Daily health check for a rollout: is the split intact, and is a variant doing harm?

The guardrail uses an always-valid test (mSPRT) because it is checked every day.
"""

from __future__ import annotations

from abtest.diagnostics import srm_test
from abtest.sequential import msprt_proportions

from .control import Record, Snapshot

MIN_USERS = 50  # below this the split check means little
MIN_EVENTS = 20  # the sequential test relies on a normal approximation


def check(variants: dict[str, int], rec: Record, snap: Snapshot) -> tuple[float, list[float], str]:
    """Returns the split p-value, updated harm p-values, and the problem ("" if none)."""
    names, weights = list(variants), list(variants.values())
    users, bad = snap.users, snap.guardrail
    if len(users) != len(names) or len(bad) != len(names):
        raise ValueError("the snapshot needs one entry per variant")
    srm = srm_test(users, weights) if sum(users) >= MIN_USERS else None
    if srm and srm.srm_detected:
        return srm.p_value, rec.harm_p, "sample ratio mismatch"
    alpha = rec.plan.alpha / (len(users) - 1)
    harm = list(rec.harm_p)
    problem = ""
    for i in range(1, len(users)):
        if min(users[0], users[i]) == 0 or bad[0] + bad[i] < MIN_EVENTS:
            continue
        if bad[i] / users[i] > bad[0] / users[0]:
            tau = 0.5 * rec.plan.guardrail_base
            result = msprt_proportions(
                bad[0], users[0], bad[i], users[i], alpha, tau, previous_p=harm[i - 1]
            )
            harm[i - 1] = result.always_valid_p
        if harm[i - 1] <= alpha:
            problem = problem or f"guardrail harmed by {names[i]}"
    return (srm.p_value if srm else 1.0), harm, problem
