"""Project-owned, opaque manual byte archives. No parsing or job association."""
import base64
import hashlib
import re
import sqlite3
import time
from contextlib import contextmanager
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response

from .archives import canonical, require_archive_owner, saved
from .projects import (bounded_body, database, decode_json, project_id,
                       require_json, write_guard)

router = APIRouter(tags=['Manual byte archives'])
MAX_BYTES = 1024 * 1024
MAX_RECORDS = 20
SCHEMA = '''CREATE TABLE IF NOT EXISTS imported_records (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL, created_at_ms INTEGER NOT NULL, size INTEGER NOT NULL,
    sha256 TEXT NOT NULL, content BLOB NOT NULL, record_digest TEXT NOT NULL,
    UNIQUE(project_id, sha256))'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


def valid_name(value):
    return (isinstance(value, str) and 0 < len(value) <= 200
            and bool(value.strip()) and value not in ('.', '..')
            and not any(c in '/\\' or ord(c) < 32 or 127 <= ord(c) < 160 for c in value))


def record_metadata(identifier, rid, name, created, size, sha):
    return {'record_id': rid, 'project_id': identifier, 'name': name,
            'created_at_ms': created, 'size': size, 'sha256': sha,
            'source': 'manual_import', 'execution_verified': False,
            'association_verified': False, 'scientifically_validated': False}


@contextmanager
def transaction(write=False):
    # Reuse the existing workspace path and project deletion transaction semantics.
    try:
        with database(unavailable_detail='Manual archive storage unavailable') as con:
            con.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield con
    except (sqlite3.Error, OSError):
        raise HTTPException(503, 'Manual archive storage unavailable') from None


def table_exists(con):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='imported_records'").fetchone() is not None


def checked_record(identifier, row):
    rid, name, created, size, sha, raw, recorded_digest = row
    try:
        if (project_id(rid) != rid or not valid_name(name)
                or type(created) is not int or created <= 0
                or type(size) is not int or not 0 <= size <= MAX_BYTES
                or not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha)
                or not isinstance(raw, bytes) or len(raw) != size or digest(raw) != sha):
            raise ValueError('Invalid stored metadata or bytes')
        metadata = record_metadata(identifier, rid, name, created, size, sha)
        if digest(canonical(metadata)) != recorded_digest:
            raise ValueError('Invalid record checksum')
    except (HTTPException, ValueError, TypeError, OverflowError):
        raise HTTPException(409, 'Manual archive record integrity mismatch') from None
    return metadata, raw


def read_rows(con, identifier, rid=None):
    if not table_exists(con):
        return []
    # Never materialize an unexpectedly oversized stored blob. Limit row count
    # even if the database has been externally altered.
    fields = ('id,name,created_at_ms,size,sha256,'
              'CASE WHEN length(content)<=? THEN content ELSE NULL END,record_digest')
    sql = f'SELECT {fields} FROM imported_records WHERE project_id=?'
    params = [MAX_BYTES, identifier]
    if rid is not None:
        sql += ' AND id=?'
        params.append(rid)
    sql += ' ORDER BY created_at_ms DESC,id LIMIT ?'
    params.append(MAX_RECORDS + 1 if rid is None else 1)
    rows = con.execute(sql, params).fetchall()
    if len(rows) > MAX_RECORDS:
        raise HTTPException(409, 'Manual archive record limit exceeded in storage')
    return [checked_record(identifier, row) for row in rows]


async def import_payload(request):
    require_json(request)
    limit = 4 * ((MAX_BYTES + 2) // 3) + 4096
    body = await bounded_body(request, limit, 'Manual archive request too large')
    try:
        value = decode_json(body)
        if not isinstance(value, dict) or set(value) != {'name', 'data_base64', 'sha256'}:
            raise ValueError('Invalid fields')
        name, encoded, sha = value['name'], value['data_base64'], value['sha256']
        if not valid_name(name) or not isinstance(encoded, str) or not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha):
            raise ValueError('Invalid metadata')
        if len(encoded) > 4 * ((MAX_BYTES + 2) // 3):
            raise HTTPException(413, 'Manual archive file too large')
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_BYTES:
            raise HTTPException(413, 'Manual archive file too large')
        if base64.b64encode(raw).decode('ascii') != encoded or digest(raw) != sha:
            raise ValueError('Invalid encoding or checksum')
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Invalid manual archive metadata, encoding or checksum') from None
    return name, raw, sha


@router.post('/projects/{identifier}/imported-records', status_code=201)
async def import_record(identifier: str, request: Request):
    write_guard(request)
    identifier = project_id(identifier)
    name, raw, sha = await import_payload(request)
    with transaction(write=True) as con:
        saved(con, identifier)  # Require an existing, valid saved project on import.
        con.execute(SCHEMA)
        records = read_rows(con, identifier)
        if any(metadata['sha256'] == sha for metadata, _ in records):
            raise HTTPException(409, 'Identical bytes already imported in project')
        if len(records) >= MAX_RECORDS:
            raise HTTPException(409, 'Manual archive limit reached')
        rid, created = str(uuid4()), int(time.time() * 1000)
        metadata = record_metadata(identifier, rid, name, created, len(raw), sha)
        con.execute('INSERT INTO imported_records VALUES (?,?,?,?,?,?,?,?)',
                    (rid, identifier, name, created, len(raw), sha, raw, digest(canonical(metadata))))
    return metadata


@router.get('/projects/{identifier}/imported-records')
def list_records(identifier: str):
    with transaction() as con:
        identifier = require_archive_owner(con, identifier)
        return [metadata for metadata, _ in read_rows(con, identifier)]


def get_record(identifier, rid):
    with transaction() as con:
        identifier = require_archive_owner(con, identifier)
        records = read_rows(con, identifier, project_id(rid))
    if not records:
        raise HTTPException(404, 'Manual archive record not found in project')
    return records[0]


@router.get('/projects/{identifier}/imported-records/{rid}')
def retrieve_record(identifier: str, rid: str):
    metadata, _ = get_record(identifier, rid)
    return metadata


@router.get('/projects/{identifier}/imported-records/{rid}/content')
def retrieve_content(identifier: str, rid: str):
    _, raw = get_record(identifier, rid)
    return Response(raw, media_type='application/octet-stream', headers={
        'Content-Disposition': f'attachment; filename="{rid}.bin"',
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})
