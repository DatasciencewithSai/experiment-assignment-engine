"""Check hash functions and design choices for assignment. Writes sims/results.json.

Every check knows the right answer: a fair splitter fails a test at level 1% about 1% of the time.
IDs and salts are sequential on purpose (user-0000001, exp-1), as real ones often are.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

import mmh3
import numpy as np
from scipy import stats

from assignment import Engine, Experiment, equal_split

ALPHA = 0.01
USERS = 20_000
N_EXP = 1_000
N_PAIR = 1_000
N_FIVE = 300
IDS = [f"user-{i:07d}" for i in range(USERS)]
ID_BYTES = np.frombuffer("".join(IDS).encode(), np.uint8).reshape(USERS, -1)


def fnv(parts: list[bytes | None]) -> np.ndarray:
    """FNV-1a for all users at once. None in parts stands for the user id."""
    h = np.full(USERS, 0x811C9DC5, np.uint32)
    for part in parts:
        cols = ID_BYTES.T if part is None else ([np.uint8(b)] for b in part)
        for col in cols:
            h = (h ^ np.asarray(col, np.uint32)) * np.uint32(0x01000193)
    return h


def digest60(fn, salt: str) -> np.ndarray:
    return np.fromiter(
        (int(fn(f"{salt}:{u}".encode()).hexdigest()[:15], 16) for u in IDS), np.int64, USERS
    )


METHODS = {
    "sha256": lambda s: digest60(hashlib.sha256, s) % 10_000,
    "sha512": lambda s: digest60(hashlib.sha512, s) % 10_000,
    "md5": lambda s: digest60(hashlib.md5, s) % 10_000,
    "murmur3": lambda s: (
        np.fromiter((mmh3.hash(f"{s}:{u}", signed=False) for u in IDS), np.int64, USERS) % 10_000
    ),
    # FNV-1a with the salt first, 10,000 buckets
    "fnv1a_salt_first": lambda s: fnv([f"{s}:".encode(), None]) % 10_000,
    # User id first, then salt, 1,000 buckets: the order and range of GrowthBook's hash version 1
    "fnv1a_salt_last": lambda s: (fnv([None, s.encode()]) % 1_000) * 10,
}


def arms(method: str, salt: str) -> np.ndarray:
    return METHODS[method](salt) >= 5_000


def one_experiment(method: str, i: int) -> tuple[float, float]:
    b = METHODS[method](f"exp-{i}")
    srm = stats.chisquare(np.bincount(b >= 5_000, minlength=2)).pvalue
    uniform = stats.chisquare(np.bincount(b // 100, minlength=100)).pvalue
    return float(srm), float(uniform)


def one_pair(method: str, i: int) -> float:
    """Two experiments with neighbouring names: are their arms independent?"""
    cell = arms(method, f"exp-{2 * i}") * 2 + arms(method, f"exp-{2 * i + 1}")
    return float(stats.chi2_contingency(np.bincount(cell, minlength=4).reshape(2, 2), False).pvalue)


def one_five(method: str, i: int) -> float:
    """Five experiments at once: are all 32 arm combinations equally common?"""
    cell = np.zeros(USERS, int)
    for j in range(5):
        cell = cell * 2 + arms(method, f"exp-{5 * i + j}")
    return float(stats.chisquare(np.bincount(cell, minlength=32)).pvalue)


def rate(p: list[float]) -> dict:
    p = np.asarray(p)
    k = int((p < ALPHA).sum())
    ci = stats.binomtest(k, len(p)).proportion_ci(0.99)
    return {"failed": k, "runs": len(p), "rate": k / len(p), "ci99": [ci.low, ci.high]}


def compare_hashes(pool) -> dict:
    out = {}
    for m in METHODS:
        exps = list(pool.map(one_experiment, repeat(m), range(N_EXP), chunksize=20))
        out[m] = {
            "srm": rate([e[0] for e in exps]),
            "uniform": rate([e[1] for e in exps]),
            "pairs": rate(list(pool.map(one_pair, repeat(m), range(N_PAIR), chunksize=20))),
            "five_way": rate(list(pool.map(one_five, repeat(m), range(N_FIVE), chunksize=10))),
        }
        print(m, {k: v["rate"] for k, v in out[m].items()}, file=sys.stderr)
    return out


def ramp_designs() -> dict:
    """Ramp 10% -> 50% of traffic. How many already-enrolled users change variant?"""
    engine = Engine()
    engine.add(Experiment("demo", "demo", equal_split(["control", "treatment"])))
    engine.ramp("demo", 1_000)
    before = {u: engine.assign("demo", u).variant for u in IDS}
    engine.ramp("demo", 5_000)
    after = {u: engine.assign("demo", u).variant for u in IDS}
    enrolled = [u for u in IDS if before[u]]
    # One shared hash: control takes the first half of the enrolled range, treatment the second.
    b = METHODS["sha256"]("exp.demo")
    b = b[b < 1_000]
    return {
        "two_hashes": {
            "enrolled": len(enrolled),
            "switched": sum(before[u] != after[u] for u in enrolled),
        },
        "one_hash": {"enrolled": len(b), "switched": int(((b >= 500) != (b >= 2_500)).sum())},
    }


def salt_reuse() -> dict:
    """Test 2 has no real effect, but test 1 left a lasting effect on its treatment users."""
    rng = np.random.default_rng(7)
    first = arms("sha256", "exp-first")
    out = {}
    for name in ("fresh_salt", "reused_salt"):
        p = []
        for i in range(1_000):
            second = first if name == "reused_salt" else arms("sha256", f"exp-second-{i}")
            y = rng.normal(size=USERS) + 0.05 * first
            p.append(stats.ttest_ind(y[second], y[~second]).pvalue)
        out[name] = {"false_positive_rate": float(np.mean(np.array(p) < 0.05)), "runs": 1_000}
    return out


def speed() -> dict:
    n = 200_000
    keys = [f"exp-1:user-{i:07d}" for i in range(n)]
    calls = {
        "sha256": lambda k: int(hashlib.sha256(k.encode()).hexdigest()[:15], 16) % 10_000,
        "md5": lambda k: int(hashlib.md5(k.encode()).hexdigest()[:15], 16) % 10_000,
        "murmur3 (C extension)": lambda k: mmh3.hash(k, signed=False) % 10_000,
    }
    out = {}
    for name, fn in calls.items():
        best = 9e9
        for _ in range(3):
            t = time.perf_counter()
            for k in keys:
                fn(k)
            best = min(best, time.perf_counter() - t)
        out[name] = round(best / n * 1e6, 2)
    return out


def big_five(i: int) -> float:
    """Same as one_five for SHA-256, at the one million sequential users Kohavi et al. used."""
    cell = np.zeros(1_000_000, int)
    for j in range(5):
        base = hashlib.sha256(f"exp-{5 * i + j}:".encode())
        for u in range(len(cell)):
            h = base.copy()
            h.update(b"user-%07d" % u)
            cell[u] = cell[u] * 2 + (int(h.hexdigest()[:15], 16) % 10_000 >= 5_000)
    return float(stats.chisquare(np.bincount(cell, minlength=32)).pvalue)


if __name__ == "__main__":
    speeds = speed()
    with ProcessPoolExecutor() as pool:
        hashes = compare_hashes(pool)
        big = list(pool.map(big_five, range(40)))
    result = {
        "setup": {"users": USERS, "alpha": ALPHA},
        "hashes": hashes,
        "sha256_five_way_1m_users": {
            **rate(big),
            "uniform_p": float(stats.kstest(big, "uniform").pvalue),
        },
        "ramp": ramp_designs(),
        "salt_reuse": salt_reuse(),
        "microseconds_per_hash_python": speeds,
    }
    here = Path(__file__).parent
    (here / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    (here.parent / "demo" / "results.js").write_text(f"window.RESULTS = {json.dumps(result)};\n")
    print(json.dumps(result, indent=1))
