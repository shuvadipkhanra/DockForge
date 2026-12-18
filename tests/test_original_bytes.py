"""GS-07B3: generic synthetic bytes, no scientific fixtures."""
import asyncio
import base64
import hashlib
import json
import sqlite3
from pathlib import Path

import httpx
import pytest

from backend.main import app

PID = '1f5c36c1-7e2d-4b4d-8bd9-d22695dc3198'
OTHER = '371f44e5-9e5e-4ca0-9354-ec1184bcae40'
PATH = '/api/v1/projects/' + PID
HEAD = {'X-Studio-Request': 'review-project'}


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    path = tmp_path / 'workspace'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(path))
    return path


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def request(method, path=PATH, **kwargs):
    async def call():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                     base_url='http://127.0.0.1:8505') as client:
            return await client.request(method, path, **kwargs)
    return asyncio.run(call())


def sample(raw=b'\xef\xbb\xbfHello\r\n\xff\x00', name='synthetic.bin', pid=PID):
    return {'id': pid, 'name': 'Synthetic byte fixture',
            'files': [{'id': 'file-a', 'name': name, 'role': 'artifact',
                       'size': len(raw), 'data': raw.decode('utf-8-sig', errors='replace')}],
            'original_files': [{'file_id': 'file-a', 'encoding': 'base64',
                                'data_base64': base64.b64encode(raw).decode('ascii'),
                                'sha256': sha(raw)}]}


def save(p):
    return request('PUT', '/api/v1/projects/' + p['id'], json=p, headers=HEAD)


def capture():
    preview = request('GET', PATH+'/archive-preview')
    assert preview.status_code == 200, preview.text
    result = request('POST', PATH+'/archives', json={'expected_sha256': preview.json()['snapshot_sha256']}, headers=HEAD)
    assert result.status_code == 201, result.text
    return result.json()['archive_id']


def rows(workspace):
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        return [con.execute('SELECT * FROM '+table+' ORDER BY id').fetchall()
                for table in ('projects', 'review_archives')]


@pytest.mark.parametrize('raw', [b'', b'\x00\xff\xfe\x80\r\n', b'\xef\xbb\xbfhello\r\n', 'héllo 🌱'.encode()])
def test_exact_original_roundtrip_and_archive(raw):
    p = sample(raw)
    assert save(p).status_code == 200
    stored = request('GET').json()
    assert stored['original_files'] == p['original_files']
    assert base64.b64decode(stored['original_files'][0]['data_base64']) == raw
    assert stored['files'] == p['files']
    aid = capture()
    a = request('GET', PATH+'/archives/'+aid).json()
    assert json.loads(a['snapshot_json'])['original_files'] == p['original_files']
    assert sha(a['snapshot_json'].encode()) == a['manifest']['snapshot_sha256']
    assert a['manifest']['schema_version'] == 1
    f = a['manifest']['files'][0]
    assert f['sha256'] == sha(p['files'][0]['data'].encode())
    assert f['original_bytes'] == {'size': len(raw), 'sha256': sha(raw)}
    assert save({**stored, 'notes': 'later'}).status_code == 200
    assert request('GET', PATH+'/archives/'+aid).json() == a


@pytest.mark.parametrize('case', ['bad_base64', 'noncanonical', 'bad_hash', 'size', 'preview', 'duplicate', 'orphan', 'encoding', 'extra', 'null', 'empty', 'boolean', 'surrogate'])
def test_invalid_original_file_metadata_rejected_without_mutation(case, workspace):
    p = sample(b'\x00')
    assert save(p).status_code == 200
    before = rows(workspace)
    entry = p['original_files'][0]
    if case == 'bad_base64': entry['data_base64'] = 'AA!!'
    if case == 'noncanonical': entry['data_base64'] = 'AB=='  # decodes to same byte, nonzero padding bits
    if case == 'bad_hash': entry['sha256'] = '0'*64
    if case == 'size': p['files'][0]['size'] = 2
    if case == 'preview': p['files'][0]['data'] = 'not the byte preview'
    if case == 'duplicate': p['original_files'].append(dict(entry))
    if case == 'orphan': entry['file_id'] = 'missing'
    if case == 'encoding': entry['encoding'] = 'hex'
    if case == 'extra': entry['path'] = '../../outside'
    if case == 'null': p['original_files'] = None
    if case == 'empty': p['original_files'] = []
    if case == 'boolean': entry['data_base64'] = True
    if case == 'surrogate': entry['data_base64'] = 'é'
    assert save(p).status_code == 422
    assert rows(workspace) == before


def test_legacy_records_and_arbitrary_file_metadata_remain_exact():
    p = sample(b'old')
    del p['original_files']
    p['files'][0]['original_files'] = {'legacy': 'opaque arbitrary metadata'}
    p['files'][0]['size'] = 10  # legacy size is recorded, not proven
    assert save(p).status_code == 200
    stored = request('GET').json()
    assert 'original_files' not in stored
    assert stored['files'] == p['files']
    aid = capture()
    a = request('GET', PATH+'/archives/'+aid).json()
    assert 'original_files' not in json.loads(a['snapshot_json'])
    assert 'original_bytes' not in a['manifest']['files'][0]
    assert save(stored).status_code == 200
    assert request('GET', PATH+'/archives/'+aid).json() == a


def test_legacy_client_cannot_silently_drop_bytes(workspace):
    p = sample()
    assert save(p).status_code == 200
    old = rows(workspace)
    del p['original_files']
    assert save(p).status_code == 409
    assert rows(workspace) == old
    # Explicit removal of the file is permitted; archived copies survive.
    aid = capture()
    p['files'] = []
    assert save(p).status_code == 200
    assert 'original_files' not in request('GET').json()
    assert request('GET', PATH+'/archives/'+aid).status_code == 200


def test_corruption_of_current_bytes_rejected_but_archive_recoverable(workspace):
    assert save(sample()).status_code == 200
    aid = capture()
    a = request('GET', PATH+'/archives/'+aid).json()
    p = request('GET').json()
    p['original_files'][0]['sha256'] = '0'*64
    raw = json.dumps(p)
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute('UPDATE projects SET payload=?,digest=? WHERE id=?', (raw, sha(raw.encode()), PID))
    old = rows(workspace)
    assert request('GET').status_code == 409
    assert request('GET', PATH+'/archive-preview').status_code == 409
    assert request('GET', PATH+'/archives/'+aid+'/comparison').status_code == 409
    assert save(sample()).status_code == 409
    assert request('GET', PATH+'/archives').status_code == 200
    assert request('GET', PATH+'/archives/'+aid).json() == a
    assert rows(workspace) == old


def test_corrupted_archive_original_bytes_rejected_even_with_updated_envelope(workspace):
    from backend.api.archives import canonical
    assert save(sample()).status_code == 200
    aid = capture()
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        created, payload = con.execute('SELECT created,payload FROM review_archives WHERE id=?',(aid,)).fetchone()
        p = json.loads(payload)
        p['original_files'][0]['data_base64'] = 'AAAA'
        payload = json.dumps(p)
        digest = sha(payload.encode())
        con.execute('UPDATE review_archives SET payload=?,digest=?,record_digest=? WHERE id=?',
                    (payload,digest,sha(canonical([aid,PID,created,digest])),aid))
    before = rows(workspace)
    assert request('GET',PATH+'/archives/'+aid).status_code == 409
    assert request('GET',PATH+'/archives').status_code == 409
    assert request('GET',PATH+'/archives/'+aid+'/comparison').status_code == 409
    assert rows(workspace) == before


def test_same_preview_distinct_bytes_detected_in_comparison():
    # Both single bytes decode to the same replacement character and have equal size.
    assert save(sample(b'\xff')).status_code == 200
    aid = capture()
    assert save(sample(b'\xfe')).status_code == 200
    r = request('GET', PATH+'/archives/'+aid+'/comparison').json()
    assert r['schema_version'] == 2 and r['review_content_changed'] and r['files_changed']
    f = r['file_changes'][0]
    assert f['status'] == 'changed' and f['original_bytes_changed'] is True
    assert f['archived']['sha256'] == f['current']['sha256']
    assert f['archived']['original_bytes']['sha256'] != f['current']['original_bytes']['sha256']
    assert all(r[k] is False for k in ('execution_verified','association_verified','scientifically_validated'))


def test_workspace_confined_and_project_isolated(workspace):
    p = sample(b'bytes', '../escape.bin')
    assert save(p).status_code == 200
    aid = capture()
    assert save(sample(b'other', pid=OTHER)).status_code == 200
    assert request('GET', '/api/v1/projects/'+OTHER).json()['original_files'] != p['original_files']
    assert request('GET', '/api/v1/projects/'+OTHER+'/archives/'+aid).status_code == 404
    assert not (workspace.parent/'escape.bin').exists()
    assert {f.name for f in workspace.iterdir()} == {'projects.sqlite3'}
    assert request('PUT', PATH, json=p).status_code == 403
    assert request('PUT', PATH, json=p, headers={**HEAD,'Origin':'https://example.invalid'}).status_code == 403


def test_existing_limits_apply_to_original_bytes(monkeypatch):
    monkeypatch.setattr('backend.api.projects.MAX_FILE_BYTES', 2)
    assert save(sample(b'123')).status_code == 422
    assert save(sample(b'12')).status_code == 200
    monkeypatch.setattr('backend.api.projects.MAX_BODY', 40)
    assert save(sample(b'12')).status_code == 413


def test_mixed_records_exact_identity_and_extension_order_semantics():
    p = sample(b'first', name='same.bin')
    second = sample(b'second', name='same.bin')
    second['files'][0]['id'] = '__proto__'
    second['original_files'][0]['file_id'] = '__proto__'
    p['files'].extend(second['files'])
    p['original_files'].extend(second['original_files'])
    p['files'].append({'id': 'legacy', 'name': 'same.bin', 'role': 'artifact', 'size': 4, 'data': 'text'})
    assert save(p).status_code == 200
    aid = capture()
    manifest = request('GET', PATH+'/archives/'+aid).json()['manifest']
    summaries = {f['id']: f for f in manifest['files']}
    assert summaries['file-a']['original_bytes']['sha256'] == sha(b'first')
    assert summaries['__proto__']['original_bytes']['sha256'] == sha(b'second')
    assert 'original_bytes' not in summaries['legacy']
    p['original_files'].reverse()
    assert save(p).status_code == 200
    comparison = request('GET', PATH+'/archives/'+aid+'/comparison').json()
    assert not comparison['snapshot_identical'] and not comparison['review_content_changed']
    assert not comparison['files_changed']
    assert all(not item.get('original_bytes_changed',False) for item in comparison['file_changes'])


def test_new_original_summary_hash_basis_is_explicit():
    p = sample(b'old')
    extension = p.pop('original_files')
    assert save(p).status_code == 200
    aid = capture()
    legacy = request('GET', PATH+'/archives/'+aid+'/comparison').json()
    assert legacy['hash_basis'] == 'Stored UTF-8 text and canonical JSON; not original upload bytes'
    assert 'original_bytes_changed' not in legacy['file_changes'][0]
    p['original_files'] = extension  # explicit submission, never reconstructed from old text
    assert save(p).status_code == 200
    r = request('GET', PATH+'/archives/'+aid+'/comparison').json()
    assert 'original_bytes' in r['hash_basis'] and 'not original upload bytes' not in r['hash_basis']
    assert r['file_changes'][0]['original_bytes_changed'] is True
    assert r['file_changes'][0]['status'] == 'changed'
    assert r['review_content_changed']
