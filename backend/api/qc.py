from pydantic import BaseModel, Field
import os
"""Scientific QC endpoints (pre-docking input checks and post-docking pose validation)."""
import asyncio
import json
from pathlib import Path
import subprocess

from fastapi import APIRouter, HTTPException, Request
import threading
from fastapi.responses import JSONResponse, PlainTextResponse
from backend.api.projects import project_id as validate_project_id
from backend.engine.redock_calibrate import (
    CalibrationError,
    RedockCalibrationStore,
    export_calibration_csv, export_pymol_overlay,
    make_engine_dock_fn,
)

from backend.api.projects import bounded_body, decode_json, require_json, write_guard
from backend.api.prolif import _prolif_python
from backend.engine.proc import SAFE_PATH
from backend.engine.validation_metrics import compute_enrichment

router = APIRouter(tags=['Scientific QC'])

WORKER_SCRIPT = Path(__file__).resolve().parent.parent / 'qc_worker.py'
MAX_BODY = 16 * 1024 * 1024
MAX_STDOUT_BYTES = 2 * 1024 * 1024
QC_TIMEOUT = 30


def _run_qc_worker(python_exe: Path, payload: dict) -> dict:
    argv = [str(python_exe), '-E', '-B', str(WORKER_SCRIPT)]
    env = {'PATH': SAFE_PATH, 'LANG': 'C.UTF-8'}
    raw = json.dumps(payload).encode('utf-8')
    try:
        done = subprocess.run(
            argv, input=raw, capture_output=True, timeout=QC_TIMEOUT,
            check=False, shell=False, env=env,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, 'Scientific QC timed out') from None
    except OSError:
        raise HTTPException(503, 'Scientific QC worker could not be started') from None

    if done.returncode != 0:
        err_lines = done.stderr.decode('utf-8', errors='replace').strip().splitlines()
        msg = err_lines[-1][:240] if err_lines else 'Scientific QC failed'
        raise HTTPException(422, f'Scientific QC worker error: {msg}')
    if len(done.stdout) > MAX_STDOUT_BYTES:
        raise HTTPException(413, 'Scientific QC output exceeds maximum size')
    try:
        parsed = json.loads(done.stdout.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(502, 'Scientific QC worker returned malformed JSON') from None
    if not isinstance(parsed, dict):
        raise HTTPException(502, 'Scientific QC worker returned unexpected payload')
    return parsed


def _require_qc_python() -> Path:
    try:
        python_exe = _prolif_python()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None
    if python_exe is None:
        raise HTTPException(503, 'Scientific QC runtime is disabled; set GNINA_STUDIO_PROLIF_PYTHON to enable.')
    return python_exe


@router.post('/qc/inputs')
async def qc_inputs(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_qc_python()
    raw = await bounded_body(request, MAX_BODY, 'QC input request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    rec = payload.get('receptor_pdb')
    lig = payload.get('ligand_data')
    if not (isinstance(rec, str) and rec.strip()) and not (isinstance(lig, str) and lig.strip()):
        raise HTTPException(422, 'Provide receptor_pdb and/or ligand_data')
    worker_payload = {
        'mode': 'inputs',
        'receptor_pdb': rec if isinstance(rec, str) else '',
        'ligand_data': lig if isinstance(lig, str) else '',
        'ligand_ext': str(payload.get('ligand_ext') or 'sdf')[:12],
    }
    return await asyncio.to_thread(_run_qc_worker, python_exe, worker_payload)


@router.post('/qc/pose')
async def qc_pose(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_qc_python()
    raw = await bounded_body(request, MAX_BODY, 'QC pose request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    rec = payload.get('receptor_pdb')
    pose = payload.get('pose_data')
    if not isinstance(rec, str) or not rec.strip() or not isinstance(pose, str) or not pose.strip():
        raise HTTPException(422, 'receptor_pdb and pose_data are required')
    worker_payload = {
        'mode': 'pose',
        'receptor_pdb': rec,
        'pose_data': pose,
        'pose_ext': str(payload.get('pose_ext') or 'sdf')[:12],
        'reference_data': payload.get('reference_data') if isinstance(payload.get('reference_data'), str) else '',
        'reference_ext': str(payload.get('reference_ext') or 'mol2')[:12],
    }
    return await asyncio.to_thread(_run_qc_worker, python_exe, worker_payload)


@router.post('/qc/descriptors')
async def qc_descriptors(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_qc_python()
    raw = await bounded_body(request, MAX_BODY, 'QC descriptors request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    ligands = payload.get('ligands')
    if not isinstance(ligands, list) or not ligands:
        raise HTTPException(422, 'ligands must be a non-empty list')
    cleaned = []
    for item in ligands[:500]:
        if not isinstance(item, dict):
            continue
        lid = str(item.get('id') or '').strip()[:120]
        data = item.get('data')
        if lid and isinstance(data, str) and data.strip():
            cleaned.append({
                'id': lid,
                'data': data,
                'ext': str(item.get('ext') or 'sdf')[:12],
            'affinity_kcal': item.get('affinity_kcal', item.get('affinity', item.get('energy'))),
            })
    if not cleaned:
        raise HTTPException(422, 'Provide at least one valid ligand entry')
    return await asyncio.to_thread(_run_qc_worker, python_exe, {'mode': 'descriptors', 'ligands': cleaned})


@router.post('/qc/rmsd-batch')
async def qc_rmsd_batch(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_qc_python()
    raw = await bounded_body(request, MAX_BODY, 'QC RMSD batch request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    ref = payload.get('reference_data')
    if not isinstance(ref, str) or not ref.strip():
        raise HTTPException(422, 'reference_data is required')
    poses = payload.get('poses')
    if not isinstance(poses, list) or not poses:
        raise HTTPException(422, 'poses must be a non-empty list')
    cleaned = []
    for item in poses[:500]:
        if not isinstance(item, dict):
            continue
        pid = str(item.get('id') or '').strip()[:120]
        data = item.get('data')
        if pid and isinstance(data, str) and data.strip():
            cleaned.append({
                'id': pid,
                'data': data,
                'ext': str(item.get('ext') or 'sdf')[:12],
            })
    if not cleaned:
        raise HTTPException(422, 'Provide at least one valid pose entry')
    worker_payload = {
        'mode': 'rmsd_batch',
        'reference_data': ref,
        'reference_ext': str(payload.get('reference_ext') or 'mol2')[:12],
        'poses': cleaned,
    }
    return await asyncio.to_thread(_run_qc_worker, python_exe, worker_payload)


@router.post('/qc/redock-bench')
async def qc_redock_bench(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_qc_python()
    raw = await bounded_body(request, MAX_BODY, 'QC re-docking bench request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    ref = payload.get('reference_data')
    if not isinstance(ref, str) or not ref.strip():
        raise HTTPException(422, 'reference_data is required')
    poses = payload.get('poses')
    if not isinstance(poses, list) or not poses:
        raise HTTPException(422, 'poses must be a non-empty list')
    cleaned = []
    for idx, item in enumerate(poses[:500]):
        if not isinstance(item, dict):
            continue
        pid = str(item.get('id') or f'pose_{idx + 1}').strip()[:120]
        data = item.get('data')
        if pid and isinstance(data, str) and data.strip():
            entry = {
                'id': pid,
                'label': str(item.get('label') or pid).strip()[:120],
                'data': data,
                'ext': str(item.get('ext') or 'sdf')[:12],
            }
            if isinstance(item.get('score'), (int, float)):
                entry['score'] = float(item['score'])
            cleaned.append(entry)
    if not cleaned:
        raise HTTPException(422, 'Provide at least one valid pose entry')
    cutoff = payload.get('cutoff_angstrom', 2.0)
    try:
        cutoff_val = max(1.0, min(5.0, float(cutoff)))
    except (TypeError, ValueError):
        cutoff_val = 2.0
    worker_payload = {
        'mode': 'redock_bench',
        'bench_name': str(payload.get('bench_name') or 'Cognate Re-Docking Bench')[:120],
        'reference_data': ref,
        'reference_ext': str(payload.get('reference_ext') or 'mol2')[:12],
        'cutoff_angstrom': cutoff_val,
        'poses': cleaned,
    }
    rec_data = payload.get('receptor_data')
    if isinstance(rec_data, str) and rec_data.strip():
        worker_payload['receptor_data'] = rec_data
    return await asyncio.to_thread(_run_qc_worker, python_exe, worker_payload)


@router.post('/qc/unbiased-conformer')
async def qc_unbiased_conformer(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_qc_python()
    raw = await bounded_body(request, MAX_BODY, 'Unbiased conformer request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')
    lig = payload.get('ligand_data')
    if not isinstance(lig, str) or not lig.strip():
        raise HTTPException(422, 'ligand_data is required')
    try:
        seed = int(payload.get('seed', 42))
    except (TypeError, ValueError):
        seed = 42
    worker_payload = {
        'mode': 'unbiased_conformer',
        'ligand_data': lig,
        'ligand_ext': str(payload.get('ligand_ext') or 'sdf')[:12],
        'seed': seed,
    }
    return await asyncio.to_thread(_run_qc_worker, python_exe, worker_payload)


def _get_calibration_store(request: Request) -> RedockCalibrationStore:
    store = getattr(request.app.state, 'redock_calibration_store', None)
    if store is None:
        screening = getattr(request.app.state, 'screening_store', None)
        engine_jobs = getattr(request.app.state, 'engine_jobs', None)
        if screening is not None and hasattr(screening, 'db_path'):
            base_dir = Path(screening.db_path).parent
        elif engine_jobs is not None and hasattr(engine_jobs, 'workspace'):
            base_dir = Path(engine_jobs.workspace)
        else:
            base_dir = Path.cwd() / '.dockforge_state'
        store = RedockCalibrationStore(base_dir / 'redock_calibrations.sqlite3')
        request.app.state.redock_calibration_store = store
    return store


@router.post('/qc/redock-calibrate', status_code=201)
async def create_redock_calibration(request: Request):
    write_guard(request)
    require_json(request)
    python_exe = _require_qc_python()
    engine_jobs = getattr(request.app.state, 'engine_jobs', None)
    if engine_jobs is None:
        raise HTTPException(503, 'Docking engine store is not initialized')
    raw = await bounded_body(request, MAX_BODY, 'Re-docking calibration request exceeds maximum size')
    payload = decode_json(raw)
    cal_store = _get_calibration_store(request)
    try:
        rec, runtime_inputs = await asyncio.to_thread(cal_store.create_calibration, payload)
    except CalibrationError as exc:
        raise HTTPException(422, str(exc)) from None

    dock_fn = make_engine_dock_fn(engine_jobs)
    qc_fn = lambda wp: _run_qc_worker(python_exe, wp)

    t = threading.Thread(
        target=cal_store.execute_calibration,
        args=(rec['id'], runtime_inputs),
        kwargs={'dock_fn': dock_fn, 'qc_fn': qc_fn},
        daemon=True,
    )
    t.start()
    return rec


@router.get('/qc/redock-calibrate')
def list_redock_calibrations(request: Request, project_id_filter: str | None = None):
    raw_pid = request.query_params.get('project_id') if project_id_filter is None else project_id_filter
    if raw_pid is not None:
        validate_project_id(raw_pid)
    cal_store = _get_calibration_store(request)
    return {'calibrations': cal_store.list(project_id=raw_pid)}


@router.get('/qc/redock-calibrate/{calibration_id}')
def get_redock_calibration(calibration_id: str, request: Request):
    validate_project_id(calibration_id)
    cal_store = _get_calibration_store(request)
    rec = cal_store.get(calibration_id)
    if rec is None:
        raise HTTPException(404, 'Re-docking calibration not found')
    return rec


@router.get('/qc/redock-calibrate/{calibration_id}/report.json')
def export_redock_calibration_json(calibration_id: str, request: Request):
    validate_project_id(calibration_id)
    cal_store = _get_calibration_store(request)
    rec = cal_store.get(calibration_id)
    if rec is None:
        raise HTTPException(404, 'Re-docking calibration not found')
    return JSONResponse(
        content=rec,
        headers={'Content-Disposition': f'attachment; filename="dockforge_redock_calibration_{calibration_id[:8]}.json"'},
    )


@router.get('/qc/redock-calibrate/{calibration_id}/report.csv')
def export_redock_calibration_csv(calibration_id: str, request: Request):
    validate_project_id(calibration_id)
    cal_store = _get_calibration_store(request)
    rec = cal_store.get(calibration_id)
    if rec is None:
        raise HTTPException(404, 'Re-docking calibration not found')
    return PlainTextResponse(
        export_calibration_csv(rec),
        media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="dockforge_redock_calibration_{calibration_id[:8]}.csv"'},
    )


@router.get('/qc/redock-calibrate/{calibration_id}/overlay.pml')
def export_redock_calibration_pml(calibration_id: str, request: Request):
    validate_project_id(calibration_id)
    cal_store = _get_calibration_store(request)
    rec = cal_store.get(calibration_id)
    if rec is None:
        raise HTTPException(404, 'Re-docking calibration not found')
    engine_jobs = getattr(request.app.state, 'engine_jobs', None)
    try:
        pml_text = export_pymol_overlay(rec, engine_jobs)
    except CalibrationError as exc:
        raise HTTPException(404, str(exc)) from None
    return PlainTextResponse(
        pml_text,
        media_type='text/plain; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="dockforge_overlay_{calibration_id[:8]}.pml"'},
    )


@router.post('/qc/enrichment')
async def qc_enrichment(request: Request):
    write_guard(request)
    require_json(request)
    body = await bounded_body(request, MAX_BODY, 'Enrichment request too large')
    try:
        payload = decode_json(body)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Request is not valid JSON') from None
    if not isinstance(payload, dict) or not isinstance(payload.get('pairs'), list):
        raise HTTPException(422, 'pairs must be a JSON list of {name, score, target} objects')
    higher_is_better = bool(payload.get('higher_is_better', True))
    mode = str(payload.get('mode') or 'auto')
    try:
        alpha = float(payload.get('alpha', 20.0))
        return compute_enrichment(payload['pairs'], higher_is_better=higher_is_better, mode=mode, alpha=alpha)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


class AtomDockExplainRequest(BaseModel):
    receptor_pdb: str = Field(..., min_length=10)
    ligand_data: str = Field(..., min_length=10)
    ligand_ext: str = Field(default='sdf', max_length=12)
    pose_index: int = Field(default=1, ge=1, le=500)
    max_distance: float | None = Field(default=5.0, ge=2.0, le=15.0)
    include_html: bool = Field(default=False)
    title: str = Field(default='DockForge Pose', max_length=160)
    receptor_name: str = Field(default='receptor', max_length=120)
    ligand_name: str = Field(default='ligand', max_length=120)


def _resolve_atomdock_python() -> str | None:
    env_py = os.environ.get('GNINA_STUDIO_ATOMDOCK_PYTHON', '').strip()
    if env_py and Path(env_py).is_file():
        return env_py
    default_py = Path.home() / 'miniconda3' / 'envs' / 'dock-exp' / 'bin' / 'python'
    if default_py.is_file():
        return str(default_py)
    return None


@router.post('/qc/atomdock-explain')
def qc_atomdock_explain(body: AtomDockExplainRequest):
    """Run isolated AtomDockExplain per-residue and per-atom energy attribution."""
    py = _resolve_atomdock_python()
    if not py:
        raise HTTPException(
            status_code=503,
            detail='AtomDockExplain runtime not configured (set GNINA_STUDIO_ATOMDOCK_PYTHON).',
        )
    worker = Path(__file__).resolve().parent.parent / 'atomdock_worker.py'
    if not worker.is_file():
        raise HTTPException(status_code=500, detail='atomdock_worker.py not found.')
    payload = body.model_dump()
    try:
        proc = subprocess.run(
            [py, str(worker)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail='AtomDockExplain timed out after 45s.')
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or 'AtomDockExplain failed').strip()
        raise HTTPException(status_code=422, detail=err[-500:])
    try:
        return json.loads(proc.stdout)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'Invalid AtomDockExplain JSON: {exc}')
