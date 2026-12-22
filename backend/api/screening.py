import base64
"""Virtual Screening & Multi-Ligand Batch Queue REST API."""
import asyncio
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from backend.api.projects import bounded_body, decode_json, project_id, require_json, write_guard
from backend.engine.screening import ScreeningError, default_vsw_preset

from backend.auth import get_auth_store, get_current_user, is_auth_enabled


def _claim_screening_owner(resource_type: str, resource_id: str | None) -> None:
    if not is_auth_enabled() or not resource_id:
        return
    user = get_current_user()
    if user is not None:
        get_auth_store().claim_resource(resource_type, str(resource_id), user.user_id)


def _require_screening_owner(resource_type: str, resource_id: str, detail: str) -> None:
    if not is_auth_enabled():
        return
    user = get_current_user()
    if user is None:
        raise HTTPException(401, 'Authentication required')
    owner = get_auth_store().get_resource_owner(resource_type, str(resource_id))
    if owner != user.user_id:
        raise HTTPException(404, detail)


def _filter_owned_campaigns(campaigns: list[dict]) -> list[dict]:
    if not is_auth_enabled():
        return campaigns
    user = get_current_user()
    if user is None:
        return []
    owned = get_auth_store().list_owned_resources('screening', user.user_id)
    return [c for c in campaigns if str(c.get('campaign_id') or c.get('id') or '') in owned]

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
        rec = await asyncio.to_thread(store.create_campaign, payload)
        _claim_screening_owner('screening', rec.get('campaign_id') or rec.get('id'))
        return rec
    except ScreeningError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get('/screening')
def list_screening_campaigns(request: Request, project_id_filter: str | None = None):
    raw_pid = request.query_params.get('project_id') if project_id_filter is None else project_id_filter
    if raw_pid is not None:
        project_id(raw_pid)
    store = _get_screening_store(request)
    return {'campaigns': _filter_owned_campaigns(store.list_campaigns(project_id=raw_pid))}


@router.get('/screening/{campaign_id}')
def get_screening_campaign(campaign_id: str, request: Request):
    project_id(campaign_id)
    _require_screening_owner('screening', campaign_id, 'Screening campaign not found')
    store = _get_screening_store(request)
    rec = store.get_campaign(campaign_id)
    if rec is None:
        raise HTTPException(404, 'Screening campaign not found')
    return rec


@router.post('/screening/{campaign_id}/pause')
async def pause_screening_campaign(campaign_id: str, request: Request):
    write_guard(request)
    project_id(campaign_id)
    _require_screening_owner('screening', campaign_id, 'Screening campaign not found')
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
    _require_screening_owner('screening', campaign_id, 'Screening campaign not found')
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
    _require_screening_owner('screening', campaign_id, 'Screening campaign not found')
    store = _get_screening_store(request)
    engine_store = getattr(request.app.state, 'engine_jobs', None)
    rec = await asyncio.to_thread(store.cancel_campaign, campaign_id, engine_store)
    if rec is None:
        raise HTTPException(404, 'Screening campaign not found')
    return rec


@router.get('/screening/{campaign_id}/export')
def export_screening_hits(campaign_id: str, request: Request):
    project_id(campaign_id)
    _require_screening_owner('screening', campaign_id, 'Screening campaign not found')
    store = _get_screening_store(request)
    sdf = store.export_top_hits_sdf(campaign_id)
    if sdf is None:
        raise HTTPException(404, 'Screening campaign not found')
    return PlainTextResponse(
        sdf,
        media_type='chemical/x-mdl-sdfile',
        headers={'Content-Disposition': f'attachment; filename="dockforge_hits_{campaign_id[:8]}.sdf"'},
    )

import csv
import io
import json
import sqlite3
import threading
import time
import uuid

_MATRIX_LOCK = threading.Lock()
_MATRIX_RUNS: dict[str, dict] = {}


def _matrix_db_path(store) -> Path | None:
    db = getattr(store, 'db_path', None) or getattr(store, 'path', None)
    if db is not None:
        return Path(db).parent / 'matrix_campaigns.sqlite3'
    return None


def _ensure_matrix_table(db_path: Path | None):
    if db_path is None:
        return
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path)) as con:
        con.execute(
            'CREATE TABLE IF NOT EXISTS matrix_campaigns ('
            '  matrix_id TEXT PRIMARY KEY,'
            '  project_id TEXT NOT NULL,'
            '  payload_json TEXT NOT NULL,'
            '  updated_at REAL NOT NULL'
            ')'
        )
        con.commit()


def _save_matrix_record(store, rec: dict):
    mid = rec['matrix_id']
    with _MATRIX_LOCK:
        _MATRIX_RUNS[mid] = rec
    db_path = _matrix_db_path(store)
    if db_path is None:
        return
    _ensure_matrix_table(db_path)
    with sqlite3.connect(str(db_path)) as con:
        con.execute(
            'INSERT OR REPLACE INTO matrix_campaigns (matrix_id, project_id, payload_json, updated_at) '
            'VALUES (?, ?, ?, ?)',
            (mid, rec.get('project_id', ''), json.dumps(rec), time.time()),
        )
        con.commit()


def _load_matrix_record(store, mid: str) -> dict | None:
    with _MATRIX_LOCK:
        if mid in _MATRIX_RUNS:
            return _MATRIX_RUNS[mid]
    db_path = _matrix_db_path(store)
    if db_path is None or not db_path.exists():
        return None
    with sqlite3.connect(str(db_path)) as con:
        row = con.execute('SELECT payload_json FROM matrix_campaigns WHERE matrix_id = ?', (mid,)).fetchone()
    if not row:
        return None
    rec = json.loads(row[0])
    with _MATRIX_LOCK:
        _MATRIX_RUNS[mid] = rec
    return rec


def _compute_matrix_summary(rec: dict) -> dict:
    receptors = rec.get('receptors', [])
    ligands = rec.get('ligands', [])
    cells = rec.get('cells', {})
    counts = {'total': len(receptors) * len(ligands), 'completed': 0, 'running': 0, 'queued': 0, 'failed': 0}
    selectivity = []
    for lig in ligands:
        lid = lig['id']
        scores = []
        for r in receptors:
            rid = r['id']
            cell = cells.get(f'{rid}::{lid}', {})
            st = cell.get('status', 'queued')
            if st in counts:
                counts[st] += 1
            score = cell.get('score')
            if isinstance(score, (int, float)):
                scores.append((rid, r['name'], float(score)))
        scores.sort(key=lambda x: x[2])
        best_target = scores[0][1] if scores else None
        best_score = scores[0][2] if scores else None
        delta = round(scores[1][2] - scores[0][2], 2) if len(scores) >= 2 else None
        selectivity.append({
            'ligand_id': lid,
            'ligand_name': lig['name'],
            'best_receptor': best_target,
            'best_score': best_score,
            'delta_selectivity': delta,
        })
    done_all = counts['total'] > 0 and (counts['completed'] + counts['failed']) == counts['total']
    rec['status'] = 'completed' if done_all and counts['failed'] < counts['total'] else ('failed' if done_all else 'running')
    rec['counts'] = counts
    rec['selectivity'] = selectivity
    return rec


@router.post('/screening/matrix', status_code=201)
async def create_matrix_campaign(request: Request):
    write_guard(request)
    require_json(request)
    store = _get_screening_store(request)
    body = await bounded_body(request, MAX_SCREENING_BODY, 'Matrix docking request exceeds maximum size')
    payload = decode_json(body)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    pid = project_id(str(payload.get('project_id') or ''))
    receptors = payload.get('receptors')
    ligands = payload.get('ligands')
    if not isinstance(receptors, list) or not receptors:
        raise HTTPException(422, 'receptors must be a non-empty list')
    if not isinstance(ligands, list) or not ligands:
        raise HTTPException(422, 'ligands must be a non-empty list')
    clean_recs = []
    rec_b64 = {}
    for i, r in enumerate(receptors[:25]):
        if isinstance(r, dict) and str(r.get('name') or '').strip():
            rid = str(r.get('id') or f'rec_{i}')
            clean_recs.append({'id': rid, 'name': str(r['name']).strip()[:120]})
            if isinstance(r.get('data_base64'), str) and r['data_base64'].strip():
                rec_b64[rid] = r['data_base64'].strip()
    clean_ligs = []
    lig_b64 = {}
    for i, l in enumerate(ligands[:100]):
        if isinstance(l, dict) and str(l.get('name') or '').strip():
            lid = str(l.get('id') or f'lig_{i}')
            clean_ligs.append({'id': lid, 'name': str(l['name']).strip()[:120]})
            if isinstance(l.get('data_base64'), str) and l['data_base64'].strip():
                lig_b64[lid] = l['data_base64'].strip()
    if not clean_recs or not clean_ligs:
        raise HTTPException(422, 'Provide valid receptor and ligand entries')

    mid = str(uuid.uuid4())
    engine = str(payload.get('engine') or 'gnina').lower()[:24]
    cells = {}
    campaign_ids = []
    for r in clean_recs:
        for l in clean_ligs:
            key = f"{r['id']}::{l['id']}"
            cid = None
            try:
                raw_rec_b64 = rec_b64.get(r['id'], '')
                raw_lig_b64 = lig_b64.get(l['id'], '')
                if not raw_rec_b64 or not raw_lig_b64:
                    raise RuntimeError('metadata_only_stub')
                lig_text = base64.b64decode(raw_lig_b64).decode('utf-8', errors='replace')
                camp_req = {
                    'project_id': pid,
                    'name': f"{payload.get('name') or 'Matrix'} [{r['name']} x {l['name']}]"[:120],
                    'mode': 'batch',
                    'engine': engine,
                    'prefilter': {'enabled': False},
                    'receptor': {'name': r['name'], 'data_base64': raw_rec_b64},
                    'ligand_sdf': lig_text,
                }
                if isinstance(payload.get('autobox_ligand'), dict):
                    camp_req['autobox_ligand'] = payload['autobox_ligand']
                if isinstance(payload.get('autobox_add'), (int, float)):
                    camp_req['autobox_add'] = payload['autobox_add']
                if isinstance(payload.get('box'), dict):
                    camp_req['box'] = payload['box']
                camp = await asyncio.to_thread(store.create_campaign, camp_req)
                cid = camp.get('id')
                if cid:
                    campaign_ids.append(cid)
            except Exception:
                cid = None
            cells[key] = {
                'receptor_id': r['id'],
                'receptor_name': r['name'],
                'ligand_id': l['id'],
                'ligand_name': l['name'],
                'campaign_id': cid,
                'status': 'queued',
                'score': None,
            }

    rec = {
        'matrix_id': mid,
        'project_id': pid,
        'name': str(payload.get('name') or 'Matrix Docking')[:120],
        'engine': engine,
        'receptors': clean_recs,
        'ligands': clean_ligs,
        'cells': cells,
        'campaign_ids': campaign_ids,
        'status': 'running',
    }
    _compute_matrix_summary(rec)
    _save_matrix_record(store, rec)
    _claim_screening_owner('screening_matrix', rec.get('matrix_id'))
    for _cid in rec.get('campaign_ids', []):
        _claim_screening_owner('screening', _cid)
    return rec


@router.get('/screening/matrix/{matrix_id}')
def get_matrix_campaign(matrix_id: str, request: Request):
    project_id(matrix_id)
    _require_screening_owner('screening_matrix', matrix_id, 'Matrix docking campaign not found')
    store = _get_screening_store(request)
    rec = _load_matrix_record(store, matrix_id)
    if rec is None:
        raise HTTPException(404, 'Matrix docking campaign not found')
    for key, cell in rec.get('cells', {}).items():
        cid = cell.get('campaign_id')
        if not cid:
            continue
        camp = store.get_campaign(cid)
        if not camp:
            continue
        cst = str(camp.get('status') or 'queued').lower()
        if cst in ('completed', 'succeeded', 'done'):
            cell['status'] = 'completed'
            hits = camp.get('ligands') or camp.get('hits') or camp.get('results') or []
            if hits and isinstance(hits, list):
                first = hits[0] if isinstance(hits[0], dict) else {}
                for field in ('tier3_score', 'tier2_score', 'tier1_score', 'affinity', 'best_score', 'score', 'cnn_affinity', 'energy'):
                    val = first.get(field)
                    if isinstance(val, (int, float)):
                        cell['score'] = float(val)
                        break
        elif cst in ('failed', 'error', 'cancelled'):
            cell['status'] = 'failed'
        elif cst in ('running', 'active'):
            cell['status'] = 'running'
    _compute_matrix_summary(rec)
    _save_matrix_record(store, rec)
    return rec


@router.get('/screening/matrix/{matrix_id}/export.csv')
def export_matrix_csv(matrix_id: str, request: Request):
    project_id(matrix_id)
    _require_screening_owner('screening_matrix', matrix_id, 'Matrix docking campaign not found')
    store = _get_screening_store(request)
    rec = _load_matrix_record(store, matrix_id)
    if rec is None:
        raise HTTPException(404, 'Matrix docking campaign not found')
    buf = io.StringIO()
    writer = csv.writer(buf)
    rec_names = [r['name'] for r in rec.get('receptors', [])]
    writer.writerow(['Ligand', *rec_names, 'Best Receptor', 'Best Score', 'Delta Selectivity'])
    sel_map = {s['ligand_id']: s for s in rec.get('selectivity', [])}
    for lig in rec.get('ligands', []):
        lid = lig['id']
        row_vals = [lig['name']]
        for r in rec.get('receptors', []):
            cell = rec.get('cells', {}).get(f"{r['id']}::{lid}", {})
            row_vals.append('' if cell.get('score') is None else cell.get('score'))
        s = sel_map.get(lid, {})
        row_vals.extend([s.get('best_receptor') or '', '' if s.get('best_score') is None else s.get('best_score'), '' if s.get('delta_selectivity') is None else s.get('delta_selectivity')])
        writer.writerow(row_vals)
    return PlainTextResponse(
        buf.getvalue(),
        media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="dockforge_matrix_{matrix_id[:8]}.csv"'},
    )
