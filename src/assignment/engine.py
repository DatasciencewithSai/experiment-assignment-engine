"""Experiments, layers and the assignment decision.

Two independent hashes decide what a user sees:
  1. layer salt      -> traffic bucket: is this user in the experiment?
  2. experiment salt -> variant bucket: which variant?
Because they are separate, adding traffic never moves a user between variants.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .hashing import BUCKETS, bucket

OPS = {
    "eq": lambda a, b: a == b,
    "in": lambda a, b: a in b,
    "gte": lambda a, b: a >= b,
    "lte": lambda a, b: a <= b,
}


def equal_split(names: list[str]) -> dict[str, int]:
    """Weights in buckets that add up to exactly 10,000."""
    if not names:
        raise ValueError("at least one variant is required")
    base, extra = divmod(BUCKETS, len(names))
    return {name: base + (i < extra) for i, name in enumerate(names)}


@dataclass
class Experiment:
    key: str
    layer: str
    variants: dict[str, int]  # name -> buckets out of 10,000; the first is control
    salt: str = ""
    slots: list[list[int]] = field(default_factory=list)  # [start, end) ranges in the layer
    targeting: list[dict[str, Any]] = field(default_factory=list)
    overrides: dict[str, str] = field(default_factory=dict)  # unit id -> variant, for QA
    status: str = "draft"  # draft | running | stopped

    def __post_init__(self) -> None:
        self.salt = self.salt or f"exp.{self.key}"
        for salt in (self.salt, self.layer):
            if not salt or ":" in salt:
                raise ValueError(
                    "keys, layers and salts must be non-empty and must not contain ':'"
                )
        if len(self.variants) < 2:
            raise ValueError("an experiment needs at least two variants")
        if any(not isinstance(w, int) or w <= 0 for w in self.variants.values()):
            raise ValueError("variant weights must be positive whole numbers of buckets")
        if sum(self.variants.values()) != BUCKETS:
            raise ValueError(f"variant weights must add up to {BUCKETS}")
        if self.status not in ("draft", "running", "stopped"):
            raise ValueError(f"unknown status {self.status!r}")
        for rule in self.targeting:
            if set(rule) != {"attribute", "op", "value"} or rule["op"] not in OPS:
                raise ValueError(f"bad targeting rule {rule!r}")
        for name in self.overrides.values():
            if name not in self.variants:
                raise ValueError(f"override points to unknown variant {name!r}")
        for start, end in self.slots:
            if not 0 <= start < end <= BUCKETS:
                raise ValueError(f"bad slot [{start}, {end})")

    @property
    def traffic(self) -> int:
        """Buckets of the layer this experiment uses."""
        return sum(end - start for start, end in self.slots)


@dataclass(frozen=True)
class Decision:
    experiment: str
    unit_id: str
    variant: str | None  # None means: show the default experience
    reason: str  # assigned | override | not_running | not_targeted | holdout | not_in_traffic
    layer_bucket: int | None = None
    variant_bucket: int | None = None

    @property
    def in_analysis(self) -> bool:
        """Only hash-assigned users count. QA overrides are not random."""
        return self.reason == "assigned"


class Engine:
    """Holds the experiment config and makes assignment decisions. No per-user storage."""

    def __init__(self, holdout: int = 0, holdout_salt: str = "holdout") -> None:
        if not 0 <= holdout < BUCKETS:
            raise ValueError("holdout must be between 0 and 9,999 buckets")
        self.holdout, self.holdout_salt = holdout, holdout_salt
        self.experiments: dict[str, Experiment] = {}

    # ------------------------------------------------------------------ configuration
    def add(self, exp: Experiment) -> Experiment:
        if exp.key in self.experiments:
            raise ValueError(f"experiment {exp.key!r} already exists")
        if any(exp.salt == other.salt for other in self.experiments.values()):
            raise ValueError(
                f"salt {exp.salt!r} is already used; reuse makes experiments correlate"
            )
        if exp.salt in (self.holdout_salt, f"layer.{exp.layer}"):
            raise ValueError("an experiment's salt must differ from the layer and holdout salts")
        if exp.status == "running":
            used = self._used(exp.layer)
            mine = [b for start, end in exp.slots for b in range(start, end)]
            if len(mine) != len(set(mine)) or used & set(mine):
                raise ValueError("experiments in one layer cannot share traffic")
        self.experiments[exp.key] = exp
        return exp

    def _used(self, layer: str) -> set[int]:
        return {
            b
            for exp in self.experiments.values()
            if exp.layer == layer and exp.status == "running"
            for start, end in exp.slots
            for b in range(start, end)
        }

    def ramp(self, key: str, buckets: int) -> Experiment:
        """Start an experiment, or give it more of its layer. Existing users are never moved."""
        exp = self.experiments[key]
        if exp.status == "stopped":
            raise ValueError(
                "a stopped experiment cannot restart; create a new one with a new salt"
            )
        need = buckets - exp.traffic
        if buckets <= 0 or need < 0:
            raise ValueError("traffic can only grow while a test runs; stop the experiment instead")
        used = self._used(exp.layer) | {b for s, e in exp.slots for b in range(s, e)}
        free = [b for b in range(BUCKETS) if b not in used]
        if need > len(free):
            raise ValueError(f"layer {exp.layer!r} has {len(free)} free buckets, {need} needed")
        for b in free[:need]:
            if exp.slots and exp.slots[-1][1] == b:
                exp.slots[-1][1] = b + 1
            else:
                exp.slots.append([b, b + 1])
        exp.status = "running"
        return exp

    def stop(self, key: str) -> None:
        """Stop an experiment and free its traffic for the next one in the layer."""
        self.experiments[key].status = "stopped"

    # ----------------------------------------------------------------------- decisions
    def assign(self, key: str, unit_id: str, attributes: dict[str, Any] | None = None) -> Decision:
        exp = self.experiments[key]
        attributes = attributes or {}
        if not isinstance(unit_id, str) or not unit_id:
            raise ValueError("unit_id must be a non-empty string")
        if exp.status != "running":
            return Decision(key, unit_id, None, "not_running")
        if unit_id in exp.overrides:
            return Decision(key, unit_id, exp.overrides[unit_id], "override")
        for rule in exp.targeting:
            value = attributes.get(rule["attribute"])
            if value is None or not OPS[rule["op"]](value, rule["value"]):
                return Decision(key, unit_id, None, "not_targeted")
        if self.holdout and bucket(self.holdout_salt, unit_id) < self.holdout:
            return Decision(key, unit_id, None, "holdout")
        layer_bucket = bucket(f"layer.{exp.layer}", unit_id)
        if not any(start <= layer_bucket < end for start, end in exp.slots):
            return Decision(key, unit_id, None, "not_in_traffic", layer_bucket)
        variant_bucket = bucket(exp.salt, unit_id)
        upper = 0
        for name, weight in exp.variants.items():
            upper += weight
            if variant_bucket < upper:
                return Decision(key, unit_id, name, "assigned", layer_bucket, variant_bucket)
        raise AssertionError("weights cover every bucket")

    # ------------------------------------------------------------------------- storage
    def to_dict(self) -> dict[str, Any]:
        return {
            "holdout": self.holdout,
            "holdout_salt": self.holdout_salt,
            "experiments": [asdict(e) for e in self.experiments.values()],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Engine:
        engine = cls(data.get("holdout", 0), data.get("holdout_salt", "holdout"))
        for exp in data["experiments"]:
            engine.add(Experiment(**exp))
        return engine

    @classmethod
    def load(cls, path: str | Path) -> Engine:
        return cls.from_dict(json.loads(Path(path).read_text()))
