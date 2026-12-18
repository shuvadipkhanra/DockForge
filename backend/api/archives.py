"""Immutable archives of saved review records; no scientific computation."""
import hashlib
import json
import time
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .original_bytes import index_original_files
from .projects import (database, project_id, checked_payload, write_guard,
                       bounded_body, require_json, decode_json)

router = APIRouter(tags=['Review archives'])
MAX_ARCHIVES = 20
MAX_CAPTURE_BODY = 4096

class Capture(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(',', ':')).encode('utf-8')


def manifest_file(file, originals):
    summary = {'id': file['id'], 'name': file['name'], 'role': file['role'],
               'stored_utf8_bytes': len(file['data'].encode('utf-8')),
               'sha256': digest(file['data'].encode('utf-8'))}
    original = originals.get(file['id'])
    if original is not None:
        summary['original_bytes'] = {'size': file['size'], 'sha256': original['sha256']}
    return summary


def manifest(p, sha):
    """Summarize a payload already validated by checked_payload."""
    originals = index_original_files(p.get('original_files'))
    return {'schema_version': 1, 'project_id': p['id'], 'project_name': p['name'],
            'saved_at_ms': p['updated'], 'snapshot_sha256': sha,
            'source': 'synthetic_demo' if p['demo'] else 'user_supplied_review',
            'scientifically_validated': False, 'execution_verified': False,
            'file_hash_basis': 'UTF-8 encoded stored text, not original upload bytes',
            'files': [manifest_file(f, originals) for f in p['files']],
            'result_row_count': len(p['rows']), 'results_sha256': digest(canonical(p['rows'])),
            'recorded_config_sha256': digest(canonical(p['config']))}


def saved(con, identifier):
    row = con.execute('SELECT payload,digest FROM projects WHERE id=?', (project_id(identifier),)).fetchone()
    if row is None:
        raise HTTPException(404, 'Project not found')
    payload, sha = row
    return payload, sha, checked_payload(payload, sha, identifier)


@router.get('/projects/{identifier}/archive-preview')
def preview(identifier: str):
    with database() as con:
        _, sha, project = saved(con, identifier)
        return manifest(project, sha)


@router.post('/projects/{identifier}/archives', status_code=201,
             openapi_extra={'requestBody': {'required': True, 'content': {
                 'application/json': {'schema': Capture.model_json_schema()}}}})
async def capture(identifier: str, request: Request):
    write_guard(request)
    project_id(identifier)
    require_json(request)
    raw = await bounded_body(request, MAX_CAPTURE_BODY, 'Archive capture exceeds 4 KiB JSON limit')
    try:
        body = Capture.model_validate(decode_json(raw), strict=True)
    except (ValidationError, ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Invalid archive capture metadata') from None
    with database() as con:
        con.execute('BEGIN IMMEDIATE')
        payload, sha, project = saved(con, identifier)
        if sha != body.expected_sha256:
            raise HTTPException(409, 'Saved project changed; reopen archive preview')
        m = manifest(project, sha)
        if con.execute('SELECT COUNT(*) FROM review_archives WHERE project_id=?', (identifier,)).fetchone()[0] >= MAX_ARCHIVES:
            raise HTTPException(409, 'Archive limit reached (20 per project)')
        aid, created = str(uuid4()), int(time.time()*1000)
        con.execute('INSERT INTO review_archives VALUES (?,?,?,?,?,?)', (aid, identifier, created, payload, sha, digest(canonical([aid, identifier, created, sha]))))
        return {'archive_id': aid, 'created_at_ms': created, **m}


def require_archive_owner(con, identifier):
    """Check owner existence without depending on its mutable payload."""
    identifier = project_id(identifier)
    if con.execute('SELECT 1 FROM projects WHERE id=?', (identifier,)).fetchone() is None:
        raise HTTPException(404, 'Project not found')
    return identifier


@router.get('/projects/{identifier}/archives')
def listing(identifier: str):
    with database() as con:
        con.execute('BEGIN')
        identifier = require_archive_owner(con, identifier)
        rows = con.execute('SELECT id,created,payload,digest,record_digest FROM review_archives WHERE project_id=? ORDER BY created DESC,id', (identifier,)).fetchall()
    return [describe(identifier, *row) for row in rows]


def describe_with_project(identifier, aid, created, payload, sha, record_digest):
    try:
        if project_id(aid) != aid or type(created) is not int or not isinstance(sha, str):
            raise ValueError('Invalid archive metadata')
        if digest(canonical([aid, identifier, created, sha])) != record_digest:
            raise ValueError('Archive record checksum mismatch')
    except (HTTPException, ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(409, 'Archive record checksum or identity mismatch') from None
    project = checked_payload(payload, sha, identifier)
    return {'archive_id': aid, 'created_at_ms': created, **manifest(project, sha)}, project


def describe(identifier, *row):
    description, _ = describe_with_project(identifier, *row)
    return description


@router.get('/projects/{identifier}/archives/{archive_id}')
def retrieve(identifier: str, archive_id: str):
    with database() as con:
        con.execute('BEGIN')
        identifier = require_archive_owner(con, identifier)
        row = con.execute('SELECT id,created,payload,digest,record_digest FROM review_archives WHERE project_id=? AND id=?', (identifier, project_id(archive_id))).fetchone()
    if row is None:
        raise HTTPException(404, 'Archive not found in project')
    return {'manifest': describe(identifier, *row), 'snapshot_json': row[2]}
