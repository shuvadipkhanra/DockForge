from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field

from backend.api.enrichment import (
    build_roc_svg,
    evaluate_virtual_screening,
    render_enrichment_summary_csv,
)
from backend.api.ensemble_qc import (
    build_ensemble_qc_svg,
    evaluate_ensemble_qc,
    render_conserved_waters_csv,
    render_ensemble_qc_csv,
)
from backend.api.posebusters_batch import (
    build_affinity_vs_cnn_svg,
    build_affinity_vs_rmsd_svg,
    compute_batch_metrics,
    normalize_pose_rows,
    render_posebusters_batch_csv,
)

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


class PoseBustersBatchRequest(BaseModel):
    poses: list[dict[str, Any]] = Field(default_factory=list)
    rmsd_cutoff_a: float = Field(default=2.0, gt=0.0, le=20.0)
    include_svgs: bool = True
    output_format: Literal["json", "csv"] = "json"


class EnrichmentRequest(BaseModel):
    records: list[dict[str, Any]] = Field(default_factory=list)
    score_key: str = "score"
    active_key: str = "is_active"
    lower_is_better: bool = True
    bedroc_alphas: list[float] = Field(default_factory=lambda: [20.0, 80.5])
    ef_fractions: list[float] = Field(default_factory=lambda: [0.01, 0.05, 0.10])
    include_svg: bool = True
    output_format: Literal["json", "csv", "svg"] = "json"


class EnsembleQCRequest(BaseModel):
    members: list[dict[str, Any]] = Field(default_factory=list)
    rmsd_cutoff_a: float = Field(default=2.0, gt=0.0, le=20.0)
    water_distance_cutoff_a: float = Field(default=1.5, gt=0.0, le=10.0)
    min_water_conservation_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    include_svg: bool = True
    output_format: Literal["json", "csv", "waters_csv", "svg"] = "json"


@router.post("/posebusters-batch")
def run_posebusters_batch(req: PoseBustersBatchRequest):
    rows = normalize_pose_rows(req.poses)
    csv_text = render_posebusters_batch_csv(req.poses)
    if req.output_format == "csv":
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="posebusters_batch.csv"'},
        )
    metrics = compute_batch_metrics(rows, rmsd_cutoff_a=req.rmsd_cutoff_a)
    payload: dict[str, Any] = {
        "metrics": metrics,
        "rows": rows,
        "csv": csv_text,
    }
    if req.include_svgs:
        payload["plots"] = {
            "affinity_vs_cnn_svg": build_affinity_vs_cnn_svg(req.poses),
            "affinity_vs_rmsd_svg": build_affinity_vs_rmsd_svg(req.poses, cutoff_a=req.rmsd_cutoff_a),
        }
    return payload


@router.post("/enrichment")
def run_enrichment(req: EnrichmentRequest):
    alphas = tuple(a for a in req.bedroc_alphas if a > 0)
    fracs = tuple(f for f in req.ef_fractions if 0 < f <= 1.0)
    if not alphas or not fracs:
        raise HTTPException(status_code=422, detail="bedroc_alphas must be > 0 and ef_fractions in (0, 1].")

    summary = evaluate_virtual_screening(
        req.records,
        score_key=req.score_key,
        active_key=req.active_key,
        lower_is_better=req.lower_is_better,
        bedroc_alphas=alphas,
        ef_fractions=fracs,
    )
    if req.output_format == "csv":
        return PlainTextResponse(
            content=render_enrichment_summary_csv(summary),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="enrichment_summary.csv"'},
        )
    if req.output_format == "svg":
        return Response(content=build_roc_svg(summary), media_type="image/svg+xml")

    payload: dict[str, Any] = {
        "summary": summary,
        "csv": render_enrichment_summary_csv(summary),
    }
    if req.include_svg:
        payload["plots"] = {"roc_svg": build_roc_svg(summary)}
    return payload


@router.post("/ensemble-qc")
def run_ensemble_qc(req: EnsembleQCRequest):
    summary = evaluate_ensemble_qc(
        req.members,
        rmsd_cutoff_a=req.rmsd_cutoff_a,
        water_distance_cutoff_a=req.water_distance_cutoff_a,
        min_water_conservation_pct=req.min_water_conservation_pct,
    )
    if req.output_format == "csv":
        return PlainTextResponse(
            content=render_ensemble_qc_csv(summary),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="ensemble_qc.csv"'},
        )
    if req.output_format == "waters_csv":
        return PlainTextResponse(
            content=render_conserved_waters_csv(summary),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="conserved_waters.csv"'},
        )
    if req.output_format == "svg":
        return Response(content=build_ensemble_qc_svg(summary), media_type="image/svg+xml")

    payload: dict[str, Any] = {
        "summary": summary,
        "csv": render_ensemble_qc_csv(summary),
        "waters_csv": render_conserved_waters_csv(summary),
    }
    if req.include_svg:
        payload["plots"] = {"ensemble_qc_svg": build_ensemble_qc_svg(summary)}
    return payload
class PoseBustersEvaluateRequest(BaseModel):
    sdf_block: str = Field(..., min_length=10)
    receptor_pdb: str | None = None
    receptor_id: str = Field(default="", max_length=64)
    engine: str = Field(default="gnina", max_length=32)
    rmsd_cutoff_a: float = Field(default=2.0, gt=0.0, le=20.0)


@router.post("/posebusters-evaluate")
def api_posebusters_evaluate(req: PoseBustersEvaluateRequest, request: Request):
    if not (request.headers.get("X-Studio-Request") or "").strip():
        raise HTTPException(status_code=403, detail="Missing X-Studio-Request header")
    from backend.api.posebusters_runner import evaluate_sdf_poses

    try:
        return evaluate_sdf_poses(
            req.sdf_block,
            req.receptor_pdb,
            receptor_id=req.receptor_id,
            engine=req.engine,
            rmsd_cutoff_a=req.rmsd_cutoff_a,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
