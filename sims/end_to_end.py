"""Run the whole pipeline many times against a known truth. Writes sims/end_to_end.json."""

from __future__ import annotations

import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from scipy import stats

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "examples"))
from end_to_end import simulate  # noqa: E402

RUNS = 400
SCENARIOS = {
    "no_effect": {"lift": 0.0},
    "real_effect": {},
    "real_effect_logged_at_assignment": {"log_at": "assignment"},
    "no_effect_10pct_treatment_logs_lost": {"lift": 0.0, "lost": 0.10},
}


def one(job: tuple[str, int]) -> tuple[str, bool]:
    name, seed = job
    r = simulate(seed=seed, **SCENARIOS[name])
    return r.decision, r.scorecards["treatment"]["purchase rate"].p_value < 0.05


if __name__ == "__main__":
    out = {"runs": RUNS}
    with ProcessPoolExecutor() as pool:
        for k, name in enumerate(SCENARIOS):
            jobs = [(name, 10_000 * k + i) for i in range(RUNS)]
            rows = list(pool.map(one, jobs, chunksize=5))
            hits = sum(sig for _, sig in rows)
            ci = stats.binomtest(hits, RUNS).proportion_ci(0.95)
            out[name] = {
                "decisions": dict(Counter(d for d, _ in rows)),
                "purchase_significant": hits / RUNS,
                "ci95": [round(ci.low, 3), round(ci.high, 3)],
            }
            print(name, out[name], flush=True)
    (HERE / "end_to_end.json").write_text(json.dumps(out, indent=2) + "\n")
    demo = HERE.parent / "demo" / "end_to_end.js"
    demo.write_text(f"window.END_TO_END = {json.dumps(out)};\n")
