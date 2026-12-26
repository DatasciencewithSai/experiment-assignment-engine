"""Exposure log: who actually saw a variant, and when.

Assignment says what a user would see. An exposure says they reached the place where the variants
differ. Results are read from exposures, because users who never got there only add noise.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .engine import Decision


@dataclass(frozen=True)
class Exposures:
    """First exposure of each unit, ready for analysis."""

    first: dict[str, tuple[str, float]]  # unit id -> (variant, time)
    excluded: dict[str, str] = field(default_factory=dict)  # unit id -> why it was dropped

    def counts(self, variants: list[str]) -> list[int]:
        tally = dict.fromkeys(variants, 0)
        for variant, _ in self.first.values():
            tally[variant] += 1
        return list(tally.values())


class ExposureLog:
    """Append-only log in SQLite. Repeat, late and out-of-order events are all fine."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.execute(
                """create table if not exists exposures (
                     experiment text not null, unit_id text not null, variant text not null,
                     reason text not null, ts real not null)"""
            )
            self._db.execute(
                "create index if not exists by_unit on exposures (experiment, unit_id)"
            )

    def log(self, decision: Decision, ts: float) -> bool:
        """Record that the user saw the variant. Only users in a running test are logged."""
        return self.log_many([(decision, ts)]) == 1

    def log_many(self, items: list[tuple[Decision, float]]) -> int:
        rows = [
            (d.experiment, d.unit_id, d.variant, d.reason, float(ts))
            for d, ts in items
            if d.variant is not None and d.reason != "launched"
        ]
        with self._lock, self._db:
            self._db.executemany("insert into exposures values (?, ?, ?, ?, ?)", rows)
        return len(rows)

    def read(self, experiment: str) -> Exposures:
        """First exposure per unit. Drops QA overrides and anyone who saw two variants."""
        sql = """select unit_id, min(variant), min(ts), count(distinct variant),
                        sum(reason = 'override')
                 from exposures where experiment = ? group by unit_id"""
        with self._lock:
            rows = self._db.execute(sql, (experiment,)).fetchall()
        first, excluded = {}, {}
        for unit, variant, ts, n_variants, n_override in rows:
            if n_override:
                excluded[unit] = "override"
            elif n_variants > 1:
                excluded[unit] = "saw two variants"
            else:
                first[unit] = (variant, ts)
        return Exposures(first, excluded)

    def close(self) -> None:
        self._db.close()
