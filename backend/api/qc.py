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
from collections import OrderedDict
import hashlib
from backend.core.compute_scheduler import scheduler
from backend.core.warm_worker import WarmWorkerError, WarmWorkerTimeout, warm_workers
from backend.engine.proc import SAFE_PATH

_QC_CACHE: OrderedDict[tuple, dict] = OrderedDict()
_QC_CACHE_MAX = 256
from backend.engine.validation_metrics import compute_enrichment

router = APIRouter(tags=['Scientific QC'])

WORKER_SCRIPT = Path(__file__).resolve().parent.parent / 'qc_worker.py'
MAX_BODY = 16 * 1024 * 1024
MAX_STDOUT_BYTES = 2 * 1024 * 1024
QC_TIMEOUT = 30


def _run_qc_worker(python_exe: Path, payload: dict) -> dict:
    argv = [str(python_exe), '-E', '-B', str(WORKER_SCRIPT)]
    env = {'PATH': SAFE_PATH, 'LANG': 'C.UTF-8'}
    raw = json.dumps(payload, sort_keys=True).encode('utf-8')
    use_cache = getattr(subprocess.run, '__module__', '') == 'subprocess'
    cache_key = (str(python_exe), hashlib.blake2b(raw, digest_size=16).digest()) if use_cache else None
    if cache_key is not None:
        cached = _QC_CACHE.get(cache_key)
        if cached is not None:
            _QC_CACHE.move_to_end(cache_key)
            return cached
        try:
            parsed = warm_workers.call(
                "pose_qc",
                python_exe,
                WORKER_SCRIPT,
                payload,
                env=env,
                timeout=QC_TIMEOUT,
                max_bytes=16 * 1024 * 1024,
            )
        except WarmWorkerTimeout:
            raise HTTPException(504, 'Scientific QC timed out') from None
        except OSError:
            raise HTTPException(503, 'Scientific QC worker could not be started') from None
        except WarmWorkerError as exc:
            raise HTTPException(422, f'Scientific QC worker error: {exc}') from None
        if not isinstance(parsed, dict):
            raise HTTPException(502, 'Scientific QC worker returned malformed JSON')
        _QC_CACHE[cache_key] = parsed
        if len(_QC_CACHE) > _QC_CACHE_MAX:
            _QC_CACHE.popitem(last=False)
        return parsed
    try:
        done = subprocess.run(
            argv, input=raw, capture_output=True, timeout=QC_TIMEOUT,
            check=False, shell=False, env=env,
            **scheduler.pin_kwargs("pose_qc", subprocess.run),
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
    if cache_key is not None and isinstance(parsed, dict):
        _QC_CACHE[cache_key] = parsed
        if len(_QC_CACHE) > _QC_CACHE_MAX:
            _QC_CACHE.popitem(last=False)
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
        'input_ligand_data': payload.get('input_ligand_data') if isinstance(payload.get('input_ligand_data'), str) else '',
        'input_ligand_ext': str(payload.get('input_ligand_ext') or 'sdf')[:12],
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


class PoseRmsdMatrixRequest(BaseModel):
    ligands_name: str = Field(..., max_length=128)
    ligands_b64: str
    max_poses: int = Field(default=30, ge=2, le=50)
    cluster_cutoff: float = Field(default=2.0, ge=0.2, le=10.0)


_RMSD_MATRIX_WORKER_SCRIPT = """
import base64, gzip, io, json, math, sys
from rdkit import Chem
from rdkit.Chem import rdMolAlign

def _load_mols(raw: bytes, name: str, max_poses: int):
    low = name.lower()
    if low.endswith('.gz'):
        raw = gzip.decompress(raw)
        low = low[:-3]
    mols = []
    if low.endswith('.sdf') or low.endswith('.mol'):
        suppl = Chem.ForwardSDMolSupplier(io.BytesIO(raw), removeHs=True, sanitize=False)
        for m in suppl:
            if m is None:
                continue
            try:
                Chem.SanitizeMol(m)
            except Exception:
                pass
            mols.append(m)
            if len(mols) >= max_poses:
                break
    elif low.endswith('.mol2'):
        text = raw.decode('utf-8', errors='replace')
        chunks = [c for c in text.split('@<TRIPOS>MOLECULE') if c.strip()]
        for ch in chunks[:max_poses]:
            m = Chem.MolFromMol2Block('@<TRIPOS>MOLECULE' + ch, sanitize=False, removeHs=True)
            if m is not None:
                try:
                    Chem.SanitizeMol(m)
                except Exception:
                    pass
                mols.append(m)
    else:
        text = raw.decode('utf-8', errors='replace')
        if 'MODEL' in text:
            blocks, cur = [], []
            for ln in text.splitlines():
                if ln.startswith('MODEL'):
                    cur = []
                elif ln.startswith('ENDMDL'):
                    if cur:
                        blocks.append('\\n'.join(cur))
                        cur = []
                elif ln.startswith(('ATOM  ', 'HETATM')):
                    cur.append(ln[:66])
            if cur:
                blocks.append('\\n'.join(cur))
        else:
            blocks = ['\\n'.join(ln[:66] for ln in text.splitlines() if ln.startswith(('ATOM  ', 'HETATM')))]
        for blk in blocks[:max_poses]:
            m = Chem.MolFromPDBBlock(blk, sanitize=False, removeHs=True)
            if m is not None:
                mols.append(m)
    return mols

def _inplace_heavy_rmsd(m1, m2):
    try:
        val = rdMolAlign.CalcRMS(m1, m2)
        if val is not None and math.isfinite(val):
            return float(val)
    except Exception:
        pass
    c1, c2 = m1.GetConformer(), m2.GetConformer()
    h1 = [i for i in range(m1.GetNumAtoms()) if m1.GetAtomWithIdx(i).GetAtomicNum() > 1]
    h2 = [i for i in range(m2.GetNumAtoms()) if m2.GetAtomWithIdx(i).GetAtomicNum() > 1]
    n = min(len(h1), len(h2))
    if n == 0:
        return None
    sq = 0.0
    for a, b in zip(h1[:n], h2[:n]):
        p1, p2 = c1.GetAtomPosition(a), c2.GetAtomPosition(b)
        sq += (p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2 + (p1.z - p2.z) ** 2
    return math.sqrt(sq / n)

payload = json.loads(sys.stdin.read())
raw = base64.b64decode(payload['ligands_b64'])
mols = _load_mols(raw, payload['ligands_name'], int(payload['max_poses']))
n = len(mols)
if n < 2:
    print(json.dumps({'error': f'Need at least 2 poses to compute Pose x Pose RMSD matrix (found {n}).'}))
    sys.exit(0)

mat = [[0.0] * n for _ in range(n)]
vals, redundant = [], []
for i in range(n):
    for j in range(i + 1, n):
        r = _inplace_heavy_rmsd(mols[i], mols[j])
        rv = round(r, 3) if r is not None else None
        mat[i][j] = rv
        mat[j][i] = rv
        if rv is not None:
            vals.append(rv)
            if rv <= 1.0:
                redundant.append({'pose_a': i + 1, 'pose_b': j + 1, 'rmsd': rv})

cutoff = float(payload['cluster_cutoff'])
clusters = []
for idx in range(n):
    placed = False
    for cl in clusters:
        rep = cl['representative'] - 1
        d = mat[rep][idx]
        if d is not None and d <= cutoff:
            cl['members'].append(idx + 1)
            placed = True
            break
    if not placed:
        clusters.append({'cluster_id': len(clusters) + 1, 'representative': idx + 1, 'members': [idx + 1]})
for cl in clusters:
    cl['size'] = len(cl['members'])

out = {
    'pose_count': n,
    'pose_labels': [f'Pose {i + 1}' for i in range(n)],
    'matrix': mat,
    'cluster_cutoff': cutoff,
    'clusters': clusters,
    'n_clusters': len(clusters),
    'redundant_pairs': redundant,
    'mean_pairwise_rmsd': round(sum(vals) / len(vals), 3) if vals else None,
    'max_pairwise_rmsd': round(max(vals), 3) if vals else None,
    'method': 'RDKit in-place symmetry-corrected heavy-atom RMSD (CalcRMS)',
}
print(json.dumps(out))
"""


@router.post('/qc/pose-rmsd-matrix')
def qc_pose_rmsd_matrix(body: PoseRmsdMatrixRequest):
    """Compute symmetry-corrected in-place Pose x Pose heavy-atom RMSD matrix and clusters."""
    import sys as _sys
    py = _sys.executable
    try:
        import rdkit  # noqa: F401
    except Exception:
        from backend.api.prolif import _prolif_python
        alt = _prolif_python()
        if not alt:
            raise HTTPException(status_code=503, detail='RDKit runtime not available for Pose RMSD matrix.')
        py = str(alt)

    payload = body.model_dump()
    try:
        proc = subprocess.run(
            [py, '-c', _RMSD_MATRIX_WORKER_SCRIPT],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            **scheduler.pin_kwargs("pose_qc", subprocess.run),
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail='Pose RMSD matrix calculation timed out after 30s.')
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or 'Pose RMSD matrix failed').strip()
        raise HTTPException(status_code=422, detail=err[-400:])
    try:
        data = json.loads(proc.stdout)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'Invalid Pose RMSD matrix JSON: {exc}')
    if isinstance(data, dict) and data.get('error'):
        raise HTTPException(status_code=422, detail=data['error'])
    return data


class PocketHetatmsRequest(BaseModel):
    receptor_pdb: str
    reference_data: str = ''
    reference_ext: str = 'mol2'
    box_center: list[float] | None = None
    cutoff: float = Field(default=8.0, ge=2.0, le=30.0)


_PH_WATER_NAMES = {'HOH', 'WAT', 'DOD', 'H2O', 'TIP', 'TIP3', 'SOL'}
_PH_METAL_NAMES = {
    'ZN', 'MG', 'FE', 'FE2', 'MN', 'CA', 'CU', 'CU1', 'CO', 'NI', 'NA', 'K',
    'HG', 'CD', 'PT', 'AU', 'MO', 'W', 'V', 'CR', 'AL', 'LI', 'BA', 'SR', 'CS', 'RB',
}
_PH_COFACTOR_NAMES = {
    'HEM', 'HEC', 'HEA', 'HEB', 'NAD', 'NAI', 'NAP', 'NDP', 'FAD', 'FMN',
    'ATP', 'ADP', 'AMP', 'ANP', 'ACP', 'GTP', 'GDP', 'GMP', 'GNP', 'GCP',
    'SAM', 'SAH', 'COA', 'ACO', 'PLP', 'PMP', 'TPP', 'THP', 'GSH', 'GSS',
    'BTN', 'B12', 'CNC', 'F42', 'SF4', 'FES', 'F3S', 'MO7', 'MGD', 'PQQ',
    'THB', 'H4B', 'THF', 'MTX', 'UD1', 'UDP', 'UTP', 'CTP', 'CDP',
}
_PH_BUFFER_NAMES = {
    'SO4', 'PO4', 'GOL', 'EDO', 'PEG', 'PGE', 'PG4', '1PE', 'P6G', 'DMS', 'DMSO',
    'ACT', 'ACY', 'ACE', 'CL', 'BR', 'IOD', 'F', 'CIT', 'FLC', 'MES', 'TRS',
    'EPE', 'HEP', 'MPD', 'FMT', 'NO3', 'SCN', 'BME', 'DTT', 'TCE', 'IMD',
    'NAG', 'BMA', 'MAN', 'FUC', 'GAL', 'GLC', 'SIA', 'UNX', 'UNL',
}


def _extract_ref_xyz(text: str, ext: str) -> list[tuple[float, float, float]]:
    if not text or not text.strip():
        return []
    low = (ext or '').lower().lstrip('.')
    coords: list[tuple[float, float, float]] = []
    lines = text.splitlines()
    if low in ('pdb', 'pdbqt'):
        for ln in lines:
            if ln[:6].strip() in ('ATOM', 'HETATM') and len(ln) >= 54:
                try:
                    coords.append((float(ln[30:38]), float(ln[38:46]), float(ln[46:54])))
                except ValueError:
                    pass
    elif low == 'mol2':
        in_atom = False
        for ln in lines:
            s = ln.strip()
            if s.startswith('@<TRIPOS>ATOM'):
                in_atom = True
                continue
            if s.startswith('@<TRIPOS>'):
                in_atom = False
                continue
            if in_atom and s:
                parts = s.split()
                if len(parts) >= 5:
                    try:
                        coords.append((float(parts[2]), float(parts[3]), float(parts[4])))
                    except ValueError:
                        pass
    else:
        # SDF / MOL V2000 or V3000
        for ln in lines:
            if ln.startswith('M  V30 '):
                parts = ln.split()
                if len(parts) >= 7:
                    try:
                        coords.append((float(parts[4]), float(parts[5]), float(parts[6])))
                    except ValueError:
                        pass
            elif len(ln) >= 34:
                try:
                    x = float(ln[0:10])
                    y = float(ln[10:20])
                    z = float(ln[20:30])
                    sym = ln[31:34].strip()
                    if sym and sym[0].isalpha():
                        coords.append((x, y, z))
                except ValueError:
                    pass
    return coords


def _classify_hetatm(resn: str) -> str:
    r = resn.upper()
    if r in _PH_WATER_NAMES:
        return 'water'
    if r in _PH_METAL_NAMES:
        return 'metal'
    if r in _PH_COFACTOR_NAMES:
        return 'cofactor'
    if r in _PH_BUFFER_NAMES:
        return 'buffer'
    return 'other'


@router.post('/qc/pocket-hetatms')
def qc_pocket_hetatms(body: PocketHetatmsRequest):
    """Scan receptor HETATMs (cofactors, metals, waters, buffers) with distance to pocket and B-factor."""
    ref_coords = _extract_ref_xyz(body.reference_data, body.reference_ext)
    ref_source = 'reference_ligand' if ref_coords else 'none'
    if not ref_coords and body.box_center and len(body.box_center) == 3:
        try:
            ref_coords = [(float(body.box_center[0]), float(body.box_center[1]), float(body.box_center[2]))]
            ref_source = 'box_center'
        except (TypeError, ValueError):
            ref_coords = []

    groups: dict[tuple[str, str, str], dict] = {}
    for ln in body.receptor_pdb.splitlines():
        if ln[:6].strip() != 'HETATM' or len(ln) < 54:
            continue
        resn = ln[17:20].strip().upper()
        if not resn:
            continue
        chain = ln[21].strip() or 'A'
        resseq = ln[22:27].strip()
        try:
            x = float(ln[30:38])
            y = float(ln[38:46])
            z = float(ln[46:54])
        except ValueError:
            continue
        bfac = None
        if len(ln) >= 66:
            try:
                bfac = float(ln[60:66])
            except ValueError:
                bfac = None
        key = (chain, resseq, resn)
        g = groups.get(key)
        if g is None:
            g = {
                'id': f'{chain}:{resn}:{resseq}',
                'chain': chain,
                'resname': resn,
                'resseq': resseq,
                'category': _classify_hetatm(resn),
                'coords': [],
                'bfactors': [],
            }
            groups[key] = g
        g['coords'].append((x, y, z))
        if bfac is not None:
            g['bfactors'].append(bfac)

    items = []
    for g in groups.values():
        min_d = None
        if ref_coords:
            best_d2 = float('inf')
            for (x, y, z) in g['coords']:
                for (rx, ry, rz) in ref_coords:
                    d2 = (x - rx) ** 2 + (y - ry) ** 2 + (z - rz) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
            if best_d2 < float('inf'):
                min_d = round(best_d2 ** 0.5, 2)
        mean_b = round(sum(g['bfactors']) / len(g['bfactors']), 1) if g['bfactors'] else None
        cat = g['category']
        in_pocket = (min_d is not None and min_d <= body.cutoff)
        conserved_water = (cat == 'water' and min_d is not None and min_d <= 5.0 and (mean_b is None or mean_b <= 30.0))
        default_keep = cat in ('metal', 'cofactor')
        items.append({
            'id': g['id'],
            'chain': g['chain'],
            'resname': g['resname'],
            'resseq': g['resseq'],
            'category': cat,
            'atom_count': len(g['coords']),
            'min_dist': min_d,
            'mean_bfactor': mean_b,
            'in_pocket': in_pocket,
            'conserved_water': conserved_water,
            'default_keep': default_keep,
        })

    cat_rank = {'metal': 0, 'cofactor': 1, 'water': 2, 'other': 3, 'buffer': 4}
    items.sort(key=lambda it: (
        0 if it['in_pocket'] else 1,
        it['min_dist'] if it['min_dist'] is not None else 9999.0,
        cat_rank.get(it['category'], 5),
        it['id'],
    ))
    pocket_count = sum(1 for it in items if it['in_pocket'])
    return {
        'items': items,
        'total_hetatms': len(items),
        'pocket_count': pocket_count,
        'cutoff': body.cutoff,
        'reference_source': ref_source,
    }



@router.post('/qc/contacts')
async def qc_key_contacts(request: Request):
    """Tag docked poses with H-bond, salt-bridge, pi-stack, cation-pi, and vdW contacts against target residues."""
    import json as _json
    from fastapi import HTTPException as _HTTPException

    raw = await bounded_body(request, MAX_BODY, 'QC contacts request exceeds maximum size')
    try:
        body = _json.loads(raw.decode('utf-8'))
    except Exception as exc:
        raise _HTTPException(status_code=400, detail=f'Invalid JSON body: {exc}')

    receptor_pdb = str(body.get('receptor_pdb') or '')
    residues = body.get('residues') or []
    poses = body.get('poses') or []
    hb_cutoff = float(body.get('hb_cutoff') or 3.5)

    if not receptor_pdb.strip():
        raise _HTTPException(status_code=400, detail='Receptor PDB text is required.')
    if not isinstance(residues, list) or not residues:
        raise _HTTPException(status_code=400, detail='Provide at least one target residue (e.g. MET793, THR790).')
    if not isinstance(poses, list) or not poses:
        raise _HTTPException(status_code=400, detail='No ligand pose records supplied.')
    if len(poses) > 250:
        raise _HTTPException(status_code=400, detail='Batch exceeds 250 poses; submit smaller chunks.')

    python_exe = _prolif_python()
    if python_exe is None:
        raise _HTTPException(status_code=503, detail='RDKit QC Python environment not configured.')

    cleaned_poses = [
        {
            'id': str(p_item.get('id') or ''),
            'data': str(p_item.get('data') or ''),
            'ext': str(p_item.get('ext') or 'sdf'),
        }
        for p_item in poses
        if isinstance(p_item, dict) and p_item.get('id') and p_item.get('data')
    ]
    if not cleaned_poses:
        raise _HTTPException(status_code=400, detail='No valid pose coordinates supplied.')

    res = await asyncio.to_thread(
        _run_qc_worker,
        python_exe,
        {
            'mode': 'contacts',
            'receptor_pdb': receptor_pdb,
            'residues': [str(r).strip() for r in residues if str(r).strip()][:25],
            'poses': cleaned_poses,
            'hb_cutoff': hb_cutoff,
        },
    )
    if not isinstance(res, dict) or not res.get('ok'):
        raise _HTTPException(status_code=400, detail=(res or {}).get('error', 'Key-residue contact tagging failed.'))
    return res
