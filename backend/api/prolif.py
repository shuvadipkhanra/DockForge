"""Isolated ProLIF runtime bridge (Stage 5).

Disabled by default unless GNINA_STUDIO_PROLIF_PYTHON points to an existing
executable Python interpreter. Never imports prolif inside gnina-studio.
"""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from fastapi import APIRouter, HTTPException, Request

from backend.api.engine_jobs import _confined_file, get_store
from backend.api.projects import bounded_body, decode_json, get_project, project_id, require_json, write_guard
from backend.engine.command import output_path
from collections import OrderedDict
from backend.core.compute_scheduler import scheduler
from backend.core.warm_worker import WarmWorkerError, WarmWorkerTimeout, warm_workers
from backend.engine.proc import SAFE_PATH

_PROLIF_CACHE: OrderedDict[tuple, dict] = OrderedDict()
_PROLIF_CACHE_MAX = 128
from backend.engine.store import STORAGE_ERRORS

router = APIRouter(tags=['ProLIF interaction analysis'])

ENV_PROLIF_PYTHON = 'GNINA_STUDIO_PROLIF_PYTHON'
ENV_PROLIF_TIMEOUT = 'GNINA_STUDIO_PROLIF_TIMEOUT_SECONDS'
DEFAULT_TIMEOUT = 120
TIMEOUT_RANGE = (1, 1800)
MAX_BODY = 24 * 1024 * 1024
MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_STDOUT_BYTES = 16 * 1024 * 1024
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
RECEPTOR_EXTS = ('.pdb', '.pdb.gz')
LIGAND_EXTS = ('.sdf', '.sdf.gz', '.mol', '.mol2', '.pdb')
WORKER_SCRIPT = Path(__file__).resolve().parent.parent / 'prolif_worker.py'


def _prolif_python(environ=None) -> Path | None:
    env = os.environ if environ is None else environ
    raw = env.get(ENV_PROLIF_PYTHON, '').strip()
    if not raw:
        return None
    if not os.path.isabs(raw):
        raise ValueError('GNINA_STUDIO_PROLIF_PYTHON must be an absolute path')
    try:
        exe = Path(raw).resolve(strict=True)
    except (OSError, RuntimeError):
        raise ValueError('Configured ProLIF Python executable not found') from None
    if not exe.is_file() or not os.access(exe, os.X_OK):
        raise ValueError('Configured ProLIF Python is not executable')
    return exe


def _prolif_timeout(environ=None) -> int:
    env = os.environ if environ is None else environ
    raw = env.get(ENV_PROLIF_TIMEOUT, str(DEFAULT_TIMEOUT)).strip()
    try:
        val = int(raw)
    except ValueError:
        raise ValueError('GNINA_STUDIO_PROLIF_TIMEOUT_SECONDS must be an integer') from None
    if not TIMEOUT_RANGE[0] <= val <= TIMEOUT_RANGE[1]:
        raise ValueError('GNINA_STUDIO_PROLIF_TIMEOUT_SECONDS out of range')
    return val


def _decode_structure(obj, role: str, allowed_exts: tuple[str, ...]) -> tuple[str, bytes]:
    if not isinstance(obj, dict) or set(obj) != {'name', 'data_base64'}:
        raise HTTPException(422, f'{role} must be an object with name and data_base64')
    name, payload = obj['name'], obj['data_base64']
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise HTTPException(422, f'{role} name is invalid')
    lower = name.lower()
    ext = next((e for e in sorted(allowed_exts, key=len, reverse=True) if lower.endswith(e)), None)
    if ext is None:
        raise HTTPException(422, f'{role} must end with one of: ' + ', '.join(allowed_exts))
    if not isinstance(payload, str):
        raise HTTPException(422, f'{role} data_base64 must be a string')
    try:
        data = base64.b64decode(payload, validate=True)
    except (ValueError, TypeError):
        raise HTTPException(422, f'{role} data_base64 is not valid base64') from None
    if not data or len(data) > MAX_FILE_BYTES:
        raise HTTPException(422, f'{role} size out of range')
    if ext.endswith('.gz') and data[:2] != b'\x1f\x8b':
        raise HTTPException(422, f'{role} is not valid gzip data')
    return ext, data


def _run_worker(python_exe: Path, rec_path: Path, lig_path: Path, pose_index: int | None, timeout: int, work_dir: Path, include_diagrams: bool = True, max_poses: int | None = None, cutoff_angstrom: float | None = None) -> dict:
    argv = [str(python_exe), '-E', '-B', str(WORKER_SCRIPT), '--receptor', str(rec_path), '--ligands', str(lig_path)]
    if pose_index is not None:
        argv += ['--pose-index', str(pose_index)]
    if not include_diagrams:
        argv += ['--no-diagrams']
    if max_poses is not None:
        argv += ['--max-poses', str(max_poses)]
    if cutoff_angstrom is not None:
        argv += ['--cutoff', str(cutoff_angstrom)]
    use_cache = getattr(subprocess.run, '__module__', '') == 'subprocess'
    cache_key = None
    if use_cache:
        try:
            rec_h = hashlib.blake2b(rec_path.read_bytes(), digest_size=16).digest()
            lig_h = hashlib.blake2b(lig_path.read_bytes(), digest_size=16).digest()
            cache_key = (str(python_exe), rec_h, lig_h, pose_index, bool(include_diagrams), max_poses, cutoff_angstrom)
            cached = _PROLIF_CACHE.get(cache_key)
            if cached is not None:
                _PROLIF_CACHE.move_to_end(cache_key)
                return cached
        except OSError:
            cache_key = None
    env = {'PATH': SAFE_PATH, 'HOME': str(work_dir), 'LANG': 'C.UTF-8'}
    if use_cache:
        try:
            parsed = warm_workers.call(
                "interactions",
                python_exe,
                WORKER_SCRIPT,
                {
                    'receptor': str(rec_path),
                    'ligands': str(lig_path),
                    'pose_index': pose_index,
                    'no_diagrams': not include_diagrams,
                    'max_poses': max_poses,
                    'cutoff_angstrom': cutoff_angstrom,
                },
                env={'PATH': SAFE_PATH, 'LANG': 'C.UTF-8'},
                timeout=timeout,
                max_bytes=MAX_STDOUT_BYTES,
            )
        except WarmWorkerTimeout:
            raise HTTPException(504, 'ProLIF interaction analysis timed out') from None
        except OSError:
            raise HTTPException(503, 'ProLIF worker could not be started') from None
        except WarmWorkerError as exc:
            raise HTTPException(422, f'ProLIF worker error: {exc}') from None
        if not isinstance(parsed, dict):
            raise HTTPException(502, 'ProLIF worker returned malformed JSON')
        if cache_key is not None:
            _PROLIF_CACHE[cache_key] = parsed
            if len(_PROLIF_CACHE) > _PROLIF_CACHE_MAX:
                _PROLIF_CACHE.popitem(last=False)
        return parsed
    try:
        done = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            check=False,
            shell=False,
            cwd=str(work_dir),
            env=env,
            **scheduler.pin_kwargs("interactions", subprocess.run),
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, 'ProLIF interaction analysis timed out') from None
    except OSError:
        raise HTTPException(503, 'ProLIF worker could not be started') from None

    if done.returncode != 0:
        err_line = done.stderr.decode('utf-8', errors='replace').strip().splitlines()
        msg = err_line[-1][:240] if err_line else 'ProLIF analysis failed'
        raise HTTPException(422, f'ProLIF worker error: {msg}')
    if len(done.stdout) > MAX_STDOUT_BYTES:
        raise HTTPException(413, 'ProLIF output exceeds maximum size')
    try:
        parsed = json.loads(done.stdout.decode('utf-8'))
        if cache_key is not None and isinstance(parsed, dict):
            _PROLIF_CACHE[cache_key] = parsed
            if len(_PROLIF_CACHE) > _PROLIF_CACHE_MAX:
                _PROLIF_CACHE.popitem(last=False)
        return parsed
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(502, 'ProLIF worker returned malformed JSON') from None


@router.get('/prolif/status')
def prolif_status():
    try:
        exe = _prolif_python()
        _prolif_timeout()
    except ValueError as exc:
        return {'configured': False, 'detail': str(exc)}
    if exe is None:
        return {'configured': False, 'detail': 'ProLIF runtime is disabled; set GNINA_STUDIO_PROLIF_PYTHON to enable.'}
    return {'configured': True, 'detail': 'ProLIF isolated subprocess runtime configured'}


@router.post('/prolif/analyze')
async def analyze_prolif(request: Request):
    write_guard(request)
    require_json(request)
    try:
        python_exe = _prolif_python()
        timeout = _prolif_timeout()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None
    if python_exe is None:
        raise HTTPException(503, 'ProLIF runtime is disabled; set GNINA_STUDIO_PROLIF_PYTHON to enable.')

    body = await bounded_body(request, MAX_BODY, 'ProLIF request too large')
    try:
        payload = decode_json(body)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Request is not valid JSON') from None
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Request must be a JSON object')

    allowed_keys = {'receptor', 'ligands', 'job_id', 'project_id', 'pose_index', 'include_diagrams', 'max_poses', 'cutoff_angstrom'}
    if set(payload) - allowed_keys:
        raise HTTPException(422, 'Unsupported field in ProLIF request')

    pose_index = payload.get('pose_index')
    if pose_index is not None:
        if isinstance(pose_index, bool) or not isinstance(pose_index, int) or not 1 <= pose_index <= 1000:
            raise HTTPException(422, 'pose_index must be an integer between 1 and 1000')
    include_diagrams = payload.get('include_diagrams', True)
    if not isinstance(include_diagrams, bool):
        raise HTTPException(422, 'include_diagrams must be a boolean')
    max_poses = payload.get('max_poses')
    if max_poses is not None:
        if isinstance(max_poses, bool) or not isinstance(max_poses, int) or not 1 <= max_poses <= 100:
            raise HTTPException(422, 'max_poses must be an integer between 1 and 100')
    cutoff_angstrom = payload.get('cutoff_angstrom')
    if cutoff_angstrom is not None:
        if isinstance(cutoff_angstrom, bool) or not isinstance(cutoff_angstrom, (int, float)) or not 2.5 <= float(cutoff_angstrom) <= 8.0:
            raise HTTPException(422, 'cutoff_angstrom must be a number between 2.5 and 8.0')
        cutoff_angstrom = round(float(cutoff_angstrom), 2)

    has_job = payload.get('job_id') is not None
    has_direct = payload.get('receptor') is not None or payload.get('ligands') is not None
    if has_job == has_direct:
        raise HTTPException(422, 'Provide either (job_id + project_id) or (receptor + ligands)')

    def _execute():
        with tempfile.TemporaryDirectory(prefix='gnina-prolif-') as tmp:
            work_dir = Path(tmp)
            if has_job:
                jid = project_id(payload.get('job_id'))
                pid = project_id(payload.get('project_id'))
                store = get_store(request)
                try:
                    record = store.get(jid)
                except STORAGE_ERRORS:
                    raise HTTPException(503, 'Engine storage unavailable or invalid') from None
                if record is None:
                    raise HTTPException(404, 'Engine job not found')
                if record['status'] != 'succeeded' or not record.get('output'):
                    raise HTTPException(409, f"Engine job output not available in status '{record['status']}'")
                job_pid = (record.get('spec') or {}).get('project_id')
                if not job_pid or job_pid != pid:
                    raise HTTPException(409, 'Engine job is not associated with the requested project')
                get_project(pid)

                job_dir = store._job_dir(jid)
                rec_stored = (record.get('inputs') or {}).get('receptor', {}).get('stored_name')
                if not rec_stored:
                    raise HTTPException(409, 'Receptor input missing from job record')
                rec_path = _confined_file(job_dir, ('inputs', rec_stored))
                lig_path = _confined_file(job_dir, ('output', output_path(job_dir).name))
                if hashlib.sha256(lig_path.read_bytes()).hexdigest() != record['output']['sha256']:
                    raise HTTPException(409, 'Docked output archive failed checksum verification')
                result = _run_worker(python_exe, rec_path, lig_path, pose_index, timeout, work_dir, include_diagrams=include_diagrams, max_poses=max_poses, cutoff_angstrom=cutoff_angstrom)
                result['job_id'] = jid
                result['project_id'] = pid
                result['association_verified'] = True
                return result

            rec_ext, rec_bytes = _decode_structure(payload.get('receptor'), 'receptor', RECEPTOR_EXTS)
            lig_ext, lig_bytes = _decode_structure(payload.get('ligands'), 'ligands', LIGAND_EXTS)
            rec_path = work_dir / f'receptor{rec_ext}'
            lig_path = work_dir / f'ligands{lig_ext}'
            rec_path.write_bytes(rec_bytes)
            lig_path.write_bytes(lig_bytes)
            return _run_worker(python_exe, rec_path, lig_path, pose_index, timeout, work_dir, include_diagrams=include_diagrams, max_poses=max_poses, cutoff_angstrom=cutoff_angstrom)

    return await asyncio.to_thread(_execute)
