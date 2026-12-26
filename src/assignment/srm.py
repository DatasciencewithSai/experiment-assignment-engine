"""Sample ratio mismatch: do the observed group sizes match the planned split?"""

from __future__ import annotations

import math


def srm_p_value(counts: list[int], weights: list[int]) -> float:
    """Chi-square goodness-of-fit p-value. Below 0.001 is a common alarm level."""
    if len(counts) != len(weights) or len(counts) < 2:
        raise ValueError("counts and weights need the same length, two or more")
    if any(c < 0 for c in counts) or any(w <= 0 for w in weights) or sum(counts) == 0:
        raise ValueError("counts must be >= 0 with a positive total, and weights > 0")
    n, total = sum(counts), sum(weights)
    expected = [n * w / total for w in weights]
    stat = sum((c - e) ** 2 / e for c, e in zip(counts, expected, strict=True))
    return _chi2_sf(stat, len(counts) - 1)


def _chi2_sf(x: float, df: int) -> float:
    """Chi-square upper tail for whole-number df, by the standard recurrence."""
    if x <= 0:
        return 1.0
    half = x / 2
    if df % 2:
        tail, a = math.erfc(math.sqrt(half)), 0.5
    else:
        tail, a = math.exp(-half), 1.0
    while a < df / 2:
        tail += math.exp(a * math.log(half) - half - math.lgamma(a + 1))
        a += 1
    return min(1.0, tail)
