"""Read-only 2D SMILES depiction bridge for FE02 gallery."""
import asyncio
import json
from pathlib import Path
import subprocess

from fastapi import APIRouter, HTTPException, Request

from backend.api.projects import bounded_body, decode_json, require_json, write_guard
from backend.api.prolif import _prolif_python
from collections import OrderedDict
from backend.core.compute_scheduler import scheduler
from backend.core.warm_worker import WarmWorkerError, WarmWorkerTimeout, warm_workers
from backend.engine.proc import SAFE_PATH

_DEPICT_CACHE: OrderedDict[tuple, dict] = OrderedDict()
_DEPICT_CACHE_MAX = 512

router = APIRouter(tags=['2D molecular depiction'])

WORKER_SCRIPT = Path(__file__).resolve().parent.parent / 'depict_worker.py'
MAX_BODY = 128 * 1024
MAX_ITEMS = 24
MAX_SMILES_LEN = 2048
MAX_STDOUT_BYTES = 4 * 1024 * 1024
DEPICT_TIMEOUT = 15


def _run_depict_worker(python_exe: Path, smiles: list[str], width: int, height: int) -> dict:
    argv = [str(python_exe), '-E', '-B', str(WORKER_SCRIPT)]
    env = {'PATH': SAFE_PATH, 'LANG': 'C.UTF-8'}
    payload = json.dumps({'smiles': smiles, 'width': width, 'height': height}).encode('utf-8')
    use_cache = getattr(subprocess.run, '__module__', '') == 'subprocess'
    cache_key = (str(python_exe), tuple(smiles), int(width), int(height)) if use_cache else None
    if cache_key is not None:
        cached = _DEPICT_CACHE.get(cache_key)
        if cached is not None:
            _DEPICT_CACHE.move_to_end(cache_key)
            return cached
        try:
            parsed = warm_workers.call(
                "rdkit_2d",
                python_exe,
                WORKER_SCRIPT,
                {'smiles': smiles, 'width': width, 'height': height},
                env=env,
                timeout=DEPICT_TIMEOUT,
                max_bytes=MAX_STDOUT_BYTES,
            )
        except WarmWorkerTimeout:
            raise HTTPException(504, '2D depiction timed out') from None
        except OSError:
            raise HTTPException(503, '2D depiction worker could not be started') from None
        except WarmWorkerError as exc:
            raise HTTPException(422, f'2D depiction worker error: {exc}') from None
        items = parsed.get('items') if isinstance(parsed, dict) else None
        if not isinstance(items, list) or len(items) != len(smiles):
            raise HTTPException(502, '2D depiction worker returned unexpected payload')
        result = {'items': items}
        _DEPICT_CACHE[cache_key] = result
        if len(_DEPICT_CACHE) > _DEPICT_CACHE_MAX:
            _DEPICT_CACHE.popitem(last=False)
        return result
    try:
        done = subprocess.run(
            argv, input=payload, capture_output=True, timeout=DEPICT_TIMEOUT,
            check=False, shell=False, env=env,
            **scheduler.pin_kwargs("rdkit_2d", subprocess.run),
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, '2D depiction timed out') from None
    except OSError:
        raise HTTPException(503, '2D depiction worker could not be started') from None

    if done.returncode != 0:
        err_lines = done.stderr.decode('utf-8', errors='replace').strip().splitlines()
        msg = err_lines[-1][:240] if err_lines else '2D depiction failed'
        raise HTTPException(422, f'2D depiction worker error: {msg}')
    if len(done.stdout) > MAX_STDOUT_BYTES:
        raise HTTPException(413, '2D depiction output exceeds maximum size')
    try:
        parsed = json.loads(done.stdout.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(502, '2D depiction worker returned malformed JSON') from None

    items = parsed.get('items') if isinstance(parsed, dict) else None
    if not isinstance(items, list) or len(items) != len(smiles):
        raise HTTPException(502, '2D depiction worker returned unexpected payload')
    result = {'items': items}
    if cache_key is not None:
        _DEPICT_CACHE[cache_key] = result
        if len(_DEPICT_CACHE) > _DEPICT_CACHE_MAX:
            _DEPICT_CACHE.popitem(last=False)
    return result


@router.post('/depict/smiles')
async def depict_smiles(request: Request):
    write_guard(request)
    require_json(request)
    try:
        python_exe = _prolif_python()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None
    if python_exe is None:
        raise HTTPException(503, '2D depiction runtime is disabled; set GNINA_STUDIO_PROLIF_PYTHON to enable.')

    raw = await bounded_body(request, MAX_BODY, '2D depiction request exceeds maximum size')
    payload = decode_json(raw)
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Payload must be a JSON object')

    smiles = payload.get('smiles')
    if not isinstance(smiles, list) or not smiles or len(smiles) > MAX_ITEMS:
        raise HTTPException(422, f'smiles must be a non-empty list of at most {MAX_ITEMS} strings')
    for item in smiles:
        if not isinstance(item, str) or len(item) > MAX_SMILES_LEN:
            raise HTTPException(422, f'Each SMILES entry must be a string up to {MAX_SMILES_LEN} characters')

    width = payload.get('width', 260)
    height = payload.get('height', 180)
    if not isinstance(width, int) or isinstance(width, bool) or not 80 <= width <= 600:
        raise HTTPException(422, 'width must be an integer between 80 and 600')
    if not isinstance(height, int) or isinstance(height, bool) or not 60 <= height <= 450:
        raise HTTPException(422, 'height must be an integer between 60 and 450')

    return await asyncio.to_thread(_run_depict_worker, python_exe, smiles, width, height)
