"""Persistent engine job store and process runner (GS-09B).

Same-account local deployment only: this is not a sandbox against a hostile
process running as the same user. Records detect corruption and casual edits;
they cannot stop someone who can both write the database and recompute digests.
"""
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import copy
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import sqlite3
import stat
import subprocess
import threading
import time
from uuid import UUID, uuid4

from backend.engine.command import argv_digest, build_argv, check_argv, output_path
from backend.engine.vina import (
    VinaPrepError,
    build_vina_argv,
    check_vina_argv,
    compute_autobox_from_file,
    prepare_pdbqt_inputs,
    vina_pdbqt_to_sdf_gz,
    vina_score_only_to_sdf_gz,
)
from backend.engine.gpu import GpuUnavailableError, find_gpu
from backend.core.compute_scheduler import scheduler
from backend.engine.proc import KILL, TERM, child_env, cmdline_has, process_alive, signal_group, start_ticks

LOGGER = logging.getLogger(__name__)
GRACE_SECONDS = 5.0
TICK_SECONDS = 0.25
MAX_JOBS = 200
MAX_QUEUED = 10
MAX_LOG_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_BYTES = 256 * 1024 * 1024
STATUSES = ('queued', 'running', 'succeeded', 'failed', 'cancelled', 'interrupted')
ACTIVE = frozenset({'queued', 'running'})

def _diagnose_gnina_stderr(job_dir: Path) -> dict | None:
    """Inspect the tail of stderr.log to provide an actionable diagnostic on nonzero_exit."""
    err_path = job_dir / 'logs' / 'stderr.log'
    try:
        if not err_path.is_file():
            return None
        raw = err_path.read_bytes()[-16384:]
    except OSError:
        return None
    text = raw.decode('utf-8', errors='replace').strip()
    if not text:
        return None
    low = text.lower()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    tail = lines[-1][:300] if lines else ''
    if any(tok in low for tok in ('out of memory', 'cudaerrormemoryallocation', 'cublas_status_alloc_failed', 'cudnn_status_alloc_failed')):
        return {
            'code': 'cuda_oom',
            'hint': 'GPU ran out of VRAM during GNINA execution. Retry with Device = CPU (--no_gpu) or lower CNN scoring to rescore/none.',
            'stderr_tail': tail,
        }
    if any(tok in low for tok in ('cuda error', 'cudnn_status_', 'no cuda-capable device', 'cuda driver version is insufficient')):
        return {
            'code': 'cuda_error',
            'hint': 'CUDA runtime/driver error encountered. Retry with Device = CPU (--no_gpu) or verify nvidia-smi.',
            'stderr_tail': tail,
        }
    return {'code': 'nonzero_exit', 'hint': None, 'stderr_tail': tail}

BANNER_RE = re.compile(rb'^(?:gnina v|AutoDock Vina v)\S[^\r\n]{0,200}', re.M)
ERRORS = {
    'binary_hash_mismatch': 'GNINA binary does not match the pinned SHA-256; run refused.',
    'binary_unavailable': 'GNINA binary could not be read; run refused.',
    'gpu_unavailable': 'Configured GPU was not found; run refused (no CPU fallback).',
    'input_changed': 'Stored input files changed after submission; run refused.',
    'spawn_failed': 'GNINA process could not be started.',
    'timeout': 'Run exceeded the configured time limit and was stopped.',
    'log_limit': 'Run exceeded the log size limit and was stopped.',
    'output_limit': 'Run exceeded the output size limit and was stopped.',
    'nonzero_exit': 'GNINA exited with a non-zero status.',
    'no_output': 'GNINA finished but produced no usable output file.',
    'interrupted': 'Job interrupted by service restart or shutdown.',
    'vina_unavailable': 'AutoDock Vina or Open Babel binary could not be found; run refused.',
    'prep_failed': 'Input preparation or docked pose conversion failed for this engine.',
}
KEYS = frozenset({
    'schema_version', 'id', 'status', 'error_code', 'error', 'created_at', 'updated_at', 'started_at',
    'finished_at', 'cancel_requested', 'directory', 'spec', 'inputs', 'argv', 'argv_sha256', 'binary',
    'gpu', 'process', 'exit_code', 'signal', 'logs', 'output', 'events', 'execution_verified',
    'association_verified', 'scientifically_validated', 'demonstration'})
FLAGS = ('execution_verified', 'association_verified', 'scientifically_validated')


class EngineStoreError(Exception):
    pass


class EngineJobConflict(Exception):
    pass


class EngineJobLimit(Exception):
    pass


class EngineRefused(Exception):
    def __init__(self, code):
        super().__init__(ERRORS[code])
        self.code = code


STORAGE_ERRORS = (sqlite3.Error, OSError, ValueError, TypeError, RecursionError, OverflowError, EngineStoreError)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def _digest(text):
    return hashlib.sha256(text.encode('ascii')).hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def sha256_file(path, limit=None):
    h = hashlib.sha256()
    total = 0
    with open(path, 'rb') as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if limit is not None and total >= limit:
                raise ValueError('File too large')
            h.update(chunk)
    return h.hexdigest(), total


def _safe_regular(path):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('Unsafe file')
    return info


def _write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data)


def _expected_objects():
    con = sqlite3.connect(':memory:')
    try:
        con.execute(TABLE_SQL)
        return [(k, n, t, ' '.join(s.split()) if s else None)
                for k, n, t, s in con.execute('SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY name')]
    finally:
        con.close()


TABLE_SQL = ("CREATE TABLE engine_jobs (seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, "
             "status TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed','cancelled','interrupted')), "
             "record TEXT NOT NULL, digest TEXT NOT NULL)")
SCHEMA_VERSION = 1


def validate_record(rec, expected_id=None, expected_status=None):
    """Structural validation of a stored record. Raises EngineStoreError."""
    def bad():
        raise EngineStoreError('Invalid engine job record')
    if not isinstance(rec, dict) or (set(rec) - {'diagnostic'}) != KEYS:
        bad()
    if 'diagnostic' in rec and rec['diagnostic'] is not None and not isinstance(rec['diagnostic'], dict):
        bad()
    try:
        if str(UUID(rec['id'])) != rec['id']:
            bad()
    except (ValueError, TypeError, AttributeError):
        bad()
    if (expected_id and rec['id'] != expected_id) or rec['status'] not in STATUSES:
        bad()
    if expected_status and rec['status'] != expected_status:
        bad()
    if rec['schema_version'] != 1 or rec['demonstration'] is not False:
        bad()
    if any(rec[flag] is not False for flag in FLAGS):
        bad()
    if rec['error_code'] is not None and rec['error_code'] not in ERRORS:
        bad()
    if (rec['error_code'] is None) != (rec['error'] is None):
        bad()
    if rec['error'] is not None and rec['error'] != ERRORS[rec['error_code']]:
        bad()
    if not isinstance(rec['events'], list) or not rec['events']:
        bad()
    if not isinstance(rec['argv'], list) or not isinstance(rec['inputs'], dict):
        bad()
    if rec['status'] == 'running' and (not rec['process'] or not rec['started_at']):
        bad()
    if rec['status'] in ('succeeded', 'failed', 'cancelled', 'interrupted') and not rec['finished_at']:
        bad()
    if rec['status'] == 'succeeded' and (not rec['output'] or rec['exit_code'] != 0):
        bad()
    if rec['status'] == 'failed' and rec['error_code'] is None:
        bad()
    if rec['status'] == 'interrupted' and rec['error_code'] != 'interrupted':
        bad()
    if rec['status'] in ('queued', 'succeeded', 'cancelled') and rec['error_code'] is not None:
        bad()
    if not isinstance(rec['cancel_requested'], bool):
        bad()


class EngineJobStore:
    def __init__(self, workspace, settings):
        self.workspace = Path(workspace).resolve()
        self.settings = settings
        self.path = self.workspace / 'engine-jobs.sqlite3'
        self.jobs_root = self.workspace / 'engine-jobs'
        self.worker_available = False
        self._lock = threading.RLock()
        self._runtime = {}

    # ---- storage ---------------------------------------------------------
    def _check_paths(self):
        suffixes = ('', '-journal', '-wal', '-shm')
        mine = {Path(str(self.path) + s) for s in suffixes}
        for other in ('projects.sqlite3', 'demo-jobs.sqlite3'):
            for suffix in suffixes:
                try:
                    target = (self.workspace / (other + suffix)).resolve()
                except (OSError, RuntimeError) as exc:
                    raise EngineStoreError('Unverifiable storage boundary') from exc
                if target in mine:
                    raise EngineStoreError('Storage alias')
        for path in mine:
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise EngineStoreError('Unsafe engine storage file')
        try:
            info = self.jobs_root.lstat()
        except FileNotFoundError:
            return
        if not stat.S_ISDIR(info.st_mode):
            raise EngineStoreError('Unsafe engine jobs directory')

    @contextmanager
    def database(self):
        self._check_paths()
        con = sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, timeout=0.5)
        try:
            with con:
                yield con
        finally:
            con.close()

    def _init_schema(self, con):
        version = con.execute('PRAGMA user_version').fetchone()[0]
        objects = [(k, n, t, ' '.join(s.split()) if s else None)
                   for k, n, t, s in con.execute('SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY name')]
        if version == 0 and not objects:
            con.execute(TABLE_SQL)
            con.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
        elif version == SCHEMA_VERSION and objects == _expected_objects():
            return
        else:
            raise EngineStoreError('Unrecognized engine storage schema')

    def _records(self, con):
        rows = con.execute('SELECT id, status, record, digest FROM engine_jobs ORDER BY seq').fetchall()
        out = []
        for ident, status, text, digest in rows:
            if _digest(text) != digest:
                raise EngineStoreError('Engine job record failed its integrity check')
            rec = json.loads(text, object_pairs_hook=_unique)
            validate_record(rec, ident, status)
            if _canonical(rec) != text:
                raise EngineStoreError('Engine job record is not canonical')
            out.append(rec)
        return out

    def _save(self, con, rec):
        rec['updated_at'] = _now()
        text = _canonical(rec)
        cur = con.execute('UPDATE engine_jobs SET status=?, record=?, digest=? WHERE id=?',
                          (rec['status'], text, _digest(text), rec['id']))
        if cur.rowcount != 1:
            raise EngineStoreError('Engine job update failed')

    def initialize(self):
        self.worker_available = False
        self.workspace.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._check_paths()
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with self._lock, self.database() as con:
            con.execute('BEGIN IMMEDIATE')
            self._init_schema(con)
            records = self._records(con)  # validate everything before touching anything
            for rec in records:
                if rec['status'] in ACTIVE:
                    self._recover(con, rec)
        self.worker_available = True

    # ---- helpers ---------------------------------------------------------
    def _job_dir(self, ident, project_id=None):
        if project_id:
            safe = re.sub(r'[^A-Za-z0-9._-]+', '_', str(project_id)).strip('._') or 'project'
            return self.jobs_root / safe / ident
        direct = self.jobs_root / ident
        if direct.exists():
            return direct
        if self.jobs_root.is_dir():
            for child in self.jobs_root.iterdir():
                if child.is_dir():
                    cand = child / ident
                    if cand.exists():
                        return cand
        return direct

    def switch_workspace(self, workspace):
        target = Path(workspace).resolve()
        with self._lock:
            if any(rt.get('proc') is not None for rt in self._runtime.values()):
                raise EngineStoreError('Cannot switch workspace while a docking job is running')
            self.workspace = target
            self.path = self.workspace / 'engine-jobs.sqlite3'
            self.jobs_root = self.workspace / 'engine-jobs'
            self.initialize()

    def _event(self, rec, name):
        rec['events'].append({'event': name, 'timestamp': _now()})

    def _end(self, con, rec, status, code=None):
        rec['status'] = status
        rec['finished_at'] = _now()
        rec['error_code'] = code
        rec['error'] = ERRORS[code] if code else None
        self._event(rec, status if code is None else f'{status}:{code}')
        self._save(con, rec)

    def _recover(self, con, rec):
        """After a restart: stop a verified leftover process group, then mark interrupted."""
        info = rec.get('process')
        if rec['status'] == 'running' and info:
            if (process_alive(info['pid'], info['start_ticks'])
                    and cmdline_has(info['pid'], rec['binary']['path'])):
                signal_group(info['pgid'], TERM)
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline and process_alive(info['pid'], info['start_ticks']):
                    time.sleep(0.05)
                signal_group(info['pgid'], KILL)  # also removes any children left in the group
                time.sleep(0.2)
        self._end(con, rec, 'interrupted', 'interrupted')

    def _view(self, rec):
        return copy.deepcopy(rec)

    # ---- API used by the router -----------------------------------------
    def _resolve_vina_tools(self):
        vina_bin = os.environ.get('GNINA_STUDIO_VINA_PATH') or shutil.which('vina')
        obabel_bin = os.environ.get('GNINA_STUDIO_OBABEL_PATH') or shutil.which('obabel')
        if not vina_bin or not Path(vina_bin).is_file() or not obabel_bin or not Path(obabel_bin).is_file():
            return None, None
        return Path(vina_bin), Path(obabel_bin)

    def create(self, spec):
        with self._lock:
            if not self.worker_available:
                raise EngineStoreError('Engine worker unavailable')
            engine_id = spec.engine or 'gnina'
            if engine_id == 'vina':
                vina_bin, obabel_bin = self._resolve_vina_tools()
                if vina_bin is None or obabel_bin is None:
                    raise EngineRefused('vina_unavailable')
                gpu = {'mode': 'cpu', 'index': None, 'uuid': None, 'name': 'CPU (AutoDock Vina)',
                       'driver_version': None, 'memory_total_mib': None}
                run_binary = vina_bin
            else:
                vina_bin, obabel_bin = None, None
                if spec.device == 'cpu':
                    gpu = {'mode': 'cpu', 'index': None, 'uuid': None, 'name': 'CPU (--no_gpu)',
                           'driver_version': None, 'memory_total_mib': None}
                else:
                    try:
                        gpu = find_gpu(self.settings)
                    except GpuUnavailableError:
                        raise EngineRefused('gpu_unavailable') from None
                try:
                    os.stat(self.settings.binary)
                except OSError:
                    raise EngineRefused('binary_unavailable') from None
                run_binary = self.settings.binary
            ident = str(uuid4())
            job_dir = self._job_dir(ident, spec.project_id)
            created = False
            try:
                with self.database() as con:
                    con.execute('BEGIN IMMEDIATE')
                    records = self._records(con)
                    if len(records) >= MAX_JOBS:
                        raise EngineJobLimit('Engine job limit reached')
                    if sum(r['status'] in ACTIVE for r in records) >= MAX_QUEUED:
                        raise EngineJobLimit('Too many active engine jobs')
                    self.jobs_root.mkdir(mode=0o700, exist_ok=True)
                    self._check_paths()
                    if job_dir.parent != self.jobs_root:
                        if job_dir.parent.is_symlink():
                            raise EngineStoreError('Unsafe project jobs directory')
                        job_dir.parent.mkdir(mode=0o700, exist_ok=True)
                        if not stat.S_ISDIR(job_dir.parent.lstat().st_mode):
                            raise EngineStoreError('Unsafe project jobs directory')
                    os.mkdir(job_dir, 0o700)
                    created = True
                    for sub in ('inputs', 'work', 'output', 'logs'):
                        os.mkdir(job_dir / sub, 0o700)
                    inputs = {}
                    for role, item in spec.files.items():
                        _write_new(job_dir / 'inputs' / item.stored_name, item.data)
                        inputs[role] = {'name': item.original_name, 'stored_name': item.stored_name,
                                        'sha256': item.sha256, 'size': len(item.data)}
                    if engine_id == 'vina':
                        try:
                            box = spec.box if spec.box is not None else compute_autobox_from_file(
                                job_dir / 'inputs' / spec.files['autobox_ligand'].stored_name,
                                padding=spec.autobox_add if spec.autobox_add is not None else 4.0,
                            )
                            rec_pdbqt, lig_pdbqt = prepare_pdbqt_inputs(
                                job_dir / 'inputs' / spec.files['receptor'].stored_name,
                                job_dir / 'inputs' / spec.files['ligand'].stored_name,
                                job_dir / 'work',
                                obabel_bin,
                            )
                        except VinaPrepError:
                            raise EngineRefused('prep_failed') from None
                        argv = build_vina_argv(
                            run_binary, job_dir, rec_pdbqt, lig_pdbqt,
                            job_dir / 'work' / 'docked.pdbqt', box,
                            exhaustiveness=spec.exhaustiveness,
                            num_modes=spec.num_modes,
                            seed=spec.seed,
                            cpu_threads=spec.cpu_threads,
                            scoring=spec.scoring,
                            run_mode=spec.run_mode,
                        )
                    else:
                        argv = build_argv(run_binary, job_dir, spec)
                    now = _now()
                    rec = {
                        'schema_version': 1, 'id': ident, 'status': 'queued', 'error_code': None, 'error': None,
                        'created_at': now, 'updated_at': now, 'started_at': None, 'finished_at': None,
                        'cancel_requested': False, 'directory': str(job_dir), 'spec': spec.public(),
                        'inputs': inputs, 'argv': argv, 'argv_sha256': argv_digest(argv),
                        'binary': {'path': str(run_binary), 'sha256': None, 'banner': None},
                        'gpu': gpu, 'process': None, 'exit_code': None, 'signal': None,
                        'logs': {'stdout': None, 'stderr': None}, 'output': None,
                        'events': [{'event': 'queued', 'timestamp': now}],
                        'execution_verified': False, 'association_verified': False,
                        'scientifically_validated': False, 'demonstration': False}
                    text = _canonical(rec)
                    con.execute('INSERT INTO engine_jobs (id, status, record, digest) VALUES (?,?,?,?)',
                                (ident, 'queued', text, _digest(text)))
            except BaseException:
                if created:
                    shutil.rmtree(job_dir, ignore_errors=True)
                raise
            return self._view(rec)

    def get(self, ident):
        with self._lock, self.database() as con:
            for rec in self._records(con):
                if rec['id'] == ident:
                    return self._view(rec)
        return None

    def list(self):
        with self._lock, self.database() as con:
            return {'jobs': [self._view(r) for r in reversed(self._records(con))]}

    def cancel(self, ident):
        """Cancel a queued or running job; returns the terminal record (None if unknown)."""
        with self._lock:
            with self.database() as con:
                con.execute('BEGIN IMMEDIATE')
                records = self._records(con)
                rec = next((r for r in records if r['id'] == ident), None)
                if rec is None:
                    return None
                if rec['status'] not in ACTIVE:
                    raise EngineJobConflict('Only queued or running jobs can be cancelled')
                rec['cancel_requested'] = True
                if rec['status'] == 'queued':
                    self._end(con, rec, 'cancelled')
                    return self._view(rec)
                self._event(rec, 'cancel_requested')
                self._save(con, rec)
                runtime = self._runtime.get(ident)
                if runtime is not None:
                    runtime['cancel'] = True
                    self._terminate(runtime, rec)
        deadline = time.monotonic() + GRACE_SECONDS + 5
        while True:
            with self._lock:
                self._tick_locked()
                current = self.get(ident)
            if current is None or current['status'] not in ACTIVE:
                return current
            if time.monotonic() > deadline:
                raise EngineStoreError('Cancellation did not complete')
            time.sleep(0.05)

    def shutdown(self):
        """Stop any running process and mark active jobs interrupted (service stopping)."""
        with self._lock:
            self.worker_available = False
            try:
                with self.database() as con:
                    con.execute('BEGIN IMMEDIATE')
                    for rec in self._records(con):
                        if rec['status'] not in ACTIVE:
                            continue
                        runtime = self._runtime.pop(rec['id'], None)
                        if runtime is not None:
                            self._stop_now(runtime, rec)
                        self._end(con, rec, 'interrupted', 'interrupted')
            except STORAGE_ERRORS as exc:
                LOGGER.error('Engine shutdown could not update records (%s)', type(exc).__name__)

    # ---- process control -------------------------------------------------
    def _terminate(self, runtime, rec):
        if runtime['term_sent'] is None:
            runtime['term_sent'] = time.monotonic()
            signal_group(rec['process']['pgid'], TERM)

    def _stop_now(self, runtime, rec):
        pgid = rec['process']['pgid']
        signal_group(pgid, TERM)
        try:
            runtime['proc'].wait(timeout=GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            pass
        signal_group(pgid, KILL)
        try:
            runtime['proc'].wait(timeout=GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            pass
        for handle in (runtime['out'], runtime['err']):
            handle.close()

    def tick(self):
        with self._lock:
            self._tick_locked()

    def _tick_locked(self):
        with self.database() as con:
            con.execute('BEGIN IMMEDIATE')
            records = self._records(con)
            running = [r for r in records if r['status'] == 'running']
            if len(running) > 1:
                raise EngineStoreError('More than one running engine job')
            if running:
                self._advance(con, running[0])
                return
            queued = next((r for r in records if r['status'] == 'queued'), None)
            if queued is not None:
                self._start(con, queued)

    def _advance(self, con, rec):
        runtime = self._runtime.get(rec['id'])
        if runtime is None:  # no handle for a running record: cannot be ours
            self._recover(con, rec)
            return
        code = runtime['proc'].poll()
        now = time.monotonic()
        if code is None:
            if runtime['term_sent'] is None:
                if runtime['cancel']:
                    self._terminate(runtime, rec)
                elif now > runtime['deadline']:
                    runtime['limit'] = 'timeout'
                    self._terminate(runtime, rec)
                else:
                    job_dir = self._job_dir(rec['id'])
                    try:
                        if any(os.lstat(job_dir / 'logs' / n).st_size > MAX_LOG_BYTES
                               for n in ('stdout.log', 'stderr.log')):
                            runtime['limit'] = 'log_limit'
                            self._terminate(runtime, rec)
                        elif os.lstat(output_path(job_dir)).st_size >= MAX_OUTPUT_BYTES:
                            runtime['limit'] = 'output_limit'
                            self._terminate(runtime, rec)
                    except FileNotFoundError:
                        pass
            elif not runtime['kill_sent'] and now - runtime['term_sent'] > GRACE_SECONDS:
                runtime['kill_sent'] = True
                signal_group(rec['process']['pgid'], KILL)
            return
        self._finish(con, rec, runtime, code)

    def _finish(self, con, rec, runtime, code):
        signal_group(rec['process']['pgid'], KILL)  # no stray children may survive
        for handle in (runtime['out'], runtime['err']):
            handle.close()
        self._runtime.pop(rec['id'], None)
        job_dir = self._job_dir(rec['id'])
        logs, banner_source = {}, b''
        for name in ('stdout', 'stderr'):
            path = job_dir / 'logs' / f'{name}.log'
            try:
                _safe_regular(path)
                digest, size = sha256_file(path)
                logs[name] = {'sha256': digest, 'size': size}
                if size and not banner_source:
                    with open(path, 'rb') as handle:
                        match = BANNER_RE.search(handle.read(65536))
                    banner_source = match.group(0) if match else b''
            except (OSError, ValueError):
                logs[name] = None
        rec['logs'] = logs
        if banner_source:
            rec['binary']['banner'] = banner_source.decode('utf-8', errors='replace')
        engine_id = (rec.get('spec') or {}).get('engine') or 'gnina'
        vina_convert_error = False
        if engine_id == 'vina' and code == 0 and not runtime['cancel'] and not runtime['limit']:
            _, obabel_bin = self._resolve_vina_tools()
            if obabel_bin is not None:
                try:
                    _lig_name = (
                        (((rec.get('files') or {}).get('ligand') or {}).get('stored_name')
                         or (((rec.get('spec') or {}).get('files') or {}).get('ligand') or {}).get('stored_name'))
                        if isinstance(rec, dict) else None
                    )
                    _tpl_lig = (job_dir / 'inputs' / _lig_name) if _lig_name else None
                    if _tpl_lig is None or not _tpl_lig.is_file():
                        _inputs_dir = job_dir / 'inputs'
                        if _inputs_dir.is_dir():
                            _tpl_lig = next((p for p in sorted(_inputs_dir.glob('ligand.*')) if p.is_file()), None)
                    _rdkit_py = None
                    try:
                        from backend.api.prolif import _prolif_python
                        _rdkit_py = _prolif_python()
                    except Exception:
                        _rdkit_py = None
                    if (rec.get('spec') or {}).get('run_mode') == 'score_only':
                        _lig_pdbqt = next(
                            (p for p in sorted((job_dir / 'work').glob('ligand*.pdbqt')) if p.is_file()),
                            job_dir / 'work' / 'ligand.pdbqt',
                        )
                        vina_score_only_to_sdf_gz(
                            _lig_pdbqt,
                            job_dir / 'logs' / 'stdout.log',
                            output_path(job_dir),
                            obabel_bin,
                            template_ligand=_tpl_lig,
                            rdkit_python=_rdkit_py,
                        )
                    else:
                        vina_pdbqt_to_sdf_gz(
                            job_dir / 'work' / 'docked.pdbqt',
                            output_path(job_dir),
                            obabel_bin,
                            template_ligand=_tpl_lig,
                            rdkit_python=_rdkit_py,
                        )
                except VinaPrepError:
                    vina_convert_error = True
            else:
                vina_convert_error = True
        output, output_state = None, 'missing'
        try:
            _safe_regular(output_path(job_dir))
            digest, size = sha256_file(output_path(job_dir), MAX_OUTPUT_BYTES)
            if size > 0:
                output, output_state = {'name': output_path(job_dir).name, 'sha256': digest, 'size': size}, 'ok'
        except FileNotFoundError:
            pass
        except ValueError:
            output_state = 'too_large'
        except OSError:
            pass
        rec['output'] = output
        if code < 0:
            rec['signal'], rec['exit_code'] = -code, None
        else:
            rec['exit_code'] = code
        if runtime['cancel']:
            rec['output'] = output
            self._end(con, rec, 'cancelled')
        elif runtime['limit']:
            self._end(con, rec, 'failed', runtime['limit'])
        elif rec['signal'] == signal.SIGXFSZ or output_state == 'too_large':
            self._end(con, rec, 'failed', 'output_limit')
        elif code != 0:
            if engine_id == 'gnina':
                diag = _diagnose_gnina_stderr(job_dir)
                if diag is not None:
                    rec['diagnostic'] = diag
            self._end(con, rec, 'failed', 'nonzero_exit')
        elif vina_convert_error:
            self._end(con, rec, 'failed', 'prep_failed')
        elif output is None:
            self._end(con, rec, 'failed', 'no_output')
        else:
            self._end(con, rec, 'succeeded')

        if rec.get('status') == 'succeeded':
            try:
                from backend.engine.redock_provenance import build_fair_provenance_manifest
                manifest = build_fair_provenance_manifest(rec, job_dir=job_dir)
                if job_dir.is_dir():
                    (job_dir / 'provenance.json').write_text(
                        json.dumps(manifest, indent=2), encoding='utf-8'
                    )
            except Exception:
                pass

    def _refuse(self, con, rec, code):
        self._end(con, rec, 'failed', code)

    def _start(self, con, rec):
        job_dir = self._job_dir(rec['id'])
        # 1. inputs must be exactly what was submitted
        try:
            for item in rec['inputs'].values():
                path = job_dir / 'inputs' / item['stored_name']
                _safe_regular(path)
                digest, size = sha256_file(path)
                if digest != item['sha256'] or size != item['size']:
                    return self._refuse(con, rec, 'input_changed')
        except (OSError, ValueError):
            return self._refuse(con, rec, 'input_changed')
        engine_id = (rec.get('spec') or {}).get('engine') or 'gnina'
        # 2. GPU must exist unless explicit CPU mode or CPU-only engine was requested
        if engine_id == 'vina':
            cpu_only = True
            gpu = {'mode': 'cpu', 'index': None, 'uuid': None, 'name': 'CPU (AutoDock Vina)',
                   'driver_version': None, 'memory_total_mib': None}
            run_binary = Path((rec.get('binary') or {}).get('path') or '')
            try:
                digest, _ = sha256_file(run_binary)
            except OSError:
                return self._refuse(con, rec, 'vina_unavailable')
        else:
            cpu_only = (rec.get('spec') or {}).get('device') == 'cpu'
            if cpu_only:
                gpu = {'mode': 'cpu', 'index': None, 'uuid': None, 'name': 'CPU (--no_gpu)',
                       'driver_version': None, 'memory_total_mib': None}
            else:
                try:
                    gpu = find_gpu(self.settings)
                except GpuUnavailableError:
                    return self._refuse(con, rec, 'gpu_unavailable')
            # 3. the binary must be the pinned one
            run_binary = self.settings.binary
            try:
                digest, _ = sha256_file(run_binary)
            except OSError:
                return self._refuse(con, rec, 'binary_unavailable')
            if digest != self.settings.binary_sha256:
                return self._refuse(con, rec, 'binary_hash_mismatch')
        # 4. re-verify the argument list, then start
        try:
            if engine_id == 'vina':
                check_vina_argv(rec['argv'], run_binary, job_dir)
            else:
                check_argv(rec['argv'], run_binary, job_dir)
            out = open(os.open(job_dir / 'logs' / 'stdout.log', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'wb')
            err = open(os.open(job_dir / 'logs' / 'stderr.log', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'wb')
        except (OSError, ValueError):
            return self._refuse(con, rec, 'spawn_failed')
        try:
            proc = subprocess.Popen(rec['argv'], shell=False, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                    cwd=job_dir / 'work', env=child_env(self.settings, job_dir / 'work', cpu_only=cpu_only),
                                    start_new_session=True, close_fds=True)
        except (OSError, ValueError, subprocess.SubprocessError):
            out.close()
            err.close()
            return self._refuse(con, rec, 'spawn_failed')
        try:
            if hasattr(os, 'sched_setaffinity') and getattr(proc, 'pid', None):
                os.sched_setaffinity(proc.pid, set(scheduler.plan.docking_cores))
        except (OSError, ValueError, TypeError):
            pass
        applied = True
        try:
            resource.prlimit(proc.pid, resource.RLIMIT_FSIZE, (MAX_OUTPUT_BYTES, MAX_OUTPUT_BYTES))
        except (OSError, ValueError):
            applied = False  # tick-time size checks still apply; recorded below
        rec['status'] = 'running'
        rec['started_at'] = _now()
        rec['gpu'] = gpu
        rec['binary']['sha256'] = digest
        rec['process'] = {'pid': proc.pid, 'pgid': proc.pid, 'start_ticks': start_ticks(proc.pid),
                          'fsize_limit_applied': applied}
        self._event(rec, 'started')
        self._runtime[rec['id']] = {'proc': proc, 'out': out, 'err': err, 'cancel': False, 'limit': None,
                                    'term_sent': None, 'kill_sent': False,
                                    'deadline': time.monotonic() + self.settings.timeout_seconds}
        self._save(con, rec)


async def engine_worker(store):
    try:
        while True:
            await asyncio.sleep(TICK_SECONDS)
            await asyncio.to_thread(store.tick)
    except STORAGE_ERRORS as exc:
        LOGGER.error('Engine worker stopped (%s)', type(exc).__name__)
    finally:
        store.worker_available = False
