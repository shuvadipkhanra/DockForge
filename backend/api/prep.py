"""Protein & Ligand Preparation endpoints (single & async multi-structure batch with live monitoring)."""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException, Request

from backend.api.projects import bounded_body, decode_json, require_json, write_guard
from backend.api.prolif import _prolif_python
from backend.engine.proc import SAFE_PATH

router = APIRouter(tags=['Structure Preparation'])

WORKER_SCRIPT = Path(__file__).resolve().parent.parent / 'prep_worker.py'
MAX_BODY = 16 * 1024 * 1024
MAX_BATCH_BODY = 48 * 1024 * 1024
MAX_STDOUT_BYTES = 16 * 1024 * 1024
PREP_TIMEOUT = 120
MAX_BATCH_ITEMS = 64
MAX_STORED_JOBS = 20

_BATCH_JOBS: dict[str, dict] = {}
_BATCH_THREADS: dict[str, threading.Thread] = {}


def _now_hms() -> str:
    return datetime.now(timezone.utc).strftime('%H:%M:%S')


def _stem_prepared_name(name: str, ext: str) -> str:
    stem = Path(name or 'structure').stem
    if stem.lower().endswith('_prepared'):
        stem = stem[:-9]
    return f'{stem}_prepared.{ext}'


def _prune_old_jobs() -> None:
    if len(_BATCH_JOBS) <= MAX_STORED_JOBS:
        return
    finished = [
        (j['created_ts'], jid)
        for jid, j in _BATCH_JOBS.items()
        if j['status'] in ('completed', 'cancelled', 'failed')
    ]
    finished.sort()
    for _, jid in finished[: max(0, len(_BATCH_JOBS) - MAX_STORED_JOBS)]:
        _BATCH_JOBS.pop(jid, None)
        _BATCH_THREADS.pop(jid, None)


def _require_prep_python() -> Path:
    try:
        python_exe = _prolif_python()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None
    if python_exe is None:
        raise HTTPException(503, 'Preparation runtime is disabled; set GNINA_STUDIO_PROLIF_PYTHON to enable.')
    return python_exe


def _run_prep_worker(python_exe: Path, payload: dict) -> dict:
    argv = [str(python_exe), '-E', '-B', str(WORKER_SCRIPT)]
    env = {'PATH': SAFE_PATH, 'LANG': 'C.UTF-8'}
    raw = json.dumps(payload).encode('utf-8')
    try:
        done = subprocess.run(
            argv, input=raw, capture_output=True, timeout=PREP_TIMEOUT,
            check=False, shell=False, env=env,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, 'Structure preparation timed out') from None
    except OSError:
        raise HTTPException(503, 'Structure preparation worker could not be started') from None

    if done.returncode != 0:
        err_lines = done.stderr.decode('utf-8', errors='replace').strip().splitlines()
        msg = err_lines[-1][:240] if err_lines else 'Structure preparation failed'
        raise HTTPException(422, f'Preparation worker error: {msg}')
    if len(done.stdout) > MAX_STDOUT_BYTES:
        raise HTTPException(413, 'Prepared structure exceeds maximum size')
    try:
        parsed = json.loads(done.stdout.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(502, 'Preparation worker returned malformed JSON') from None
    if not isinstance(parsed, dict):
        raise HTTPException(502, 'Preparation worker returned unexpected payload')
    return parsed


def _snapshot_job(job: dict, include_data: bool = True) -> dict:
    elapsed = (job['finished_ts'] or time.monotonic()) - job['started_ts'] if job['started_ts'] else 0.0
    total = len(job['items'])
    completed = sum(1 for it in job['items'] if it['status'] in ('done', 'error', 'cancelled'))
    succeeded = sum(1 for it in job['items'] if it['status'] == 'done')
    failed = sum(1 for it in job['items'] if it['status'] == 'error')
    cancelled = sum(1 for it in job['items'] if it['status'] == 'cancelled')
    items_out = []
    for it in job['items']:
        entry = {
            'id': it['id'],
            'kind': it['kind'],
            'name': it['name'],
            'out_name': it['out_name'],
            'status': it['status'],
            'stats': it['stats'],
            'steps': it['steps'],
            'warnings': it['warnings'],
            'error': it['error'],
            'duration_sec': it['duration_sec'],
        }
        if include_data and it['prepared_data'] is not None:
            entry['prepared_data'] = it['prepared_data']
        items_out.append(entry)
    return {
        'job_id': job['job_id'],
        'status': job['status'],
        'total': total,
        'completed': completed,
        'succeeded': succeeded,
        'failed': failed,
        'cancelled': cancelled,
        'percent': round((completed / total) * 100.0, 1) if total else 100.0,
        'elapsed_sec': round(max(0.0, elapsed), 2),
        'current_item': job['current_item'],
        'cancel_requested': job['cancel_requested'],
        'items': items_out,
        'logs': list(job['logs']),
    }


def _run_batch_job(job_id: str, python_exe: Path) -> None:
    job = _BATCH_JOBS.get(job_id)
    if job is None:
        return
    job['status'] = 'running'
    job['started_ts'] = time.monotonic()
    job['logs'].append(f"[{_now_hms()}] Started batch preparation ({len(job['items'])} structure(s)).")

    for item in job['items']:
        if job['cancel_requested']:
            item['status'] = 'cancelled'
            continue
        item['status'] = 'running'
        job['current_item'] = f"{item['kind']}: {item['name']}"
        job['logs'].append(f"[{_now_hms()}] Preparing {item['kind']} {item['name']}…")
        t0 = time.monotonic()
        try:
            res = _run_prep_worker(python_exe, item['worker_payload'])
            dt = round(time.monotonic() - t0, 2)
            item['duration_sec'] = dt
            item['stats'] = res.get('stats') or {}
            item['steps'] = res.get('steps') or []
            item['warnings'] = res.get('warnings') or []
            item['prepared_data'] = res.get('prepared_pdb') if item['kind'] == 'receptor' else res.get('prepared_sdf')
            item['status'] = 'done'
            if item['kind'] == 'receptor':
                s = item['stats']
                job['logs'].append(
                    f"[{_now_hms()}] Done {item['out_name']} ({dt}s) · H {s.get('hydrogens_before', 0)}→{s.get('hydrogens_after', 0)} · {s.get('protonation_method', 'none')}"
                )
            else:
                s = item['stats']
                job['logs'].append(
                    f"[{_now_hms()}] Done {item['out_name']} ({dt}s) · {s.get('molecules_prepared', 1)} mol(s) · H {s.get('hydrogens', 0)} · {s.get('protonation_method', 'none')}"
                )
        except HTTPException as exc:
            dt = round(time.monotonic() - t0, 2)
            item['duration_sec'] = dt
            item['status'] = 'error'
            item['error'] = str(exc.detail)
            job['logs'].append(f"[{_now_hms()}] Failed {item['name']} ({dt}s): {item['error']}")
        except Exception as exc:
            dt = round(time.monotonic() - t0, 2)
            item['duration_sec'] = dt
            item['status'] = 'error'
            item['error'] = str(exc)[:240]
            job['logs'].append(f"[{_now_hms()}] Failed {item['name']} ({dt}s): {item['error']}")
        finally:
            # Release raw input payload once processed to keep memory bounded
            item['worker_payload'] = None

    job['current_item'] = None
    job['finished_ts'] = time.monotonic()
    if job['cancel_requested']:
        for item in job['items']:
            if item['status'] == 'queued':
                item['status'] = 'cancelled'
        job['status'] = 'cancelled'
        job['logs'].append(f"[{_now_hms()}] Batch cancelled by user.")
    else:
        any_ok = any(it['status'] == 'done' for it in job['items'])
        any_err = any(it['status'] == 'error' for it in job['items'])
        job['status'] = 'completed' if any_ok or not any_err else 'failed'
        job['logs'].append(
            f"[{_now_hms()}] Batch finished ({sum(1 for i in job['items'] if i['status'] == 'done')}/{len(job['items'])} succeeded)."
        )


@router.get('/prep/status')
async def prep_status():
    try:
        python_exe = _prolif_python()
    except ValueError:
        python_exe = None
    if python_exe is None:
        return {'enabled': False, 'capabilities': {}}
    try:
        out = await asyncio.to_thread(_run_prep_worker, python_exe, {'mode': 'status'})
        return {'enabled': True, 'capabilities': out.get('capabilities', {})}
    except HTTPException:
        return {'enabled': False, 'capabilities': {}}


@router.post('/prep/receptor')
async def prep_receptor(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_prep_python()
    raw = await bounded_body(request, MAX_BODY, 'Receptor preparation request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    rec = payload.get('receptor_pdb')
    if not isinstance(rec, str) or not rec.strip():
        raise HTTPException(422, 'receptor_pdb is required')
    worker_payload = {
        'mode': 'receptor',
        'receptor_pdb': rec,
        'ph': float(payload.get('ph', 7.4)),
        'remove_water': bool(payload.get('remove_water', True)),
        'keep_binding_site_waters': bool(payload.get('keep_binding_site_waters', False)),
        'water_cutoff': float(payload.get('water_cutoff', 5.0)),
        'remove_heterogens': bool(payload.get('remove_heterogens', True)),
        'keep_metals_cofactors': bool(payload.get('keep_metals_cofactors', True)),
        'keep_hetatm_ids': payload.get('keep_hetatm_ids') if isinstance(payload.get('keep_hetatm_ids'), list) else None,
        'fix_missing_atoms': bool(payload.get('fix_missing_atoms', True)),
        'add_hydrogens': bool(payload.get('add_hydrogens', True)),
        'reference_data': payload.get('reference_data') if isinstance(payload.get('reference_data'), str) else '',
        'reference_ext': str(payload.get('reference_ext') or 'mol2')[:12],
    }
    return await asyncio.to_thread(_run_prep_worker, python_exe, worker_payload)


@router.post('/prep/ligand')
async def prep_ligand(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_prep_python()
    raw = await bounded_body(request, MAX_BODY, 'Ligand preparation request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    lig = payload.get('ligand_data')
    if not isinstance(lig, str) or not lig.strip():
        raise HTTPException(422, 'ligand_data is required')
    worker_payload = {
        'mode': 'ligand',
        'ligand_data': lig,
        'ligand_ext': str(payload.get('ligand_ext') or 'sdf')[:12],
        'ph': float(payload.get('ph', 7.4)),
        'desalt': bool(payload.get('desalt', True)),
        'standardize': bool(payload.get('standardize', True)),
        'protonate': bool(payload.get('protonate', True)),
        'generate_3d': bool(payload.get('generate_3d', False)),
        'minimize': bool(payload.get('minimize', False)),
    }
    return await asyncio.to_thread(_run_prep_worker, python_exe, worker_payload)


@router.post('/prep/batch')
async def prep_batch_start(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_prep_python()
    raw = await bounded_body(request, MAX_BATCH_BODY, 'Batch preparation request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')

    receptors = payload.get('receptors') or []
    ligands = payload.get('ligands') or []
    if not isinstance(receptors, list) or not isinstance(ligands, list):
        raise HTTPException(422, 'receptors and ligands must be lists')

    rec_opts = payload.get('receptor_options') if isinstance(payload.get('receptor_options'), dict) else {}
    lig_opts = payload.get('ligand_options') if isinstance(payload.get('ligand_options'), dict) else {}

    items: list[dict] = []
    for idx, rec in enumerate(receptors):
        if not isinstance(rec, dict):
            continue
        data = rec.get('data')
        if not isinstance(data, str) or not data.strip():
            continue
        name = str(rec.get('name') or f'receptor_{idx + 1}.pdb').strip()[:160]
        items.append({
            'id': str(rec.get('id') or f'rec_{idx + 1}')[:80],
            'kind': 'receptor',
            'name': name,
            'out_name': _stem_prepared_name(name, 'pdb'),
            'status': 'queued',
            'stats': None,
            'steps': [],
            'warnings': [],
            'error': None,
            'duration_sec': None,
            'prepared_data': None,
            'worker_payload': {
                'mode': 'receptor',
                'receptor_pdb': data,
                'ph': float(rec_opts.get('ph', 7.4)),
                'remove_water': bool(rec_opts.get('remove_water', True)),
                'keep_binding_site_waters': bool(rec_opts.get('keep_binding_site_waters', False)),
                'water_cutoff': float(rec_opts.get('water_cutoff', 5.0)),
                'remove_heterogens': bool(rec_opts.get('remove_heterogens', True)),
                'keep_metals_cofactors': bool(rec_opts.get('keep_metals_cofactors', True)),
                'keep_hetatm_ids': rec_opts.get('keep_hetatm_ids') if isinstance(rec_opts.get('keep_hetatm_ids'), list) else None,
                'fix_missing_atoms': bool(rec_opts.get('fix_missing_atoms', True)),
                'add_hydrogens': bool(rec_opts.get('add_hydrogens', True)),
                'reference_data': rec.get('reference_data') if isinstance(rec.get('reference_data'), str) else '',
                'reference_ext': str(rec.get('reference_ext') or 'mol2')[:12],
            },
        })

    for idx, lig in enumerate(ligands):
        if not isinstance(lig, dict):
            continue
        data = lig.get('data')
        if not isinstance(data, str) or not data.strip():
            continue
        name = str(lig.get('name') or f'ligand_{idx + 1}.sdf').strip()[:160]
        ext = str(lig.get('ext') or (Path(name).suffix.lstrip('.') or 'sdf'))[:12]
        items.append({
            'id': str(lig.get('id') or f'lig_{idx + 1}')[:80],
            'kind': 'ligand',
            'name': name,
            'out_name': _stem_prepared_name(name, 'sdf'),
            'status': 'queued',
            'stats': None,
            'steps': [],
            'warnings': [],
            'error': None,
            'duration_sec': None,
            'prepared_data': None,
            'worker_payload': {
                'mode': 'ligand',
                'ligand_data': data,
                'ligand_ext': ext,
                'ph': float(lig_opts.get('ph', 7.4)),
                'desalt': bool(lig_opts.get('desalt', True)),
                'standardize': bool(lig_opts.get('standardize', True)),
                'protonate': bool(lig_opts.get('protonate', True)),
                'generate_3d': bool(lig_opts.get('generate_3d', False)),
                'minimize': bool(lig_opts.get('minimize', False)),
            },
        })

    if not items:
        raise HTTPException(422, 'Provide at least one receptor or ligand to prepare')
    if len(items) > MAX_BATCH_ITEMS:
        raise HTTPException(422, f'Batch preparation supports at most {MAX_BATCH_ITEMS} items per job')

    _prune_old_jobs()
    job_id = uuid.uuid4().hex[:12]
    job = {
        'job_id': job_id,
        'status': 'queued',
        'created_ts': time.monotonic(),
        'started_ts': None,
        'finished_ts': None,
        'current_item': None,
        'cancel_requested': False,
        'items': items,
        'logs': [f'[{_now_hms()}] Queued {len(items)} structure(s) for preparation.'],
    }
    _BATCH_JOBS[job_id] = job
    t = threading.Thread(target=_run_batch_job, args=(job_id, python_exe), daemon=True)
    _BATCH_THREADS[job_id] = t
    t.start()
    return _snapshot_job(job, include_data=False)


@router.get('/prep/batch/{job_id}')
async def prep_batch_status(job_id: str, include_data: bool = True):
    job = _BATCH_JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, 'Preparation batch job not found')
    return _snapshot_job(job, include_data=include_data)


@router.post('/prep/batch/{job_id}/cancel')
async def prep_batch_cancel(job_id: str, request: Request):
    write_guard(request)
    job = _BATCH_JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, 'Preparation batch job not found')
    if job['status'] in ('queued', 'running'):
        job['cancel_requested'] = True
        job['logs'].append(f'[{_now_hms()}] Cancel requested…')
    return _snapshot_job(job, include_data=False)
