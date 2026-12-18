"""FastAPI route for scientifically validated multi-engine pose consensus."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.engine.consensus import rank_consensus_poses

router = APIRouter(tags=["consensus"])


class ConsensusSdfFile(BaseModel):
    name: str
    engine: str | None = None
    data_base64: str | None = None
    sdf_text: str | None = None


class ConsensusRankRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    sdf_files: list[ConsensusSdfFile] = Field(default_factory=list)


@router.post("/consensus/rank")
def consensus_rank(req: ConsensusRankRequest) -> dict[str, Any]:
    if not req.rows:
        raise HTTPException(status_code=400, detail="At least one pose row is required for consensus ranking.")
    sdf_payload = [f.model_dump() for f in req.sdf_files]
    return rank_consensus_poses(req.rows, sdf_payload)
