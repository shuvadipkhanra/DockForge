"""GNINA execution API (GS-09B + GS-11 output/log retrieval)."""
import asyncio
import base64
import gzip
import hashlib
from backend.engine.redock_provenance import build_fair_provenance_manifest
import json
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from backend.api.projects import bounded_body, decode_json, get_project, project_id, require_json, write_guard
from backend.engine.command import output_path
from backend.engine.settings import DISABLED_MESSAGE
from backend.engine.spec import SpecError, parse_request
from backend.engine.store import EngineJobConflict, EngineJobLimit, EngineRefused, STORAGE_ERRORS, _safe_regular

from backend.auth import get_auth_store, get_current_user, is_auth_enabled


def _claim_job_owner(job_id: str | None) -> None:
    if not is_auth_enabled() or not job_id:
        return
    user = get_current_user()
    if user is not None:
        get_auth_store().claim_resource('engine_job', str(job_id), user.user_id)


def _require_job_owner(job_id: str) -> None:
    if not is_auth_enabled():
        return
    user = get_current_user()
    if user is None:
        raise HTTPException(401, 'Authentication required')
    owner = get_auth_store().get_resource_owner('engine_job', str(job_id))
    if owner != user.user_id:
        raise HTTPException(404, 'Engine job not found')


def _filter_owned_jobs(jobs: list[dict]) -> list[dict]:
    if not is_auth_enabled():
        return jobs
    user = get_current_user()
    if user is None:
        return []
    owned = get_auth_store().list_owned_resources('engine_job', user.user_id)
    return [j for j in jobs if str(j.get('job_id') or j.get('id') or '') in owned]

router = APIRouter(tags=['Engine jobs (GNINA execution core)'])
MAX_BODY = 32 * 1024 * 1024
MAX_LOG_READ_BYTES = 2 * 1024 * 1024
MAX_DECOMPRESSED_SDF_BYTES = 32 * 1024 * 1024
STORAGE_DETAIL = 'Engine storage unavailable or invalid'
TAG_RE = re.compile(r'>\s*<([^>]+)>\s*\r?\n([^\r\n]*)')
PROGRESS_BAR_RE = re.compile(r'\|----\|----\|----\|----\|----\|----\|----\|----\|----\|----\|\r?\n(\*+)')
TERMINAL_STATUSES = frozenset({'succeeded', 'failed', 'cancelled', 'interrupted'})
STREAM_POLL_SECONDS = 0.25


def _parse_gnina_progress(stdout_text: str) -> int | None:
    matches = PROGRESS_BAR_RE.findall(stdout_text)
    if not matches:
        return None
    stars = len(matches[-1])
    return min(100, round(stars * 100 / 51))


def _read_log_chunk(job_dir: Path, stream: str, offset: int) -> tuple[bytes, int, bool] | None:
    root = job_dir.resolve()
    target = (job_dir / 'logs' / f'{stream}.log').resolve()
    if root not in target.parents or target == root:
        return None
    try:
        _safe_regular(target)
        raw = target.read_bytes()
    except (OSError, ValueError):
        return None
    total_size = len(raw)
    if offset > 0:
        slice_bytes = raw[offset:]
        truncated = len(slice_bytes) > MAX_LOG_READ_BYTES
        chunk = slice_bytes[:MAX_LOG_READ_BYTES]
        next_offset = min(total_size, offset + len(chunk))
        return chunk, next_offset, truncated
    truncated = total_size > MAX_LOG_READ_BYTES
    chunk = raw[-MAX_LOG_READ_BYTES:]
    return chunk, total_size, truncated


def get_store(request):
    store = getattr(request.app.state, 'engine_jobs', None)
    if store is None:
        raise HTTPException(503, getattr(request.app.state, 'engine_status', DISABLED_MESSAGE))
    return store


def _confined_file(job_dir: Path, rel_parts: tuple[str, ...]) -> Path:
    root = job_dir.resolve()
    target = (job_dir.joinpath(*rel_parts)).resolve()
    if root not in target.parents or target == root:
        raise HTTPException(404, 'Requested job artifact outside job directory')
    try:
        _safe_regular(target)
    except (OSError, ValueError):
        raise HTTPException(404, 'Requested job artifact not found') from None
    return target


def _count_sdf_heavy_atoms(block: str) -> int:
    lines = block.lstrip('\r\n').splitlines()
    if len(lines) < 4:
        return 0
    if 'V3000' in lines[3]:
        in_atoms, n = False, 0
        for ln in lines[4:]:
            if 'BEGIN ATOM' in ln:
                in_atoms = True; continue
            if 'END ATOM' in ln:
                break
            if in_atoms and ln.startswith('M  V30'):
                parts = ln.split()
                if len(parts) >= 4 and parts[3].upper() not in ('H', 'D', 'T'):
                    n += 1
        return n
    try:
        natoms = int(lines[3][:3].strip())
    except ValueError:
        return 0
    n = 0
    for ln in lines[4:4 + natoms]:
        parts = ln.split()
        if len(parts) >= 4 and parts[3].upper() not in ('H', 'D', 'T'):
            n += 1
    return n


def _parse_sdf_poses(sdf_text: str, output_filename: str = 'docked.sdf') -> list[dict]:
    blocks = [b for b in sdf_text.split('$$$$') if b.strip()]
    rows = []
    for idx, block in enumerate(blocks, start=1):
        lines = [ln.rstrip('\r') for ln in block.lstrip('\r\n').splitlines()]
        mol_name = (lines[0].strip() if lines else '') or f'Pose_{idx}'
        tags = {}
        for match in TAG_RE.finditer(block):
            key = match.group(1).strip()
            val = match.group(2).strip()
            if key and key not in tags:
                tags[key] = val
        affinity = (
            tags.get('minimizedAffinity')
            or tags.get('Vina_affinity')
            or tags.get('affinity')
            or ''
        )
        cnn_score = tags.get('CNNscore') or tags.get('CNN_score') or ''
        cnn_affinity = tags.get('CNNaffinity') or tags.get('CNN_affinity') or ''
        cnn_var = tags.get('CNNvariance') or tags.get('CNN_variance') or ''
        n_heavy = _count_sdf_heavy_atoms(block)
        le_val = ''
        try:
            if affinity and n_heavy > 0:
                le_val = f'{(-float(affinity) / n_heavy):.3f}'
        except ValueError:
            pass
        row = {
            'Record': str(idx),
            'Pose #': str(idx),
            'Name': mol_name,
            'Affinity (kcal/mol)': affinity,
            'LE (kcal/mol/HA)': le_val,
            'CNNscore': cnn_score,
            'CNNaffinity': cnn_affinity,
            'CNNvariance': cnn_var,
            'Heavy Atoms': str(n_heavy) if n_heavy > 0 else '',
            'File': output_filename,
        }
        if tags.get('Docking_Engine'):
            row['Engine'] = tags['Docking_Engine']
        for k, v in tags.items():
            if k not in row:
                row[k] = v
        rows.append(row)
    # Compute within-run Vina Rank vs CNN Rank disagreement
    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    vina_idx = sorted([i for i, r in enumerate(rows) if _num(r.get('Affinity (kcal/mol)')) is not None], key=lambda i: _num(rows[i]['Affinity (kcal/mol)']))
    cnn_idx = sorted([i for i, r in enumerate(rows) if _num(r.get('CNNscore')) is not None], key=lambda i: -_num(rows[i]['CNNscore']))
    v_rank = {i: rk for rk, i in enumerate(vina_idx, 1)}
    c_rank = {i: rk for rk, i in enumerate(cnn_idx, 1)}
    for i, r in enumerate(rows):
        if i in v_rank and i in c_rank:
            r['Rank Gap'] = str(abs(v_rank[i] - c_rank[i]))
    return rows


@router.post('/engine-jobs', status_code=201)
async def create_engine_job(request: Request):
    write_guard(request)
    store = get_store(request)
    require_json(request)
    body = await bounded_body(request, MAX_BODY, 'Engine request too large')
    try:
        spec = parse_request(decode_json(body))
    except SpecError as exc:
        raise HTTPException(422, str(exc)) from None
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Request is not valid JSON') from None
    try:
        rec = await asyncio.to_thread(store.create, spec)
        _claim_job_owner(rec.get('job_id') or rec.get('id'))
        return rec
    except EngineRefused as exc:
        raise HTTPException(503, str(exc)) from None
    except EngineJobLimit as exc:
        raise HTTPException(409, str(exc)) from None
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None


@router.get('/engine-jobs')
def list_engine_jobs(request: Request, project_id_filter: str | None = None):
    raw_pid = request.query_params.get('project_id') if project_id_filter is None else project_id_filter
    if raw_pid is not None:
        project_id(raw_pid)
    store = get_store(request)
    try:
        data = store.list()
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None
    jobs = _filter_owned_jobs(data.get('jobs', []))
    if raw_pid is not None:
        jobs = [j for j in jobs if j.get('spec', {}).get('project_id') == raw_pid]
    return {'jobs': jobs}


@router.get('/engine-jobs/{identifier}')
def get_engine_job(identifier: str, request: Request):
    project_id(identifier)
    _require_job_owner(identifier)
    store = get_store(request)
    try:
        record = store.get(identifier)
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None
    if record is None:
        raise HTTPException(404, 'Engine job not found')
    return record


@router.post('/engine-jobs/{identifier}/cancel')
async def cancel_engine_job(identifier: str, request: Request):
    write_guard(request)
    project_id(identifier)
    _require_job_owner(identifier)
    store = get_store(request)
    body = await bounded_body(request, 1024, 'Engine request too large')
    if body:
        raise HTTPException(422, 'Cancellation requires an empty body')
    try:
        record = await asyncio.to_thread(store.cancel, identifier)
    except EngineJobConflict as exc:
        raise HTTPException(409, str(exc)) from None
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None
    if record is None:
        raise HTTPException(404, 'Engine job not found')
    return record


@router.get('/engine-jobs/{identifier}/logs/{stream}')
def get_engine_job_log(
    identifier: str,
    stream: str,
    request: Request,
    offset: int = Query(0, ge=0),
):
    project_id(identifier)
    _require_job_owner(identifier)
    if stream not in ('stdout', 'stderr'):
        raise HTTPException(422, 'Log stream must be stdout or stderr')
    store = get_store(request)
    try:
        record = store.get(identifier)
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None
    if record is None:
        raise HTTPException(404, 'Engine job not found')
    log_path = _confined_file(store._job_dir(identifier), ('logs', f'{stream}.log'))
    try:
        raw = log_path.read_bytes()
    except OSError:
        raise HTTPException(503, STORAGE_DETAIL) from None
    total_size = len(raw)
    if offset > 0:
        slice_bytes = raw[offset:]
        truncated = len(slice_bytes) > MAX_LOG_READ_BYTES
        chunk = slice_bytes[:MAX_LOG_READ_BYTES]
        next_offset = min(total_size, offset + len(chunk))
    else:
        truncated = total_size > MAX_LOG_READ_BYTES
        chunk = raw[-MAX_LOG_READ_BYTES:]
        next_offset = total_size
    log_text = chunk.decode('utf-8', errors='replace')
    payload = {
        'job_id': identifier,
        'stream': stream,
        'status': record['status'],
        'offset': offset,
        'next_offset': next_offset,
        'size': total_size,
        'truncated': truncated,
        'text': log_text,
    }
    if stream == 'stdout':
        payload['progress_pct'] = _parse_gnina_progress(raw[-MAX_LOG_READ_BYTES:].decode('utf-8', errors='replace'))
    return payload


@router.get('/engine-jobs/{identifier}/stream')
async def stream_engine_job(identifier: str, request: Request):
    project_id(identifier)
    _require_job_owner(identifier)
    store = get_store(request)
    try:
        initial = await asyncio.to_thread(store.get, identifier)
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None
    if initial is None:
        raise HTTPException(404, 'Engine job not found')

    async def event_generator():
        offsets = {'stdout': 0, 'stderr': 0}
        last_status = None
        last_progress = None
        stdout_buf = ''
        job_dir = store._job_dir(identifier)

        def _sse(event_name: str, data: dict) -> str:
            return f'event: {event_name}\ndata: {json.dumps(data, separators=(",", ":"))}\n\n'

        while True:
            if await request.is_disconnected():
                break
            try:
                rec = await asyncio.to_thread(store.get, identifier)
            except STORAGE_ERRORS:
                yield _sse('error', {'job_id': identifier, 'detail': STORAGE_DETAIL})
                break
            if rec is None:
                yield _sse('error', {'job_id': identifier, 'detail': 'Engine job not found'})
                break

            for stream_name in ('stdout', 'stderr'):
                res = await asyncio.to_thread(_read_log_chunk, job_dir, stream_name, offsets[stream_name])
                if res is not None:
                    chunk, next_off, truncated = res
                    if chunk:
                        piece = chunk.decode('utf-8', errors='replace')
                        if stream_name == 'stdout':
                            stdout_buf = (stdout_buf + piece)[-65536:]
                        yield _sse('log', {
                            'job_id': identifier,
                            'stream': stream_name,
                            'offset': offsets[stream_name],
                            'next_offset': next_off,
                            'truncated': truncated,
                            'text': piece,
                        })
                    offsets[stream_name] = next_off

            progress = _parse_gnina_progress(stdout_buf)
            if rec['status'] == 'succeeded' and progress is None:
                progress = 100
            if rec['status'] != last_status or progress != last_progress:
                last_status = rec['status']
                last_progress = progress
                yield _sse('status', {
                    'job_id': identifier,
                    'status': rec['status'],
                    'progress_pct': progress,
                    'started_at': rec.get('started_at'),
                    'finished_at': rec.get('finished_at'),
                    'updated_at': rec.get('updated_at'),
                })

            if rec['status'] in TERMINAL_STATUSES:
                yield _sse('done', {
                    'job_id': identifier,
                    'status': rec['status'],
                    'exit_code': rec.get('exit_code'),
                    'signal': rec.get('signal'),
                    'error_code': rec.get('error_code'),
                    'error': rec.get('error'),
                    'output': rec.get('output'),
                })
                break

            await asyncio.sleep(STREAM_POLL_SECONDS)

    return StreamingResponse(
        event_generator(),
        media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )


@router.get('/engine-jobs/{identifier}/output')
def get_engine_job_output(identifier: str, request: Request):
    project_id(identifier)
    _require_job_owner(identifier)
    raw_pid = request.query_params.get('project_id')
    verified_pid = project_id(raw_pid) if raw_pid is not None else None
    store = get_store(request)
    try:
        record = store.get(identifier)
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None
    if record is None:
        raise HTTPException(404, 'Engine job not found')
    if record['status'] != 'succeeded' or not record.get('output'):
        raise HTTPException(409, f"Engine job output not available in status '{record['status']}'")

    job_pid = (record.get('spec') or {}).get('project_id')
    association_verified = False
    if verified_pid is not None:
        if not job_pid or job_pid != verified_pid:
            raise HTTPException(409, 'Engine job is not associated with the requested project')
        get_project(verified_pid)
        association_verified = True

    out_file = _confined_file(store._job_dir(identifier), ('output', output_path(store._job_dir(identifier)).name))
    try:
        gz_bytes = out_file.read_bytes()
        if hashlib.sha256(gz_bytes).hexdigest() != record['output']['sha256']:
            raise HTTPException(409, 'Docked output archive failed checksum verification')
        chunks = []
        total = 0
        with gzip.open(out_file, 'rb') as handle:
            while True:
                piece = handle.read(65536)
                if not piece:
                    break
                total += len(piece)
                if total > MAX_DECOMPRESSED_SDF_BYTES:
                    raise HTTPException(413, 'Decompressed docked SDF exceeds limit')
                chunks.append(piece)
        sdf_bytes = b''.join(chunks)
        sdf_text = sdf_bytes.decode('utf-8', errors='replace')
    except HTTPException:
        raise
    except (OSError, EOFError, gzip.BadGzipFile):
        raise HTTPException(409, 'Docked output archive could not be decompressed') from None
    _eng = (record.get("spec") or {}).get("engine") or "gnina"
    display_name = f"docked-vina-{identifier[:8]}.sdf" if _eng == "vina" else f"docked-{identifier[:8]}.sdf"
    rows = _parse_sdf_poses(sdf_text, output_filename=display_name)
    return {
        'job_id': identifier,
        'project_id': job_pid,
        'association_verified': association_verified,
        'status': record['status'],
        'output_name': display_name,
        'compressed_sha256': record['output']['sha256'],
        'compressed_size': len(gz_bytes),
        'sdf_sha256': hashlib.sha256(sdf_bytes).hexdigest(),
        'sdf_size': len(sdf_bytes),
        'sdf_base64': base64.b64encode(sdf_bytes).decode('ascii'),
        'pose_count': len(rows),
        'sdf_text': sdf_text,
        'rows': rows,
    }


@router.get('/engine/jobs/{identifier}/provenance')
def get_engine_job_provenance(identifier: str, request: Request):
    """Return and cache a FAIR dockforge.provenance/v2.0 manifest for an engine job."""
    project_id(identifier)
    _require_job_owner(identifier)
    store = get_store(request)
    try:
        record = store.get(identifier)
    except STORAGE_ERRORS:
        raise HTTPException(503, STORAGE_DETAIL) from None
    if record is None:
        raise HTTPException(404, 'Engine job not found')
    jdir = store._job_dir(identifier)
    manifest = build_fair_provenance_manifest(record, job_dir=jdir)
    try:
        if jdir.is_dir():
            (jdir / 'provenance.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    except OSError:
        pass
    return manifest
