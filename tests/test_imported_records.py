"""Opaque, harmless byte records; no engine or scientific data."""
import asyncio
import base64
import hashlib
import sqlite3
from uuid import UUID

import httpx
import pytest

from backend.main import app

from test_projects import HEAD, ID, URL, req, save, workspace

OTHER = '70cb75f3-cb16-4f21-b9db-40867d1bbb92'
RAW = b'\xef\xbb\xbfsynthetic notes\x00\xff\r\n'
TABLE = 'imported_records'


def route(owner=ID):
    return f'{URL}/{owner}/imported-records'


def payload(raw=RAW, name='notes.bin'):
    return {'name': name, 'data_base64': base64.b64encode(raw).decode('ascii'),
            'sha256': hashlib.sha256(raw).hexdigest()}


def put(raw=RAW, owner=ID, **kwargs):
    return req('POST', route(owner), json=payload(raw), headers=HEAD, **kwargs)


def create():
    assert save().status_code == 200
    response = put()
    assert response.status_code == 201, response.text
    return response.json()


def test_exact_bytes_and_provenance(workspace):
    row = create()
    assert str(UUID(row['record_id'])) == row['record_id']
    assert row['project_id'] == ID and row['source'] == 'manual_import'
    assert row['size'] == len(RAW) and row['sha256'] == payload()['sha256']
    assert row['name'] == 'notes.bin' and row['created_at_ms'] > 0
    assert all(row[k] is False for k in ('execution_verified', 'association_verified', 'scientifically_validated'))
    path = route() + '/' + row['record_id']
    assert req('GET', path).json() == row
    assert req('GET', route()).json() == [row]
    response = req('GET', path + '/content')
    assert response.content == RAW and response.headers['content-type'] == 'application/octet-stream'
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['content-disposition'].startswith('attachment;')
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        assert con.execute(f'SELECT content FROM {TABLE}').fetchone()[0] == RAW


def test_duplicate_and_scope(workspace):
    row = create()
    duplicate = req('POST', route(), json=payload(name='other.bin'), headers=HEAD)
    assert duplicate.status_code == 409
    assert req('PUT', URL+'/'+OTHER, json={'id':OTHER,'name':'Other synthetic'}, headers=HEAD).status_code == 200
    second = put(owner=OTHER).json()
    assert second['record_id'] != row['record_id'] and second['project_id'] == OTHER
    assert req('GET', route(OTHER)+'/'+row['record_id']).status_code == 404
    assert req('GET', route(OTHER)+'/'+row['record_id']+'/content').status_code == 404
    assert req('GET', route()).json() == [row]
    assert req('GET', route(OTHER)).json() == [second]


def test_guards_and_no_mutation(workspace):
    row = create()
    path = route()+'/'+row['record_id']
    assert req('POST', route(), json=payload(b'new')).status_code == 403
    assert req('POST', route(), json=payload(b'new'), headers={**HEAD,'Origin':'https://example.invalid'}).status_code == 403
    for method in ('PUT','PATCH','DELETE'):
        assert req(method, path, headers=HEAD).status_code == 405
    assert req('GET', route()).json() == [row]


@pytest.mark.parametrize('change', [
    {'sha256':'0'*64}, {'data_base64':'!!'}, {'name':'../outside'},
    {'execution_verified':True}, {'name':''}, {'data_base64':'YQ'},
])
def test_rejected_metadata(change):
    assert save().status_code == 200
    assert req('POST', route(), json={**payload(), **change}, headers=HEAD).status_code == 422
    assert req('GET', route()).json() == []


def test_limits(monkeypatch):
    from backend.api import imported_records as module
    monkeypatch.setattr(module, 'MAX_BYTES', 8)
    monkeypatch.setattr(module, 'MAX_RECORDS', 2)
    assert save().status_code == 200
    assert put(b'123456789').status_code == 413
    assert put(b'12345678').status_code == 201
    assert put(b'2').status_code == 201
    assert put(b'3').status_code == 409
    assert len(req('GET', route()).json()) == 2
    assert req('POST', route(), content=b'x'*10000, headers={**HEAD,'Content-Type':'application/json'}).status_code == 413


@pytest.mark.parametrize('column,value', [('content',b'changed'), ('name','altered.bin'), ('created_at_ms',1)])
def test_corruption_fails_closed(workspace,column,value):
    row = create()
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute(f'UPDATE {TABLE} SET {column}=?',(value,))
    path = route()+'/'+row['record_id']
    assert req('GET', path).status_code == 409
    assert req('GET', path+'/content').status_code == 409
    assert req('GET', route()).status_code == 409
    assert put(b'new').status_code == 409


def test_missing_and_deleted_owner(workspace):
    assert put().status_code == 404
    assert req('GET', route()).status_code == 404
    row = create()
    assert req('DELETE', URL+'/'+ID, headers=HEAD).status_code == 200
    assert save().status_code == 200
    assert req('GET', route()).json() == []
    assert req('GET', route()+'/'+row['record_id']).status_code == 404


def test_legacy_project_and_snapshot_unchanged(workspace):
    assert save().status_code == 200
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        before = con.execute('SELECT * FROM projects').fetchall()
        archives = con.execute('SELECT * FROM review_archives').fetchall()
    assert req('GET', route()).json() == []
    assert put().status_code == 201
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        assert con.execute('SELECT * FROM projects').fetchall() == before
        assert con.execute('SELECT * FROM review_archives').fetchall() == archives


def test_history_access_with_corrupt_current_project(workspace):
    row = create()
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute("UPDATE projects SET payload='{}'")
    assert req('GET', route()).json() == [row]
    assert put(b'new').status_code == 409


def test_oversized_stored_bytes_rejected(workspace):
    row = create()
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute(f'UPDATE {TABLE} SET content=zeroblob(1048577)')
    assert req('GET', route()+'/'+row['record_id']+'/content').status_code == 409


def test_changed_owner_detected(workspace):
    row = create()
    assert req('PUT', URL+'/'+OTHER, json={'id':OTHER,'name':'Other synthetic'}, headers=HEAD).status_code == 200
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute(f'UPDATE {TABLE} SET project_id=?',(OTHER,))
    assert req('GET', route()+'/'+row['record_id']).status_code == 404
    assert req('GET', route(OTHER)+'/'+row['record_id']).status_code == 409


def test_same_name_distinct_bytes_and_empty(workspace):
    row = create()
    other = put(b'').json()
    assert other['name'] == row['name'] and other['record_id'] != row['record_id']
    assert req('GET', route()+'/'+other['record_id']+'/content').content == b''


@pytest.mark.parametrize('operation', ['import', 'list', 'metadata', 'content'])
def test_invalid_workspace_returns_storage_unavailable(workspace, monkeypatch, operation):
    row = create()
    db = workspace / 'projects.sqlite3'
    original_db = db.read_bytes()
    invalid_workspace = workspace / 'not-a-directory'
    invalid_workspace.write_bytes(b'synthetic sentinel')
    record_path = route() + '/' + row['record_id']
    requests = {
        'import': ('POST', route(), {'json': payload(b'new'), 'headers': HEAD}),
        'list': ('GET', route(), {}),
        'metadata': ('GET', record_path, {}),
        'content': ('GET', record_path + '/content', {}),
    }
    method, path, kwargs = requests[operation]

    async def request_with_invalid_workspace():
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1:8505') as client:
            return await client.request(method, path, **kwargs)

    with monkeypatch.context() as patch:
        patch.setenv('GNINA_STUDIO_WORKSPACE', str(invalid_workspace))
        response = asyncio.run(request_with_invalid_workspace())
    assert response.status_code == 503, response.text
    assert response.json() == {'detail': 'Manual archive storage unavailable'}
    assert str(workspace) not in response.text
    assert invalid_workspace.read_bytes() == b'synthetic sentinel'
    assert db.read_bytes() == original_db
    with sqlite3.connect(db) as con:
        assert con.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert con.execute('PRAGMA foreign_key_check').fetchall() == []
    assert req('GET', route()).json() == [row]
    assert req('GET', record_path + '/content').content == RAW
