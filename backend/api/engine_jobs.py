"""GNINA execution API (GS-09B + GS-11 output/log retrieval)."""
import asyncio
import base64
import gzip
import hashlib
from backend.engine.redock_provenance import build_fair_provenance_manifest
import json
import re
import time
import zlib
from datetime import datetime, timezone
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

_LIG_TOTAL_CACHE: dict[str, int] = {}


def _parse_iso_ts(val: str | None) -> float | None:
    if not val:
        return None
    try:
        s = str(val).strip()
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return None


def _count_input_ligands(job_dir: Path) -> int:
    key = str(job_dir)
    if key in _LIG_TOTAL_CACHE:
        return _LIG_TOTAL_CACHE[key]
    inp_dir = job_dir / 'inputs'
    count = 0
    if inp_dir.exists():
        for p in sorted(inp_dir.iterdir()):
            if not p.is_file():
                continue
            low = p.name.lower()
            if 'ligand' not in low and low not in ('ligands.sdf', 'ligands.mol2'):
                continue
            try:
                raw = gzip.open(p, 'rt', errors='ignore').read() if low.endswith('.gz') else p.read_text(errors='ignore')
                if '.mol2' in low:
                    c = raw.count('@<TRIPOS>MOLECULE')
                elif '.sdf' in low or '.sd' in low:
                    c = raw.count('$$$$') or (1 if raw.strip() else 0)
                else:
                    c = 1 if raw.strip() else 0
                count += max(0, c)
            except Exception:
                continue
    if count <= 0:
        count = 1
    _LIG_TOTAL_CACHE[key] = count
    return count


def _collect_job_telemetry(job_dir: Path, rec: dict, total_hint: int | None = None) -> dict:
    total = total_hint if (total_hint is not None and total_hint > 0) else _count_input_ligands(job_dir)
    out_dir = job_dir / 'output'
    sdf_path = None
    for cand in ('docked.sdf.gz', 'docked.sdf'):
        p = out_dir / cand
        if p.exists() and p.stat().st_size > 0:
            sdf_path = p
            break

    poses = 0
    per_lig: dict[str, dict] = {}
    if sdf_path is not None:
        opener = gzip.open if sdf_path.suffix == '.gz' else open
        try:
            with opener(sdf_path, 'rt', errors='ignore') as fh:
                buf: list[str] = []
                for line in fh:
                    if line.strip() == '$$$$':
                        poses += 1
                        name = ''
                        for b in buf:
                            if b.strip():
                                name = b.strip()
                                break
                        if not name:
                            name = f'lig_{len(per_lig) + 1}'
                        block = ''.join(buf)
                        tags = {k.strip(): v.strip() for k, v in TAG_RE.findall(block)}
                        def _f(k):
                            try:
                                return float(tags[k])
                            except Exception:
                                return None
                        aff = _f('minimizedAffinity')
                        cs = _f('CNNscore')
                        ca = _f('CNNaffinity')
                        cvs = (cs * ca) if (cs is not None and ca is not None) else None
                        cur = per_lig.get(name)
                        if cur is None:
                            per_lig[name] = {'name': name, 'affinity': aff, 'cnn_score': cs, 'cnn_affinity': ca, 'cnn_vs': cvs, 'poses': 1}
                        else:
                            cur['poses'] += 1
                            if cs is not None and (cur['cnn_score'] is None or cs > cur['cnn_score']):
                                cur['cnn_score'] = cs
                                if aff is not None: cur['affinity'] = aff
                                if ca is not None: cur['cnn_affinity'] = ca
                                if cvs is not None: cur['cnn_vs'] = cvs
                            elif cur['cnn_score'] is None and aff is not None and (cur['affinity'] is None or aff < cur['affinity']):
                                cur['affinity'] = aff
                        buf = []
                    else:
                        buf.append(line)
        except (EOFError, OSError, zlib.error):
            pass

    done = len(per_lig)
    # Fallback when GNINA buffers docked.sdf.gz in memory: count completed score tables in stdout.log
    stdout_log = job_dir / 'logs' / 'stdout.log'
    if stdout_log.is_file():
        try:
            st_txt = stdout_log.read_text(encoding='utf-8', errors='replace')
            # Each completed ligand prints a table separator (-----+---) followed by mode rows
            table_done = len(re.findall(r'(?m)^-{4,}\+-{4,}', st_txt))
            pose_rows = len(re.findall(r'(?m)^\s*\d+\s+-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?', st_txt))
            if table_done > done:
                done = min(total, table_done) if total > 0 else table_done
            if pose_rows > poses:
                poses = pose_rows
        except OSError:
            pass
    if rec.get('status') == 'succeeded' and done > total:
        total = done
    rem = max(0, total - done)

    started = _parse_iso_ts(rec.get('started_at'))
    finished = _parse_iso_ts(rec.get('finished_at'))
    now_ts = finished if (finished and rec.get('status') in TERMINAL_STATUSES) else time.time()
    elapsed_s = max(0.0, now_ts - started) if started else 0.0
    sec_per_lig = round(elapsed_s / done, 2) if done > 0 and elapsed_s > 0 else None
    eta_s = round(sec_per_lig * rem, 1) if (sec_per_lig is not None and rem > 0 and rec.get('status') not in TERMINAL_STATUSES) else 0.0

    pct = None
    if total > 1:
        if rec.get('status') == 'succeeded':
            pct = 100
        else:
            pct = min(99, round(done * 100 / total))

    top_ligs = sorted(
        per_lig.values(),
        key=lambda x: (
            x['cnn_score'] if x['cnn_score'] is not None else -1.0,
            -(x['affinity'] if x['affinity'] is not None else 999.0),
        ),
        reverse=True,
    )[:8]

    return {
        'ligands_total': total,
        'ligands_done': done,
        'ligands_remaining': rem,
        'poses_written': poses,
        'elapsed_seconds': round(elapsed_s, 1),
        'sec_per_ligand': sec_per_lig,
        'eta_seconds': eta_s,
        'progress_pct': pct,
        'top_ligands': top_ligs,
    }


def _read_log_chunk(job_dir: Path, stream: str, offset: int) -> tuple[bytes, int, bool] | None:
    root = job_dir.resolve()
    target = (job_dir / 'logs' / f'{stream}.log').resolve()
    if root not in target.parents or target == root:
        return None
    try:
        _safe_regular(target)
        total_size = target.stat().st_size
        with target.open('rb') as fh:
            if offset > 0:
                if offset >= total_size:
                    return b'', total_size, False
                fh.seek(offset)
                chunk = fh.read(MAX_LOG_READ_BYTES)
                next_offset = offset + len(chunk)
                truncated = (total_size - offset) > MAX_LOG_READ_BYTES
                return chunk, next_offset, truncated
            truncated = total_size > MAX_LOG_READ_BYTES
            if truncated:
                fh.seek(total_size - MAX_LOG_READ_BYTES)
            chunk = fh.read(MAX_LOG_READ_BYTES)
            return chunk, total_size, truncated
    except (OSError, ValueError):
        return None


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
    out = dict(record)
    out['telemetry'] = _collect_job_telemetry(store._job_dir(identifier), record)
    return out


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
        last_tel_sig = None
        last_tel_check = 0.0
        stdout_buf = ''
        job_dir = store._job_dir(identifier)
        total_ligs = await asyncio.to_thread(_count_input_ligands, job_dir)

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

            now_m = time.monotonic()
            tel = None
            if (now_m - last_tel_check) >= 1.5 or rec['status'] != last_status or rec['status'] in TERMINAL_STATUSES:
                last_tel_check = now_m
                tel = await asyncio.to_thread(_collect_job_telemetry, job_dir, rec, total_ligs)
            progress = _parse_gnina_progress(stdout_buf)
            if tel and (tel.get('ligands_total') or 0) > 1:
                progress = 100 if rec['status'] == 'succeeded' else tel.get('progress_pct', progress)
            elif rec['status'] == 'succeeded' and progress is None:
                progress = 100
            tel_sig = (tel.get('ligands_done'), tel.get('poses_written')) if tel else last_tel_sig
            if rec['status'] != last_status or progress != last_progress or tel_sig != last_tel_sig:
                last_status = rec['status']
                last_progress = progress
                last_tel_sig = tel_sig
                status_payload = {
                    'job_id': identifier,
                    'status': rec['status'],
                    'progress_pct': progress,
                    'started_at': rec.get('started_at'),
                    'finished_at': rec.get('finished_at'),
                    'updated_at': rec.get('updated_at'),
                }
                if tel is not None:
                    status_payload['telemetry'] = tel
                yield _sse('status', status_payload)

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
