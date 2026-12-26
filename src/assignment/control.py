"""Control plane: the experiment registry, phased rollout and an audit trail.

The engine answers "what does this user see?". This module decides what the engine is allowed to do:
who may start, when traffic grows, and when a test is rolled back.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .engine import BUCKETS, Engine, Experiment


@dataclass
class RolloutPlan:
    """Traffic stages, and what must hold before moving to the next one."""

    stages: list[list[int]]  # [buckets of the layer, days to stay]
    guardrail_base: float  # expected rate of the bad event in control
    alpha: float = 0.05

    def __post_init__(self) -> None:
        shares = [s for s, _ in self.stages]
        if (
            not shares
            or shares != sorted(set(shares))
            or not 0 < shares[0] <= shares[-1] <= BUCKETS
        ):
            raise ValueError("stages must rise, within 1 to 10,000 buckets")
        if any(days < 1 for _, days in self.stages):
            raise ValueError("each stage needs at least one day")
        if not 0 < self.guardrail_base < 1 or not 0 < self.alpha < 1:
            raise ValueError("guardrail_base and alpha must be between 0 and 1")


@dataclass
class Snapshot:
    """Totals so far, one entry per variant, control first."""

    users: list[int]
    guardrail: list[int]  # users with the bad event


@dataclass
class Record:
    plan: RolloutPlan
    stage: int = 0
    days_in_stage: int = 0
    harm_p: list[float] = field(default_factory=list)  # running always-valid p-values


@dataclass(frozen=True)
class Review:
    action: str  # hold | advance | rollback
    reason: str
    srm_p: float
    harm_p: list[float]


class ControlPlane:
    """Registry of experiments. Pass `path` to keep it on disk."""

    def __init__(self, engine: Engine | None = None, path: str | Path | None = None) -> None:
        self.engine = engine or Engine()
        self.records: dict[str, Record] = {}
        self.history: list[dict[str, Any]] = []
        self.path = Path(path) if path else None
        if self.path and self.path.exists():
            data = json.loads(self.path.read_text())
            self.engine = Engine.from_dict(data["engine"])
            self.history = data["history"]
            for key, rec in data["records"].items():
                self.records[key] = Record(**{**rec, "plan": RolloutPlan(**rec["plan"])})

    def _note(self, key: str, action: str, detail: str, at: float) -> None:
        self.history.append({"at": at, "experiment": key, "action": action, "detail": detail})
        self._save()

    def _save(self) -> None:
        if self.path:
            data = {
                "engine": self.engine.to_dict(),
                "records": {k: asdict(r) for k, r in self.records.items()},
                "history": self.history,
            }
            # Write to the side, then swap, so a crash never leaves half a registry.
            fd, tmp = tempfile.mkstemp(dir=self.path.parent)
            with os.fdopen(fd, "w") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)

    def create(self, exp: Experiment, plan: RolloutPlan, at: float = 0) -> None:
        if exp.status != "draft" or exp.slots:
            raise ValueError("a new experiment must be a draft with no traffic")
        self.engine.add(exp)
        self.records[exp.key] = Record(plan, harm_p=[1.0] * (len(exp.variants) - 1))
        self._note(exp.key, "created", f"{len(exp.variants)} variants in layer {exp.layer}", at)

    def start(self, key: str, at: float = 0) -> None:
        exp, rec = self.engine.experiments[key], self.records[key]
        if exp.status != "draft":
            raise ValueError("only a draft can start")
        need, free = rec.plan.stages[-1][0], self.engine.free(exp.layer)
        if need > free:
            raise ValueError(
                f"the last stage needs {need} buckets, but layer {exp.layer!r} has {free} free"
            )
        self.engine.ramp(key, rec.plan.stages[0][0])
        self._note(key, "started", f"{rec.plan.stages[0][0] / 100:g}% of traffic", at)

    def review(self, key: str, snap: Snapshot, at: float = 0) -> Review:
        """Daily check. Rolls back on harm or a broken split; otherwise moves up when it is time."""
        from .rollout import check  # needs the analysis extra

        exp, rec = self.engine.experiments[key], self.records[key]
        if exp.status != "running":
            raise ValueError("only a running experiment can be reviewed")
        srm_p, rec.harm_p, problem = check(exp.variants, rec, snap)
        rec.days_in_stage += 1
        if problem:
            self.rollback(key, problem, at)
            return Review("rollback", problem, srm_p, rec.harm_p)
        last = rec.stage == len(rec.plan.stages) - 1
        if not last and rec.days_in_stage >= rec.plan.stages[rec.stage][1]:
            self.engine.ramp(key, rec.plan.stages[rec.stage + 1][0])
            rec.stage, rec.days_in_stage = rec.stage + 1, 0
            detail = f"{rec.plan.stages[rec.stage][0] / 100:g}% of traffic; all checks passed"
            self._note(key, "advanced", detail, at)
            return Review("advance", detail, srm_p, rec.harm_p)
        self._save()
        return Review("hold", "checks passed", srm_p, rec.harm_p)

    def rollback(self, key: str, reason: str, at: float = 0) -> None:
        """Give everyone the default again."""
        if self.engine.experiments[key].status != "running":
            raise ValueError("only a running experiment can be rolled back")
        self.engine.stop(key)
        self._note(key, "rolled back", reason, at)

    def stop(self, key: str, reason: str, at: float = 0) -> None:
        self.engine.stop(key)
        self._note(key, "stopped", reason, at)

    def launch(self, key: str, winner: str, at: float = 0) -> None:
        self.engine.launch(key, winner)
        self._note(key, "launched", f"{winner} for everyone", at)
