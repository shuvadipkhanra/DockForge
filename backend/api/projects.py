"""Local review snapshots; no execution or molecular processing."""
import hashlib
import json
import os
import sqlite3
import stat
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID
from fastapi import Response, APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from backend.config import ROOT
from backend.workspace_preferences import WORKSPACE_LOCK, read_selection
from .original_bytes import validate_original_files, index_original_files

router = APIRouter(tags=['Review projects'])
MAX_BODY = 32 * 1024 * 1024
MAX_FILE_BYTES = 15 * 1024 * 1024
# File.text() can expand invalid input bytes to three-byte replacement characters.
MAX_FILE_TEXT_BYTES = 3 * MAX_FILE_BYTES

class Project(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str
    name: str = Field(min_length=1, max_length=250)
    mode: str = 'Docking project'
    notes: str = ''
    config: dict[str, str] = Field(default_factory=dict)
    configNotes: str = ''
    smiles: str = ''
    library: list[dict[str, str]] = Field(default_factory=list)
    rankMetric: str = 'CNNscore'
    ligMode: str = 'files'
    files: list[dict] = Field(default_factory=list)
    prep_audit: dict | None = None
    validatedProtocol: dict | None = None
    redockOverride: dict | None = None
    # Optional extension. Omit for legacy records; never synthesize original bytes.
    original_files: list[dict] | None = None
    rows: list[dict] = Field(default_factory=list)
    demo: bool = False
    updated: int = 0


def project_id(value):
    try:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(422, 'Invalid project identifier')
    return value


def workspace_root():
    from backend.workspace_preferences import WORKSPACE_ENV, default_workspace_dir
    raw = os.environ.get(WORKSPACE_ENV) or os.environ.get('DOCKFORGE_STORAGE_DIR')
    if raw:
        return Path(raw).expanduser().absolute()
    return default_workspace_dir()


def db_path():
    from backend.auth import get_current_user, normalize_user_id
    user = get_current_user()
    root = workspace_root()
    if user is not None:
        return root / 'users' / normalize_user_id(user.user_id) / 'projects.sqlite3'
    return root / 'projects.sqlite3'


def check_workspace(workspace, *, allow_missing=False):
    # Inspect the configured path itself, not its resolved target. A link in
    # any directory component is not an authorized alternate workspace.
    for directory in reversed((workspace, *workspace.parents)):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            if allow_missing:
                continue
            raise
        if not stat.S_ISDIR(info.st_mode):
            raise OSError('Unsafe project workspace directory')


def check_database_files(path):
    # SQLite may open or recover a journal/WAL as part of an ordinary read.
    # Reject aliases and nonregular files before giving SQLite the pathname.
    for suffix in ('', '-journal', '-wal', '-shm'):
        candidate = path.with_name(path.name + suffix)
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError('Unsafe project storage file')


@contextmanager
def database(*, unavailable_detail='Project storage unavailable'):
    with WORKSPACE_LOCK:
        with _database(unavailable_detail=unavailable_detail) as con:
            yield con


@contextmanager
def _database(*, unavailable_detail):
    try:
        from backend.auth import get_current_user, normalize_user_id
        user = get_current_user()
        path = db_path().absolute()
        selected = read_selection()
        if selected is not None:
            expected_dir = (selected / 'users' / normalize_user_id(user.user_id)) if user is not None else selected
            if path.parent != expected_dir:
                raise OSError("Active workspace differs from saved selection")
            check_workspace(selected)
        check_workspace(path.parent, allow_missing=True)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        check_workspace(path.parent)
        check_database_files(path)
        # Exclusive creation cannot truncate or follow a pre-existing link.
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        check_workspace(path.parent)
        check_database_files(path)
        # The trusted local filesystem must not be concurrently replaced by a
        # hostile same-account process. Do not let SQLite create a missing DB.
        con = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=10)
        try:
            con.execute('PRAGMA foreign_keys=ON')
            with con:
                con.execute('CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, updated INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL, has_results INTEGER NOT NULL, demo INTEGER NOT NULL)')
                con.execute('CREATE TABLE IF NOT EXISTS review_archives (id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE, created INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL, record_digest TEXT NOT NULL)')
                yield con
        finally:
            con.close()
    except (OSError, ValueError, sqlite3.Error):
        # Includes open, query, commit and rollback failures. Do not expose
        # paths or SQLite diagnostics to clients; existing HTTP errors pass through.
        raise HTTPException(503, unavailable_detail) from None


def write_guard(request):
    if request.headers.get('x-studio-request') != 'review-project':
        raise HTTPException(403, 'Missing local project request header')
    origin = request.headers.get('origin')
    if origin and origin != f'{request.url.scheme}://{request.headers.get("host")}':
        raise HTTPException(403, 'Cross-origin write rejected')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def decode_json(payload):
    value = json.loads(payload, object_pairs_hook=unique_object)
    # Reject nonfinite numbers and invalid Unicode before persisting or rendering.
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
    return value


def validate_files(files):
    identities = set()
    for file in files:
        for key in ('id', 'name', 'role'):
            if not isinstance(file.get(key), str) or not file[key].strip():
                raise ValueError('Invalid file identity or metadata')
        size = file.get('size')
        if type(size) is not int or not 0 <= size <= MAX_FILE_BYTES:
            raise ValueError('Invalid recorded file size')
        data = file.get('data')
        if not isinstance(data, str) or len(data.encode('utf-8')) > MAX_FILE_TEXT_BYTES:
            raise ValueError('Invalid stored file text')
        if file['id'] in identities:
            raise ValueError('Duplicate file identity')
        identities.add(file['id'])


class RecordAssociationError(ValueError):
    """A reserved review-record metadata field is inconsistent with its owner."""


VERIFICATION_FLAGS = ('execution_verified', 'association_verified', 'scientifically_validated')


def validate_record_associations(project):
    """Validate explicit references, not the authenticity of opaque content."""
    has_reference = False
    for records in (project.files, project.rows):
        for record in records:
            if 'project_id' in record:
                has_reference = True
                try:
                    reference = project_id(record['project_id'])
                except HTTPException:
                    raise RecordAssociationError('Invalid recorded project identifier') from None
                if reference != project.id:
                    raise RecordAssociationError('Recorded project identifier does not match the owning project')
            if any(flag in record and record[flag] is not False for flag in VERIFICATION_FLAGS):
                raise RecordAssociationError('Unverified record cannot claim scientific verification')
    return has_reference


def canonical_record(record):
    # Exact JSON value semantics, including boolean vs integer; ignore key order.
    return json.dumps(record, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(',', ':'))


def protect_unverified_history(project, previous):
    """Keep historical preview records as-is; do not authorize new transfers."""
    previous = previous or {}
    old_files = {file['id']: file for file in previous.get('files', [])}
    old_originals = index_original_files(previous.get('original_files'))
    new_originals = index_original_files(project.original_files)
    for file in project.files:
        identity = file['id']
        old = old_files.get(identity)
        if (file.get('source') == 'decoded_output_preview'
                or (old is not None and old.get('source') == 'decoded_output_preview')):
            if (old is None or canonical_record(file) != canonical_record(old)
                    or canonical_record(old_originals.get(identity)) != canonical_record(new_originals.get(identity))):
                raise HTTPException(409, 'Unverified preview record cannot be added or changed')
    old_rows = Counter(canonical_record(row) for row in previous.get('rows', [])
                       if row.get('source') == 'decoded_output_preview')
    new_rows = Counter(canonical_record(row) for row in project.rows
                       if row.get('source') == 'decoded_output_preview')
    if new_rows - old_rows:
        raise HTTPException(409, 'Unverified preview record cannot be added or changed')


def validate_project(value, identifier, *, stored=False):
    if not isinstance(value, dict):
        raise ValueError('Project must be a JSON object')
    # All previous server saves serialized all Project fields, including defaults.
    # Do not fill missing fields or coerce stored values silently.
    optional_fields = {'original_files', 'prep_audit', 'validatedProtocol', 'redockOverride'}
    required = set(Project.model_fields) - optional_fields
    if stored and (set(value) - optional_fields) != required:
        raise ValueError('Incomplete stored project')
    project = Project.model_validate(value, strict=True)
    if project.id != identifier or str(UUID(project.id)) != project.id:
        raise ValueError('Project ID mismatch')
    validate_files(project.files)
    validate_record_associations(project)
    if 'original_files' in value:
        validate_original_files(project.original_files, project.files, MAX_FILE_BYTES)
    return project


def checked_payload(payload, digest, identifier):
    try:
        if not isinstance(payload, str) or hashlib.sha256(payload.encode('utf-8')).hexdigest() != digest:
            raise HTTPException(409, 'Stored project checksum mismatch')
        value = decode_json(payload)
        validate_project(value, identifier, stored=True)
    except RecordAssociationError as exc:
        raise HTTPException(409, str(exc)) from None
    except (ValidationError, ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(409, 'Stored project record invalid or identity mismatch') from None
    return value  # Return original decoded fields, not a normalized replacement.


async def bounded_body(request, limit, detail):
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > limit:
            raise HTTPException(413, detail)
        body.extend(part)
    return bytes(body)


def require_json(request):
    if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'JSON required')


@router.get('/projects')
def list_projects():
    with database() as con:
        return [{'id':i,'name':n,'updated':u,'has_results':bool(r),'demo':bool(d)} for i,n,u,r,d in con.execute('SELECT id,name,updated,has_results,demo FROM projects ORDER BY updated DESC')]


from collections import OrderedDict as _OrderedDict
_PROJECT_CACHE: _OrderedDict[tuple[str, str], dict] = _OrderedDict()
_PROJECT_CACHE_MAX = 16


@router.get('/projects/{identifier}')
def get_project(identifier: str, request: Request, response: Response):
    pid = project_id(identifier)
    with database() as con:
        row = con.execute('SELECT payload,digest FROM projects WHERE id=?', (pid,)).fetchone()
    if row is None:
        raise HTTPException(404, 'Project not found')
    digest = str(row[1])
    etag = f'W/"{digest}"'
    headers = {
        'ETag': etag,
        'Cache-Control': 'private, no-cache',
    }
    inm = request.headers.get('if-none-match', '')
    if inm and etag in [t.strip() for t in inm.split(',')]:
        return Response(status_code=304, headers=headers)
    for hk, hv in headers.items():
        response.headers[hk] = hv
    key = (pid, digest)
    cached = _PROJECT_CACHE.get(key)
    if cached is not None:
        _PROJECT_CACHE.move_to_end(key)
        return cached
    parsed = checked_payload(*row, identifier)
    _PROJECT_CACHE[key] = parsed
    if len(_PROJECT_CACHE) > _PROJECT_CACHE_MAX:
        _PROJECT_CACHE.popitem(last=False)
    return parsed


@router.put('/projects/{identifier}')
async def save_project(identifier: str, request: Request):
    write_guard(request)
    project_id(identifier)
    require_json(request)
    body = await bounded_body(request, MAX_BODY, 'Project exceeds 32 MiB JSON limit')
    try:
        p = validate_project(decode_json(body), identifier)
        p.updated = int(time.time() * 1000)
        record = p.model_dump()
        if p.original_files is None:
            record.pop('original_files')
    except RecordAssociationError as exc:
        raise HTTPException(422, str(exc)) from None
    except (ValidationError, ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Invalid project snapshot or identity')
    revision = request.headers.get('x-project-expected-updated')
    if revision is not None:
        if not revision.isascii() or not revision.isdecimal() or len(revision) > 16 or int(revision) > 9007199254740991:
            raise HTTPException(422, 'Invalid expected project revision')
        revision = int(revision)
    with database() as con:
        con.execute('BEGIN IMMEDIATE')
        existing = con.execute('SELECT payload,digest FROM projects WHERE id=?', (identifier,)).fetchone()
        previous = None
        if existing is not None:
            previous = checked_payload(*existing, identifier)
            if revision is not None and revision != previous['updated']:
                raise HTTPException(409, 'Saved project changed; export unsaved edits and reopen before saving')
            # A monotonic revision avoids two saves sharing a millisecond.
            p.updated = max(p.updated, previous['updated'] + 1)
            # An older client must not silently erase originals for retained files.
            retained = {file['id'] for file in p.files}
            previous_originals = index_original_files(previous.get('original_files'))
            new_originals = index_original_files(p.original_files)
            if (previous_originals.keys() & retained) - new_originals.keys():
                raise HTTPException(409, 'Original bytes missing for retained file; reload before saving')
        if previous is None and revision not in (None, 0):
            raise HTTPException(409, 'Saved project no longer exists; export unsaved edits before reopening')
        if previous is not None and revision == 0:
            raise HTTPException(409, 'Project already exists; reopen before saving')
        if validate_record_associations(p) and previous is None:
            raise HTTPException(404, 'Recorded reference requires an existing saved project')
        protect_unverified_history(p, previous)
        record['updated'] = p.updated
        payload = json.dumps(record, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
        digest = hashlib.sha256(payload.encode('utf-8')).hexdigest()
        con.execute('INSERT INTO projects VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,updated=excluded.updated,payload=excluded.payload,digest=excluded.digest,has_results=excluded.has_results,demo=excluded.demo', (identifier,p.name,p.updated,payload,digest,int(bool(p.rows)),int(p.demo)))
    return {'id':identifier,'updated':p.updated,'sha256':digest}


@router.delete('/projects/{identifier}')
async def delete_project(identifier: str, request: Request):
    write_guard(request)
    await bounded_body(request, 0, 'Delete request must have an empty body')
    with database() as con:
        count = con.execute('DELETE FROM projects WHERE id=?', (project_id(identifier),)).rowcount
    if not count:
        raise HTTPException(404, 'Project not found')
    return {'deleted':identifier}
