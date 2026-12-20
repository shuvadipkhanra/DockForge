"""Protein & Ligand Preparation endpoints (isolated subprocess worker)."""
import asyncio
import json
from pathlib import Path
import subprocess

from fastapi import APIRouter, HTTPException, Request

from backend.api.projects import bounded_body, decode_json, require_json, write_guard
from backend.api.prolif import _prolif_python
from backend.engine.proc import SAFE_PATH

router = APIRouter(tags=['Structure Preparation'])

WORKER_SCRIPT = Path(__file__).resolve().parent.parent / 'prep_worker.py'
MAX_BODY = 16 * 1024 * 1024
MAX_STDOUT_BYTES = 16 * 1024 * 1024
PREP_TIMEOUT = 120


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
