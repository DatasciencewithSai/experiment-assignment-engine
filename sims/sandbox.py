"""Run the sandbox many times and score each method against the known truth.

Writes sims/sandbox.json and demo/sandbox_results.js. Takes about 20 minutes on two cores.
"""

from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

from scipy import stats

from assignment.sandbox import Arm, Scenario, simulate

RUNS = 400
SCENARIOS = {
    "no_effect": [Arm("B")],
    "lift_10": [Arm("B", 0.10)],
    "lift_20": [Arm("B", 0.20)],
    "bad_launch": [Arm("B", 0.0, 2.0)],
    "lost_logs": [Arm("B")],
    "three_no_effect": [Arm("B"), Arm("C"), Arm("D")],
    "three_one_winner": [Arm("B"), Arm("C", 0.10), Arm("D")],
}
METHODS = ("planned", "peek", "msprt", "cuped", "bayes")


def one(job: tuple[str, int]) -> dict:
    name, seed = job
    r = simulate(Scenario(SCENARIOS[name], seed=seed, lost=0.10 if name == "lost_logs" else 0.0))
    last = r["days"][-1]
    n, x = last["users"], last["buyers"]
    out = {"result": r["decision"]["result"], "winner": r["decision"]["winner"]}
    out["day"], out["share"] = r["decision"]["day"], last["share"]
    finished = r["decision"]["result"] not in ("rolled back", "invalid", "keep running")
    out["finished"] = finished
    for m in METHODS:
        got = [row[m] for row in r["methods"]]
        out[m] = {
            "any": any(g is not None and g["call"] != "no difference" for g in got),
            "days": [g["day"] for g in got if g is not None and g["call"] == "better"],
        }
    # The planned test without its correction for several treatments
    out["uncorrected"] = finished and min(last["p"]) <= 0.05
    out["lift_seen"] = [x[i] / n[i] / (x[0] / n[0]) - 1 for i in range(1, len(n))]
    return out


def share(flags: list[bool]) -> dict:
    ci = stats.binomtest(sum(flags), len(flags)).proportion_ci(0.95)
    return {"rate": sum(flags) / len(flags), "ci95": [round(float(c), 3) for c in ci]}


if __name__ == "__main__":
    out: dict = {"runs": RUNS}
    with ProcessPoolExecutor() as pool:
        for k, name in enumerate(SCENARIOS):
            jobs = [(name, 100_000 * (k + 1) + i) for i in range(RUNS)]
            rows = list(pool.map(one, jobs, chunksize=4))
            done = [r for r in rows if r["finished"]]
            out[name] = {
                "results": dict(Counter(r["result"] for r in rows)),
                "winners": dict(Counter(r["winner"] for r in rows if r["winner"])),
                "traffic_at_the_end": dict(Counter(r["share"] / 100 for r in rows)),
                "median_day": median(r["day"] for r in rows),
                "finished": len(done),
            }
            if done:
                out[name]["called_a_difference"] = {
                    m: share([r[m]["any"] for r in done]) for m in METHODS
                }
                out[name]["uncorrected"] = share([r["uncorrected"] for r in done])
                first = {m: [min(r[m]["days"]) for r in done if r[m]["days"]] for m in METHODS}
                out[name]["median_day_better"] = {
                    m: median(d) if d else None for m, d in first.items()
                }
            print(name, json.dumps(out[name]), flush=True)
    here = Path(__file__).parent
    (here / "sandbox.json").write_text(json.dumps(out, indent=2) + "\n")
    (here.parent / "demo" / "sandbox_results.js").write_text(
        f"window.SANDBOX_RESULTS = {json.dumps(out)};\n"
    )
