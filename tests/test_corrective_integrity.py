"""GS07B2-AUDIT-01 regressions using only disposable synthetic records."""
import asyncio
import hashlib
import json
import sqlite3
from pathlib import Path

import httpx
import pytest

from backend.main import app
from test_projects import ID, URL, HEAD, req, sample, save, workspace
from test_archives import create, OTHER
from test_review_integrity import setup_archive, compare

BASE = URL + '/' + ID


def snapshot(workspace):
    with sqlite3.connect(workspace / 'projects.sqlite3') as con:
        return (con.execute('SELECT * FROM projects ORDER BY id').fetchall(),
                con.execute('SELECT * FROM review_archives ORDER BY id').fetchall())


def corrupt(workspace, kind, *, archive=False):
    """Rewrite only a disposable fixture, retaining a matching digest."""
    table = 'review_archives' if archive else 'projects'
    with sqlite3.connect(workspace / 'projects.sqlite3') as con:
        payload = con.execute(f'SELECT payload FROM {table}').fetchone()[0]
        data = json.loads(payload)
        if kind == 'invalid-json':
            payload = '{'
        else:
            if kind == 'missing':
                del data['files']
            elif kind == 'missing-default':
                del data['notes']
            elif kind == 'wrong-type':
                data['demo'] = 'false'
            elif kind == 'identity':
                data['id'] = OTHER
            elif kind == 'bad-file':
                data['files'][0]['size'] = True
            elif kind == 'nonfinite':
                data['rows'] = [{'value': float('nan')}]
            elif kind == 'duplicate-key':
                payload = payload[:-1] + ',"id":' + json.dumps(ID) + '}'
            elif kind == 'invalid-text':
                data['files'][0]['data'] = '\ud800'
            if kind != 'duplicate-key':
                payload = json.dumps(data)
        sha = hashlib.sha256(payload.encode()).hexdigest()
        con.execute(f'UPDATE {table} SET payload=?,digest=?', (payload, sha))
        if archive:
            aid, owner, created = con.execute('SELECT id,project_id,created FROM review_archives').fetchone()
            record = json.dumps([aid,owner,created,sha], ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()
            con.execute('UPDATE review_archives SET record_digest=?', (hashlib.sha256(record).hexdigest(),))
    return sha


def safe_req(method, path, **kw):
    async def call():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                     base_url='http://127.0.0.1:8505') as c:
            return await c.request(method, path, **kw)
    return asyncio.run(call())


@pytest.mark.parametrize('metadata', [{'size': 8}, {'custom': {'a': [1, True]}}, {'role': 'custom'}, {'name': 'new.txt'}])
def test_aud01_metadata_changes(metadata):
    aid = setup_archive()
    p = sample(); p['files'][0].update(metadata)
    assert save(p).status_code == 200
    report = compare(aid).json()
    assert not report['snapshot_identical']
    assert report['review_content_changed'] and report['files_changed']
    assert report['file_changes'][0]['status'] == 'changed'
    assert set(metadata) <= set(report['file_changes'][0]['changed_metadata_fields'])


def test_aud01_timestamp_and_order(monkeypatch):
    p = sample(); p['files'].append({**p['files'][0], 'id':'b'})
    monkeypatch.setattr('backend.api.projects.time.time', lambda: 1000)
    aid = setup_archive(p)
    monkeypatch.setattr('backend.api.projects.time.time', lambda: 1001)
    assert save(p).status_code == 200
    x = compare(aid).json()
    assert not x['snapshot_identical'] and not x['review_content_changed']
    p['files'].reverse(); assert save(p).status_code == 200
    x = compare(aid).json()
    assert x['file_order_changed'] and x['files_changed'] and x['review_content_changed']
    assert all(f['status']=='unchanged' for f in x['file_changes'])


def test_aud01_canonical_metadata_types():
    p = sample(); p['files'][0]['custom'] = {'b': 1, 'a': True}
    aid = setup_archive(p)
    p['files'][0]['custom'] = {'a': True, 'b': 1}
    assert save(p).status_code == 200
    assert not compare(aid).json()['review_content_changed']
    p['files'][0]['custom']['a'] = 1
    assert save(p).status_code == 200
    assert compare(aid).json()['review_content_changed']


@pytest.mark.parametrize('kind', ['identity','invalid-json','missing','missing-default','wrong-type','bad-file','nonfinite','duplicate-key','invalid-text'])
def test_aud02_aud03_current_corruption(workspace, kind):
    aid = setup_archive()
    original = req("GET", BASE+"/archives/"+aid).json()
    sha = corrupt(workspace, kind)
    before = snapshot(workspace)
    calls = [('GET', BASE, {}), ('GET', BASE+'/archive-preview', {}),
             ('POST', BASE+'/archives', {'json':{'expected_sha256':sha}, 'headers':HEAD}),
             ('GET', BASE+'/archives', {}), ('GET', BASE+'/archives/'+aid, {}),
             ('GET', BASE+'/archives/'+aid+'/comparison', {}),
             ('PUT', BASE, {'json':sample(), 'headers':HEAD})]
    statuses = [safe_req(method, path, **kw).status_code for method,path,kw in calls]
    assert statuses == [409,409,409,200,200,409,409]
    assert req("GET", BASE+"/archives").json() == [original["manifest"]]
    assert req("GET", BASE+"/archives/"+aid).json() == original
    assert snapshot(workspace) == before


@pytest.mark.parametrize('kind', ['identity','invalid-json','missing','wrong-type','bad-file','nonfinite','duplicate-key','invalid-text'])
def test_aud03_archive_corruption(workspace, kind):
    aid = setup_archive(); corrupt(workspace, kind, archive=True)
    before = snapshot(workspace)
    paths = [BASE+'/archives', BASE+'/archives/'+aid, BASE+'/archives/'+aid+'/comparison']
    assert [safe_req('GET', p).status_code for p in paths] == [409]*3
    assert snapshot(workspace) == before


@pytest.mark.parametrize('update', [{'size':-1},{'size':True},{'id':''},{'id':'  '},{'name':''},{'role':' '},{'size':15*1024*1024+1},{'data':'\ud800'}])
def test_aud04_bad_file(workspace, update):
    assert save().status_code == 200
    before = snapshot(workspace)
    p = sample(); p['files'][0].update(update)
    assert safe_req('PUT', BASE, headers={**HEAD, 'Content-Type':'application/json'},
                    content=json.dumps(p).encode()).status_code == 422
    assert snapshot(workspace) == before


def test_aud04_text_limit(monkeypatch):
    # Reduced limit exercises the same independent stored-text bound.
    monkeypatch.setattr('backend.api.projects.MAX_FILE_TEXT_BYTES', 9, raising=False)
    p = sample(); p['files'][0]['data'] = 'é'*5
    assert save(p).status_code == 422


def test_aud04_legacy_valid_metadata():
    p = sample(); p['files'][0].update(size=1,data='é',role='legacy-role',custom={'a':[False, 4]})
    aid = setup_archive(p)
    assert req('GET', BASE).json()['files'] == p['files']
    assert not compare(aid).json()['review_content_changed']


def test_aud05_archive_limit(workspace):
    sha = save().json()['sha256']; before = snapshot(workspace)
    raw = json.dumps({'expected_sha256':sha}).encode()
    headers = {**HEAD,'Content-Type':'application/json'}
    # Chunked input, no reliance on Content-Length.
    async def chunks():
        yield raw
        yield b' ' * 4096
    assert safe_req('POST', BASE+'/archives', headers=headers,content=chunks()).status_code == 413
    assert snapshot(workspace) == before
    assert safe_req('POST', BASE+'/archives', headers=headers,content=raw).status_code == 201


def test_aud05_delete_body(workspace):
    assert save().status_code == 200; before = snapshot(workspace)
    assert safe_req('DELETE', BASE, headers=HEAD,content=b'not empty').status_code == 413
    assert snapshot(workspace) == before


def test_aud06_release_identity():
    from backend.config import APP_VERSION
    import tomllib
    root = Path(__file__).resolve().parents[1]
    page = req('GET','/').text
    assert APP_VERSION == '1.2.1.dev0'
    assert tomllib.loads((root/'pyproject.toml').read_text())['project']['version'] == APP_VERSION
    assert req('GET','/openapi.json').json()['info']['version'] == APP_VERSION
    assert '<title>GNINA Studio · GS25A-07 · 1.2.1.dev0' in page
    assert 'GS25A-07 · 1.2.1.dev0 · Visualization workspace' in page


def test_aud07_document_versions():
    root = Path(__file__).resolve().parents[1]
    for name in ('README.md','PROJECT-GOALS.md','docs/API.md','docs/ARCHITECTURE.md','docs/TESTING.md','docs/DEVELOPMENT-STATUS.md','docs/AMBERFLOW-INTEGRATION.md'):
        assert '**Current build: GS25A-07 / v1.2.1.dev0' in (root/name).read_text(), name


def test_aud09_status_reconciliation():
    root = Path(__file__).resolve().parents[1]
    status = (root/'docs/DEVELOPMENT-STATUS.md').read_text()
    assert 'GS07B2-AUDIT-01' in status and 'not verified' in status.lower()


def test_aud2_03_checksum_recovery_and_isolation(workspace):
    aid = setup_archive()
    original = req('GET', BASE+'/archives/'+aid).json()
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute("UPDATE projects SET digest='bad' WHERE id=?", (ID,))
    assert req('PUT', URL+'/'+OTHER, json={**sample(), 'id':OTHER}, headers=HEAD).status_code == 200
    before = snapshot(workspace)
    assert req('GET', BASE+'/archives').json() == [original['manifest']]
    assert req('GET', BASE+'/archives/'+aid).json() == original
    assert req('GET', URL+'/'+OTHER+'/archives/'+aid).status_code == 404
    assert req('GET', URL+'/'+OTHER+'/archives').json() == []
    assert req('GET', BASE+'/archives/'+aid+'/comparison').status_code == 409
    assert snapshot(workspace) == before


@pytest.mark.parametrize('kind', ['identity','invalid-json','wrong-type','envelope','checksum'])
def test_aud2_03_invalid_archive_never_recovered(workspace, kind):
    aid = setup_archive()
    corrupt(workspace, 'identity')
    if kind in ('envelope','checksum'):
        column = 'record_digest' if kind == 'envelope' else 'digest'
        with sqlite3.connect(workspace/'projects.sqlite3') as con:
            con.execute(f'UPDATE review_archives SET {column}=?', ('bad',))
    else:
        corrupt(workspace, kind, archive=True)
    before = snapshot(workspace)
    assert req('GET', BASE+'/archives').status_code == 409
    assert req('GET', BASE+'/archives/'+aid).status_code == 409
    assert snapshot(workspace) == before


def test_aud2_03_missing_and_invalid_ids():
    aid = setup_archive()
    assert req('GET', URL+'/'+OTHER+'/archives').status_code == 404
    assert req('GET', URL+'/'+OTHER+'/archives/'+aid).status_code == 404
    assert req('GET', URL+'/invalid/archives').status_code == 422
    assert req('GET', BASE+'/archives/invalid').status_code == 422


def test_aud2_04_versioned_comparison_and_unchanged_archive():
    aid = setup_archive()
    original = req('GET', BASE+'/archives/'+aid).json()
    p = sample(); p['files'][0]['size'] += 1
    assert save(p).status_code == 200
    report = compare(aid).json()
    assert report['schema_version'] == 2
    assert report['file_changes'][0]['changed_metadata_fields'] == ['size']
    assert report['review_content_changed'] is True
    assert report['file_order_changed'] is False
    assert all(report[k] is False for k in ('execution_verified','association_verified','scientifically_validated'))
    assert original['manifest']['schema_version'] == 1
    assert req('GET', BASE+'/archives/'+aid).json() == original
