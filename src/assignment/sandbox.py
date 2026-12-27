"""A whole experimentation platform with simulated users, so every step can be tried safely.

You choose the true effect. Simulated users then go through the real engine and control plane, and
several analysis methods read the same data, so you can see which ones find the truth.

Simplifications: each user visits once, on one day, and the outcome is known that day.
Every random draw comes from SHA-256, so Python and demo/sandbox.js produce the same run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from dataclasses import dataclass, field

from abtest import (
    beta_binomial_test,
    cuped,
    msprt_proportions,
    sample_size_proportions,
    two_proportion_ztest,
)

from .control import ControlPlane, RolloutPlan, Snapshot
from .engine import Engine, Experiment, equal_split
from .exposure import ExposureLog

MIN_EVENTS = 20
PRE_PERIODS = 8


@dataclass(frozen=True)
class Arm:
    name: str
    lift: float = 0.0  # true relative change in purchases
    harm: float = 0.0  # true relative change in errors


@dataclass(frozen=True)
class Scenario:
    arms: list[Arm] = field(default_factory=lambda: [Arm("B", 0.10)])  # treatments only
    base: float = 0.10  # purchase rate in control
    guardrail_base: float = 0.05  # error rate in control
    mde: float = 0.10  # smallest relative lift the test is sized for
    users_per_day: int = 4_000
    stages: tuple[tuple[int, int], ...] = ((500, 3), (2_500, 3), (5_000, 2), (10_000, 1))
    decide_by: str = "planned"  # planned | msprt
    lost: float = 0.0  # share of treatment users whose logs go missing
    layer: str = "paywall"
    alpha: float = 0.05
    seed: int = 1
    max_days: int = 120

    def __post_init__(self) -> None:
        if not 1 <= len(self.arms) <= 3:
            raise ValueError("use one to three treatments")
        if not 0.01 <= self.base <= 0.15 or not 0 < self.guardrail_base <= 0.2:
            raise ValueError("base must be 0.01 to 0.15, guardrail_base up to 0.2")
        if any(not -0.5 <= a.lift <= 0.5 or not -1 <= a.harm <= 4 for a in self.arms):
            raise ValueError("lift must be within 50%, harm between -100% and +400%")
        if not 0 < self.mde <= 0.5 or not 0 <= self.lost < 1 or self.users_per_day < 1:
            raise ValueError("bad mde, lost or users_per_day")
        if self.decide_by not in ("planned", "msprt"):
            raise ValueError("decide_by must be 'planned' or 'msprt'")


def draws(seed: int, unit: str) -> tuple[float, ...]:
    """Five uniform numbers in [0, 1) that belong to this user."""
    digest = hashlib.sha256(f"sim.{seed}:{unit}".encode()).digest()
    return tuple(w / 4_294_967_296 for w in struct.unpack(">5I", digest[:20]))


def binomial8(u: float, p: float) -> int:
    """Binomial(8, p) by inverting its CDF."""
    q = 1 - p
    term = 1.0
    for _ in range(PRE_PERIODS):
        term *= q
    total, k = term, 0
    while u >= total and k < PRE_PERIODS:
        k += 1
        term = term * (PRE_PERIODS - k + 1) / k * (p / q)
        total += term
    return k


def registry() -> ControlPlane:
    """A platform that already has another test running, in the checkout layer."""
    engine = Engine()
    engine.add(Experiment("checkout_copy", "checkout", equal_split(["control", "short"])))
    engine.ramp("checkout_copy", 4_000)
    return ControlPlane(engine)


def call(p: float, alpha: float, effect: float) -> str:
    return "no difference" if p > alpha or effect == 0 else "better" if effect > 0 else "worse"


def simulate(s: Scenario, log: ExposureLog | None = None, outcomes: list | None = None) -> dict:
    """Run one experiment. Pass `log` and `outcomes` to also keep the raw events."""
    names = ["control"] + [a.name for a in s.arms]
    k = len(s.arms)
    level = s.alpha / k  # Bonferroni across treatments
    planned = sample_size_proportions(s.base, s.mde, alpha=level, relative=True)

    platform = registry()
    plan = RolloutPlan([list(st) for st in s.stages], s.guardrail_base, s.alpha)
    platform.create(Experiment("sandbox", s.layer, equal_split(names)), plan, at=1)
    platform.start("sandbox", at=1)

    n, x, bad = ([0] * (k + 1) for _ in range(3))
    pre: list[list[int]] = [[] for _ in names]  # purchases before the test, per user
    buys: list[list[int]] = [[] for _ in names]
    sequential = [1.0] * k
    days: list[dict] = []
    decision: dict | None = None
    peek: list[dict | None] = [None] * k
    msprt: list[dict | None] = [None] * k
    fixed: list[dict] | None = None
    user = 0

    for day in range(1, s.max_days + 1):
        share = platform.engine.experiments["sandbox"].traffic
        for _ in range(s.users_per_day):
            unit = f"{s.seed}-{user}"
            user += 1
            d = platform.engine.assign("sandbox", unit)
            if d.variant is None:
                continue
            arm = names.index(d.variant)
            u_type, u_buy, u_bad, u_pre, u_lost = draws(s.seed, unit)
            if arm and u_lost < s.lost:
                continue
            # A fifth of users buy often. That makes past purchases useful to CUPED.
            habit = s.base * (4.2 if u_type < 0.2 else 0.2)
            lift = s.arms[arm - 1].lift if arm else 0.0
            harm = s.arms[arm - 1].harm if arm else 0.0
            bought = int(u_buy < habit * (1 + lift))
            broke = int(u_bad < s.guardrail_base * (1 + harm))
            n[arm] += 1
            x[arm] += bought
            bad[arm] += broke
            buys[arm].append(bought)
            pre[arm].append(binomial8(u_pre, habit))
            if log is not None:
                log.log(d, day)
            if outcomes is not None:
                outcomes += [(unit, "buy", day, 1.0)] * bought + [(unit, "error", day, 1.0)] * broke

        # What the ordinary test and the sequential test say today
        p_today = [1.0] * k
        for i in range(k):
            if min(n[0], n[i + 1]) == 0 or x[0] + x[i + 1] < MIN_EVENTS:
                continue
            z = two_proportion_ztest(x[0], n[0], x[i + 1], n[i + 1], pooled=False)
            p_today[i] = float(z.p_value)
            sequential[i] = msprt_proportions(
                x[0], n[0], x[i + 1], n[i + 1], level, s.mde * s.base, previous_p=sequential[i]
            ).always_valid_p
            if peek[i] is None and p_today[i] <= s.alpha:
                peek[i] = {"day": day, "call": call(p_today[i], s.alpha, z.effect)}
            if msprt[i] is None and sequential[i] <= level:
                msprt[i] = {"day": day, "call": call(sequential[i], level, z.effect)}

        review = platform.review("sandbox", Snapshot(list(n), list(bad)), at=day)
        days.append(
            {
                "day": day,
                "share": share,
                "users": list(n),
                "buyers": list(x),
                "errors": list(bad),
                "p": p_today,
                "always_valid_p": list(sequential),
                "srm_p": review.srm_p,
                "harm_p": list(review.harm_p),
            }
        )
        if review.action == "rollback":
            if decision is None:
                invalid = review.reason == "sample ratio mismatch"
                decision = {
                    "result": "invalid" if invalid else "rolled back",
                    "winner": None,
                    "day": day,
                }
            break

        reached = min(n) >= planned
        if reached:
            fixed = [
                {"day": day, "call": call(p, level, x[i + 1] / n[i + 1] - x[0] / n[0]), "p": p}
                for i, p in enumerate(p_today)
            ]
        if decision is None and (reached or s.decide_by == "msprt"):
            calls = [m["call"] if m else "" for m in (fixed if s.decide_by == "planned" else msprt)]
            better = [i for i, c in enumerate(calls) if c == "better"]
            if better:
                best = max(better, key=lambda i: x[i + 1] / n[i + 1])
                decision = {"result": "ship", "winner": names[best + 1], "day": day}
            elif all(c == "worse" for c in calls):
                decision = {"result": "don't ship", "winner": None, "day": day}
            elif reached:
                decision = {"result": "inconclusive", "winner": None, "day": day}
        if reached:
            break

    if decision is None:
        decision = {"result": "keep running", "winner": None, "day": days[-1]["day"]}
    elif decision["result"] == "ship":
        if platform.engine.experiments["sandbox"].status == "running":
            platform.launch("sandbox", decision["winner"], at=decision["day"])
    elif decision["result"] in ("don't ship", "inconclusive"):
        if platform.engine.experiments["sandbox"].status == "running":
            platform.stop("sandbox", decision["result"], at=decision["day"])

    methods = []
    for i, arm in enumerate(s.arms):
        row = {"arm": arm.name, "truth": call(0, 1, arm.lift), "peek": peek[i], "msprt": msprt[i]}
        row["planned"] = fixed[i] if fixed else None
        row["cuped"] = row["bayes"] = None
        if fixed:
            c = cuped(buys[0], pre[0], buys[i + 1], pre[i + 1], alpha=level)
            row["cuped"] = {
                "day": days[-1]["day"],
                "p": c.p_value,
                "call": call(c.p_value, level, c.effect),
                "variance_reduction": c.variance_reduction,
            }
            chance = beta_binomial_test(x[0], n[0], x[i + 1], n[i + 1]).prob_b_beats_a
            sure = 1 - level / 2
            verdict = "better" if chance > sure else "worse" if chance < 1 - sure else ""
            row["bayes"] = {
                "day": days[-1]["day"],
                "chance_better": chance,
                "call": verdict or "no difference",
            }
        methods.append(row)
    history = [h for h in platform.history if h["at"] <= decision["day"]]
    return {
        "planned_per_arm": planned,
        "days": days,
        "decision": decision,
        "methods": methods,
        "history": [{k: h[k] for k in ("at", "action", "detail")} for h in history],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sandbox", description=__doc__.split("\n")[0])
    parser.add_argument("--lift", type=float, nargs="+", default=[0.10], help="one per treatment")
    parser.add_argument(
        "--harm", type=float, nargs="+", default=[], help="extra errors, same order"
    )
    parser.add_argument("--decide-by", choices=["planned", "msprt"], default="planned")
    parser.add_argument("--lost", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    if len(args.lift) > 3 or len(args.harm) > len(args.lift):
        parser.error("use one to three lifts, and no more harms than lifts")
    harm = args.harm + [0.0] * (len(args.lift) - len(args.harm))
    arms = [Arm("BCD"[i], *pair) for i, pair in enumerate(zip(args.lift, harm, strict=True))]
    r = simulate(Scenario(arms, decide_by=args.decide_by, lost=args.lost, seed=args.seed))
    for h in r["history"]:
        print(f"day {h['at']:>3}  {h['action']}: {h['detail']}")
    print(json.dumps({"decision": r["decision"], "methods": r["methods"]}, indent=2))


if __name__ == "__main__":
    main()
