"""Storage-only regression cases using disposable synthetic records."""
import asyncio
import hashlib
import os
import sqlite3

import httpx
import pytest

from backend.main import app
from test_projects import HEAD, ID, URL, sample
from test_imported_records import payload

BASE = f'{URL}/{ID}'
ARCHIVE = f'{BASE}/archives/{ID}'
MANUAL = f'{BASE}/imported-records'
DB = 'projects.sqlite3'


def request(method, path, **kwargs):
    async def call():
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1:8505') as client:
            return await client.request(method, path, **kwargs)
    return asyncio.run(call())


def save(**changes):
    return request('PUT', BASE, json={**sample(), **changes}, headers=HEAD)


def seed():
    assert save().status_code == 200
    digest = request('GET', BASE + '/archive-preview').json()['snapshot_sha256']
    archive = request('POST', BASE + '/archives', json={'expected_sha256': digest}, headers=HEAD)
    assert archive.status_code == 201
    record = request('POST', MANUAL, json=payload(), headers=HEAD)
    assert record.status_code == 201
    return archive.json()['archive_id'], record.json()['record_id']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unavailable(response, *, manual=False):
    detail = 'Manual archive storage unavailable' if manual else 'Project storage unavailable'
    assert response.status_code == 503, (response.status_code, response.text[:200])
    assert response.json() == {'detail': detail}


@pytest.mark.parametrize('alias', ['symlink', 'hardlink', 'workspace-link', 'ancestor-link'])
def test_external_database_alias_rejected(tmp_path, monkeypatch, alias):
    external = tmp_path / 'outside'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(external))
    seed()
    target = external / DB
    before = sha(target)
    if alias == 'ancestor-link':
        parent = tmp_path / 'parent'
        parent.mkdir()
        moved = parent / 'actual'
        external.rename(moved)
        target = moved / DB
        link = tmp_path / 'linked-parent'
        link.symlink_to(parent, target_is_directory=True)
        workspace = link / 'actual'
    else:
        workspace = tmp_path / 'workspace'
        if alias == 'workspace-link':
            workspace.symlink_to(external, target_is_directory=True)
        else:
            workspace.mkdir()
            if alias == 'symlink':
                (workspace / DB).symlink_to(target)
            else:
                os.link(target, workspace / DB)
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(workspace))
    read = request('GET', URL)
    write = save(name='Must not modify external record')
    assert (read.status_code, write.status_code, sha(target) == before) == (503, 503, True)
    unavailable(read)
    unavailable(write)
    with sqlite3.connect(target) as con:
        assert con.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert con.execute('SELECT name FROM projects').fetchone() == ('Review test',)
        assert con.execute('SELECT count(*) FROM review_archives').fetchone() == (1,)
        assert con.execute('SELECT count(*) FROM imported_records').fetchone() == (1,)


def test_dangling_database_link_never_creates_external_file(tmp_path, monkeypatch):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    target = tmp_path / 'not-created.sqlite3'
    (workspace / DB).symlink_to(target)
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(workspace))
    response = save()
    assert (response.status_code, target.exists()) == (503, False)
    unavailable(response)
    assert (workspace / DB).is_symlink()


@pytest.mark.parametrize('suffix', ['-journal', '-wal', '-shm'])
@pytest.mark.parametrize('kind', ['symlink', 'hardlink', 'directory'])
def test_unsafe_sidecar_rejected(tmp_path, monkeypatch, suffix, kind):
    workspace = tmp_path / 'workspace'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(workspace))
    seed()
    db = workspace / DB
    original = sha(db)
    target = tmp_path / 'external-sentinel'
    target.write_bytes(b'opaque sentinel bytes')
    sidecar = workspace / (DB + suffix)
    if kind == 'symlink':
        sidecar.symlink_to(target)
    elif kind == 'hardlink':
        os.link(target, sidecar)
    else:
        sidecar.mkdir()
    response = save(name='Rejected write')
    assert (response.status_code, sha(db) == original,
            target.read_bytes() == b'opaque sentinel bytes', sidecar.exists()) == (503, True, True, True)
    unavailable(response)


@pytest.mark.parametrize('method,path,kwargs', [
    ('GET', URL, {}), ('GET', BASE, {}),
    ('PUT', BASE, {'json': sample(), 'headers': HEAD}),
    ('DELETE', BASE, {'headers': HEAD}),
    ('GET', BASE + '/archive-preview', {}),
    ('GET', BASE + '/archives', {}),
    ('POST', BASE + '/archives', {'json': {'expected_sha256': '0'*64}, 'headers': HEAD}),
    ('GET', ARCHIVE, {}), ('GET', ARCHIVE + '/comparison', {}),
    ('GET', MANUAL, {}), ('POST', MANUAL, {'json': payload(), 'headers': HEAD}),
    ('GET', MANUAL + '/' + ID, {}), ('GET', MANUAL + '/' + ID + '/content', {}),
])
def test_invalid_workspace_returns_sanitized_503(tmp_path, monkeypatch, method, path, kwargs):
    workspace = tmp_path / 'private-workspace-name'
    workspace.write_bytes(b'not a directory')
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(workspace))
    unavailable(request(method, path, **kwargs), manual=path.startswith(MANUAL))
    assert workspace.read_bytes() == b'not a directory'


@pytest.mark.parametrize('kind', ['invalid-sqlite', 'directory'])
def test_invalid_database_not_repaired(tmp_path, monkeypatch, kind):
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(tmp_path))
    db = tmp_path / DB
    if kind == 'directory':
        db.mkdir()
    else:
        db.write_bytes(b'invalid opaque database')
    unavailable(request('GET', URL))
    if kind == 'directory':
        assert db.is_dir() and not list(db.iterdir())
    else:
        assert db.read_bytes() == b'invalid opaque database'


def test_legitimate_records_survive_rejected_alias(tmp_path, monkeypatch):
    workspace = tmp_path / 'nested' / 'workspace ? #'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(workspace))
    archive_id, record_id = seed()
    db = workspace / DB
    before = sha(db)
    link = tmp_path / 'alias.sqlite3'
    os.link(db, link)
    unavailable(request('GET', BASE))
    assert sha(db) == before
    link.unlink()
    assert request('GET', BASE).json()['name'] == 'Review test'
    assert request('GET', BASE + '/archives/' + archive_id).status_code == 200
    assert request('GET', MANUAL + '/' + record_id).status_code == 200
    assert sha(db) == before
