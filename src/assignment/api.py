"""Small HTTP service. Run: ASSIGN_CONFIG=examples/config.json uvicorn assignment.api:app

/assign answers what a user should see. Call /expose when the user actually reaches it.
"""

from __future__ import annotations

import os
import time
from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .engine import Decision, Engine
from .exposure import ExposureLog

app = FastAPI(title="Experiment assignment engine")
engine = Engine.load(os.environ.get("ASSIGN_CONFIG", "examples/config.json"))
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
