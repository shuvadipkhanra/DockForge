"""Virtual Screening & Multi-Ligand Batch Queue REST API."""
import asyncio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from backend.api.projects import bounded_body, decode_json, project_id, require_json, write_guard
from backend.engine.screening import ScreeningError, default_vsw_preset

router = APIRouter(tags=['Virtual Screening (Multi-Ligand & Glide-Style VSW)'])
MAX_SCREENING_BODY = 32 * 1024 * 1024


def _get_screening_store(request: Request):
    store = getattr(request.app.state, 'screening_store', None)
    if store is None:
        raise HTTPException(503, 'Screening store is not initialized')
    return store


@router.get('/screening/presets')
def get_screening_presets():
    return default_vsw_preset()


@router.post('/screening', status_code=201)
async def create_screening_campaign(request: Request):
    write_guard(request)
    require_json(request)
    store = _get_screening_store(request)
    body = await bounded_body(request, MAX_SCREENING_BODY, 'Screening request exceeds maximum size')
    payload = decode_json(body)
    try:
        return await asyncio.to_thread(store.create_campaign, payload)
    except ScreeningError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get('/screening')
def list_screening_campaigns(request: Request, project_id_filter: str | None = None):
    raw_pid = request.query_params.get('project_id') if project_id_filter is None else project_id_filter
    if raw_pid is not None:
        project_id(raw_pid)
    store = _get_screening_store(request)
    return {'campaigns': store.list_campaigns(project_id=raw_pid)}


@router.get('/screening/{campaign_id}')
def get_screening_campaign(campaign_id: str, request: Request):
    project_id(campaign_id)
    store = _get_screening_store(request)
    rec = store.get_campaign(campaign_id)
    if rec is None:
        raise HTTPException(404, 'Screening campaign not found')
    return rec


@router.post('/screening/{campaign_id}/pause')
async def pause_screening_campaign(campaign_id: str, request: Request):
    write_guard(request)
    project_id(campaign_id)
    store = _get_screening_store(request)
    try:
        rec = await asyncio.to_thread(store.pause_campaign, campaign_id)
    except ScreeningError as exc:
        raise HTTPException(409, str(exc)) from None
    if rec is None:
        raise HTTPException(404, 'Screening campaign not found')
    return rec


@router.post('/screening/{campaign_id}/resume')
async def resume_screening_campaign(campaign_id: str, request: Request):
    write_guard(request)
    project_id(campaign_id)
    store = _get_screening_store(request)
    try:
        rec = await asyncio.to_thread(store.resume_campaign, campaign_id)
    except ScreeningError as exc:
        raise HTTPException(409, str(exc)) from None
    if rec is None:
        raise HTTPException(404, 'Screening campaign not found')
    return rec


@router.post('/screening/{campaign_id}/cancel')
async def cancel_screening_campaign(campaign_id: str, request: Request):
    write_guard(request)
    project_id(campaign_id)
    store = _get_screening_store(request)
    engine_store = getattr(request.app.state, 'engine_jobs', None)
    rec = await asyncio.to_thread(store.cancel_campaign, campaign_id, engine_store)
    if rec is None:
        raise HTTPException(404, 'Screening campaign not found')
    return rec


@router.get('/screening/{campaign_id}/export')
def export_screening_hits(campaign_id: str, request: Request):
    project_id(campaign_id)
    store = _get_screening_store(request)
    sdf = store.export_top_hits_sdf(campaign_id)
    if sdf is None:
        raise HTTPException(404, 'Screening campaign not found')
    return PlainTextResponse(
        sdf,
        media_type='chemical/x-mdl-sdfile',
        headers={'Content-Disposition': f'attachment; filename="dockforge_hits_{campaign_id[:8]}.sdf"'},
    )
