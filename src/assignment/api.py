"""Small HTTP service. Run: ASSIGN_CONFIG=examples/config.json uvicorn assignment.api:app

/assign answers what a user should see. Call /expose when the user actually reaches it.
/experiments manages tests. There is no login, so keep this off the public internet.
Set ASSIGN_REGISTRY to a file path to keep the registry between restarts.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .control import ControlPlane, RolloutPlan, Snapshot
from .engine import Decision, Engine, Experiment, equal_split
from .exposure import ExposureLog

app = FastAPI(title="Experiment assignment engine")
platform = ControlPlane(
    Engine.load(os.environ.get("ASSIGN_CONFIG", "examples/config.json")),
    os.environ.get("ASSIGN_REGISTRY"),
)
engine = platform.engine
lock = threading.Lock()  # one change to the registry at a time
exposures = ExposureLog(os.environ.get("ASSIGN_DB", "exposures.db"))


class AssignRequest(BaseModel):
    experiment: str
    unit_id: str = Field(min_length=1)
    attributes: dict[str, Any] = {}


def decide(req: AssignRequest) -> Decision:
    if req.experiment not in engine.experiments:
        raise HTTPException(404, f"unknown experiment {req.experiment!r}")
    return engine.assign(req.experiment, req.unit_id, req.attributes)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/assign")
def assign(req: AssignRequest) -> dict[str, Any]:
    return asdict(decide(req))


@app.post("/expose")
def expose(req: AssignRequest) -> dict[str, Any]:
    """Recomputes the variant here, so a caller cannot log one the user wasn't given."""
    decision = decide(req)
    return {**asdict(decision), "logged": exposures.log(decision, time.time())}


class NewExperiment(BaseModel):
    key: str
    layer: str
    variants: list[str] | dict[str, int]  # names for an equal split, or name -> buckets
    stages: list[list[int]]  # [buckets, days]
    guardrail_base: float
    targeting: list[dict[str, Any]] = []


class Totals(BaseModel):
    users: list[int]
    guardrail: list[int]


def change(action: Callable[[], Any]) -> Any:
    """Run a registry change; a broken rule comes back as a 409 with the reason."""
    with lock:
        try:
            return action()
        except KeyError as e:
            raise HTTPException(404, f"unknown experiment {e}") from e
        except ValueError as e:
            raise HTTPException(409, str(e)) from e


@app.get("/experiments")
def experiments() -> list[dict[str, Any]]:
    return [asdict(e) | {"traffic": e.traffic} for e in engine.experiments.values()]


@app.get("/history")
def history() -> list[dict[str, Any]]:
    return platform.history


@app.post("/experiments")
def create(new: NewExperiment) -> dict[str, Any]:
    def action() -> dict[str, Any]:
        variants = new.variants if isinstance(new.variants, dict) else equal_split(new.variants)
        exp = Experiment(new.key, new.layer, variants, targeting=new.targeting)
        platform.create(exp, RolloutPlan(new.stages, new.guardrail_base), at=time.time())
        return asdict(exp)

    return change(action)


@app.post("/experiments/{key}/start")
def start(key: str) -> dict[str, Any]:
    change(lambda: platform.start(key, at=time.time()))
    return asdict(engine.experiments[key])


@app.post("/experiments/{key}/review")
def review(key: str, totals: Totals) -> dict[str, Any]:
    """Call once a day with totals so far. Moves the rollout up, holds it, or rolls it back."""
    snap = Snapshot(totals.users, totals.guardrail)
    return asdict(change(lambda: platform.review(key, snap, at=time.time())))


@app.post("/experiments/{key}/rollback")
def rollback(key: str, reason: str = "manual") -> dict[str, Any]:
    change(lambda: platform.rollback(key, reason, at=time.time()))
    return asdict(engine.experiments[key])


@app.post("/experiments/{key}/launch")
def launch(key: str, winner: str) -> dict[str, Any]:
    change(lambda: platform.launch(key, winner, at=time.time()))
    return asdict(engine.experiments[key])
