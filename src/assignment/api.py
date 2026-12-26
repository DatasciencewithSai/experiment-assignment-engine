"""Small HTTP service. Run: ASSIGN_CONFIG=examples/config.json uvicorn assignment.api:app"""

from __future__ import annotations

import os
from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .engine import Engine

app = FastAPI(title="Experiment assignment engine")
engine = Engine.load(os.environ.get("ASSIGN_CONFIG", "examples/config.json"))


class AssignRequest(BaseModel):
    experiment: str
    unit_id: str = Field(min_length=1)
    attributes: dict[str, Any] = {}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/assign")
def assign(req: AssignRequest) -> dict[str, Any]:
    if req.experiment not in engine.experiments:
        raise HTTPException(404, f"unknown experiment {req.experiment!r}")
    return asdict(engine.assign(req.experiment, req.unit_id, req.attributes))
