"""Bounded, create-only backup of local saved snapshots and owned archives."""
import base64
import json
from fastapi import APIRouter, HTTPException, Request, Response
from .projects import (Project, database, project_id, checked_payload, protect_unverified_history,
                       bounded_body, require_json, decode_json, write_guard, VERIFICATION_FLAGS)
from .archives import canonical, digest, describe_with_project, MAX_ARCHIVES
from .imported_records import (table_exists, checked_record, MAX_RECORDS, MAX_BYTES, SCHEMA)

router = APIRouter(tags=['Project backup'])
MAX_PACKAGE = 64 * 1024 * 1024
MAX_SOURCE_BYTES = 24 * 1024 * 1024
MAX_TIMESTAMP = 9007199254740991
FLAGS = dict.fromkeys(VERIFICATION_FLAGS, False)


def exact(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError('Unexpected backup fields')


def validate_backup(data, *, restoring):
    exact(data, ('schema_version', 'project', 'archives', 'imports', *FLAGS))
    if type(data['schema_version']) is not int or data['schema_version'] != 1 or any(data[k] is not False for k in FLAGS):
        raise ValueError('Invalid backup version or verification flags')
    project = data['project']
    exact(project, ('id', 'payload', 'sha256'))
    identifier = project_id(project['id'])
    saved = checked_payload(project['payload'], project['sha256'], identifier)
    if type(saved['updated']) is not int or not 0 < saved['updated'] <= MAX_TIMESTAMP:
        raise ValueError('Invalid saved timestamp')
    if restoring:
        protect_unverified_history(Project.model_validate(saved, strict=True), None)
    archives, imports = data['archives'], data['imports']
    if not isinstance(archives, list) or len(archives) > MAX_ARCHIVES or not isinstance(imports, list) or len(imports) > MAX_RECORDS:
        raise ValueError('Invalid backup record limits')
    source_size = len(project['payload'].encode('utf-8'))
    archive_rows, import_rows, archive_ids, import_ids, hashes = [], [], set(), set(), set()
    for entry in archives:
        exact(entry, ('id', 'project_id', 'created', 'payload', 'sha256', 'record_digest'))
        aid = project_id(entry['id'])
        if entry['project_id'] != identifier or aid in archive_ids or type(entry['created']) is not int or not 0 < entry['created'] <= MAX_TIMESTAMP:
            raise ValueError('Invalid archive association or identity')
        archive_ids.add(aid)
        _, snapshot = describe_with_project(identifier, aid, entry['created'], entry['payload'], entry['sha256'], entry['record_digest'])
        if restoring:
            protect_unverified_history(Project.model_validate(snapshot, strict=True), None)
        source_size += len(entry['payload'].encode('utf-8'))
        archive_rows.append((aid, identifier, entry['created'], entry['payload'], entry['sha256'], entry['record_digest']))
    for entry in imports:
        exact(entry, ('id', 'project_id', 'name', 'created', 'size', 'sha256', 'data_base64', 'record_digest'))
        rid = project_id(entry['id'])
        encoded = entry['data_base64']
        if entry['project_id'] != identifier or rid in import_ids or type(entry['created']) is not int or not 0 < entry['created'] <= MAX_TIMESTAMP or not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_BYTES + 2) // 3):
            raise ValueError('Invalid manual record association or identity')
        raw = base64.b64decode(encoded, validate=True)
        source_size += len(raw)
        if base64.b64encode(raw).decode('ascii') != encoded:
            raise ValueError('Invalid manual record encoding')
        row = (rid, entry['name'], entry['created'], entry['size'], entry['sha256'], raw, entry['record_digest'])
        metadata, _ = checked_record(identifier, row)
        if metadata['sha256'] in hashes:
            raise ValueError('Duplicate manual record')
        hashes.add(metadata['sha256']); import_ids.add(rid)
        import_rows.append((rid, identifier, *row[1:]))
    if source_size > MAX_SOURCE_BYTES:
        raise HTTPException(413, 'Project backup exceeds bounded source limit; use cold workspace backup')
    return saved, archive_rows, import_rows


@router.get('/projects/{identifier}/backup')
def download_backup(identifier: str):
    identifier = project_id(identifier)
    with database() as con:
        con.execute('BEGIN')
        info = con.execute('SELECT length(CAST(payload AS BLOB)) FROM projects WHERE id=?', (identifier,)).fetchone()
        if info is None:
            raise HTTPException(404, 'Project not found')
        count, total = con.execute('SELECT count(*),coalesce(sum(length(CAST(payload AS BLOB))),0) FROM review_archives WHERE project_id=?', (identifier,)).fetchone()
        has_imports = table_exists(con)
        n, size, largest = con.execute('SELECT count(*),coalesce(sum(length(content)),0),coalesce(max(length(content)),0) FROM imported_records WHERE project_id=?', (identifier,)).fetchone() if has_imports else (0,0,0)
        if count > MAX_ARCHIVES or n > MAX_RECORDS or largest > MAX_BYTES:
            raise HTTPException(409, 'Stored backup record limits exceeded')
        if info[0] is None or info[0] + total + size > MAX_SOURCE_BYTES:
            raise HTTPException(413, 'Project backup exceeds bounded export limit; use cold workspace backup')
        payload, sha, name, updated, has_results, demo = con.execute('SELECT payload,digest,name,updated,has_results,demo FROM projects WHERE id=?', (identifier,)).fetchone()
        archive_rows = con.execute('SELECT id,project_id,created,payload,digest,record_digest FROM review_archives WHERE project_id=? ORDER BY id', (identifier,)).fetchall()
        import_rows = con.execute('SELECT id,project_id,name,created_at_ms,size,sha256,content,record_digest FROM imported_records WHERE project_id=? ORDER BY id', (identifier,)).fetchall() if has_imports else []
        try:
            data = {'schema_version': 1, 'project': {'id': identifier, 'payload': payload, 'sha256': sha},
                    'archives': [dict(zip(('id','project_id','created','payload','sha256','record_digest'), row)) for row in archive_rows],
                    'imports': [dict(zip(('id','project_id','name','created','size','sha256','data_base64','record_digest'), (*row[:6],base64.b64encode(row[6]).decode('ascii'),row[7]))) for row in import_rows], **FLAGS}
            project, _, _ = validate_backup(data, restoring=False)
            if (name,updated,has_results,demo) != (project['name'],project['updated'],int(bool(project['rows'])),int(project['demo'])):
                raise ValueError('Inconsistent project index')
            package = canonical({'backup':data,'sha256':digest(canonical(data))})
        except (TypeError, ValueError, RecursionError, OverflowError):
            raise HTTPException(409, 'Stored project backup integrity mismatch') from None
    if len(package) > MAX_PACKAGE:
        raise HTTPException(413, 'Project backup exceeds bounded export limit; use cold workspace backup')
    return Response(package, media_type='application/json', headers={'Content-Disposition':f'attachment; filename="project-{identifier}-backup.json"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@router.post('/projects/restore', status_code=201)
async def restore_backup(request: Request):
    write_guard(request)
    require_json(request)
    raw = await bounded_body(request, MAX_PACKAGE, 'Backup exceeds 64 MiB JSON limit')
    try:
        package = decode_json(raw)
        exact(package, ('backup', 'sha256'))
        data = package['backup']
        if digest(canonical(data)) != package['sha256']:
            raise ValueError('Backup checksum mismatch')
        project, archives, imports = validate_backup(data, restoring=True)
        identifier = project['id']
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise HTTPException(422, 'Invalid project backup checksum, metadata or record association') from None
    with database() as con:
        con.execute('BEGIN IMMEDIATE')
        if con.execute('SELECT 1 FROM projects WHERE id=?', (identifier,)).fetchone():
            raise HTTPException(409, 'Project already exists; restore to a separate workspace')
        for row in archives:
            if con.execute('SELECT 1 FROM review_archives WHERE id=?', (row[0],)).fetchone():
                raise HTTPException(409, 'Archive identifier already exists; restore to a separate workspace')
        if imports and table_exists(con):
            for row in imports:
                if con.execute('SELECT 1 FROM imported_records WHERE id=?', (row[0],)).fetchone():
                    raise HTTPException(409, 'Manual record identifier already exists; restore to a separate workspace')
        con.execute('INSERT INTO projects VALUES (?,?,?,?,?,?,?)', (identifier,project['name'],project['updated'],data['project']['payload'],data['project']['sha256'],int(bool(project['rows'])),int(project['demo'])))
        con.executemany('INSERT INTO review_archives VALUES (?,?,?,?,?,?)', archives)
        if imports:
            con.execute(SCHEMA)
            con.executemany('INSERT INTO imported_records VALUES (?,?,?,?,?,?,?,?)', imports)
    return {'id':identifier, 'updated':project['updated'], 'sha256':data['project']['sha256']}
