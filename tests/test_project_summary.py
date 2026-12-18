"""GS13-A: saved metadata only, using disposable opaque text records."""
import base64
import hashlib
import sqlite3

import pytest

from test_projects import HEAD, ID, URL, req, save, workspace

OTHER = '70cb75f3-cb16-4f21-b9db-40867d1bbb92'
FLAGS = ('execution_verified', 'association_verified', 'scientifically_validated')
RAW = b'\xef\xbb\xbfGeneric note\xff\r\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def summary(owner=ID):
    return req('GET', f'{URL}/{owner}/summary')


def sample(owner=ID, name='Generic project'):
    return {'id': owner, 'name': name, 'notes': 'private note not exported',
            'files': [{'id': 'a', 'name': 'original.txt', 'role': 'artifact',
                       'size': len(RAW), 'data': RAW.decode('utf-8-sig', errors='replace')},
                      {'id': 'b', 'name': 'legacy.txt', 'role': 'artifact',
                       'size': 99, 'data': 'stored text'}],
            'original_files': [{'file_id': 'a', 'encoding': 'base64',
                                'data_base64': base64.b64encode(RAW).decode(), 'sha256': sha(RAW)}]}


def store(owner=ID, name='Generic project'):
    r = req('PUT', f'{URL}/{owner}', json=sample(owner, name), headers=HEAD)
    assert r.status_code == 200, r.text
    return r.json()


def imported(owner=ID, raw=b'opaque notes', name='manual.bin'):
    r = req('POST', f'{URL}/{owner}/imported-records', headers=HEAD,
            json={'name': name, 'sha256': sha(raw), 'data_base64': base64.b64encode(raw).decode()})
    assert r.status_code == 201, r.text
    return r.json()


def test_summary_matches_storage_and_is_download(workspace):
    receipt = store()
    row = imported()
    db = workspace/'projects.sqlite3'
    before = db.read_bytes()
    saved = req('GET', f'{URL}/{ID}').json()
    r = summary()
    assert r.status_code == 200, r.text
    assert r.headers['content-type'].startswith('application/json')
    assert r.headers['content-disposition'] == f'attachment; filename="project-summary-{ID}.json"'
    assert r.headers['cache-control'] == 'no-store'
    assert r.headers['x-content-type-options'] == 'nosniff'
    report = r.json()
    assert report['schema_version'] == 1
    assert report['project'] == {k: saved[k] for k in ('id', 'name', 'updated', 'mode', 'demo')}
    assert report['snapshot_sha256'] == receipt['sha256']
    assert report['integrity'] == 'stored_checksums_matched'
    assert all(report[k] is False for k in FLAGS)
    a, b = report['files']
    assert a == {'id': 'a', 'name': 'original.txt', 'role': 'artifact', 'recorded_size': len(RAW),
                 'stored_utf8_bytes': len(saved['files'][0]['data'].encode()),
                 'stored_text_sha256': sha(saved['files'][0]['data'].encode()),
                 'original_bytes': {'size': len(RAW), 'sha256': sha(RAW)}}
    assert b == {'id': 'b', 'name': 'legacy.txt', 'role': 'artifact', 'recorded_size': 99,
                 'stored_utf8_bytes': len(b'stored text'), 'stored_text_sha256': sha(b'stored text')}
    assert report['imported_records'] == [row]
    assert 'private note not exported' not in r.text and 'data_base64' not in r.text
    assert 'stored text"' not in r.text
    assert db.read_bytes() == before
    assert summary().content == r.content


def test_project_isolation():
    store(); store(OTHER, 'Other project')
    a = imported(); b = imported(OTHER, b'other opaque', 'other.bin')
    one, two = summary().json(), summary(OTHER).json()
    assert one['imported_records'] == [a] and two['imported_records'] == [b]
    assert one['project']['id'] == ID and two['project']['id'] == OTHER
    assert b['record_id'] not in str(one) and a['record_id'] not in str(two)


def test_empty_imports_no_table_created(workspace):
    store()
    db = workspace/'projects.sqlite3'
    before = db.read_bytes()
    r = summary()
    assert r.status_code == 200 and r.json()['imported_records'] == []
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT name FROM sqlite_master WHERE name='imported_records'").fetchone() is None
    assert db.read_bytes() == before


def test_invalid_and_missing_owner():
    assert summary('not-a-uuid').status_code == 422
    assert summary().status_code == 404


@pytest.mark.parametrize('table,column,value', [('projects', 'payload', '{}'),
                                                ('imported_records', 'content', b'damaged'),
                                                ('imported_records', 'name', 'altered.bin')])
def test_corrupt_records_fail_closed(workspace, table, column, value):
    store(); imported()
    db = workspace/'projects.sqlite3'
    with sqlite3.connect(db) as con:
        con.execute(f'UPDATE {table} SET {column}=?', (value,))
    before = db.read_bytes()
    r = summary()
    assert r.status_code == 409 and 'content-disposition' not in r.headers
    assert db.read_bytes() == before


def test_corruption_in_other_project_does_not_block_summary(workspace):
    store(); store(OTHER); a = imported(); b = imported(OTHER)
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute('UPDATE imported_records SET content=? WHERE id=?', (b'bad', b['record_id']))
    assert summary().json()['imported_records'] == [a]
    assert summary(OTHER).status_code == 409


def test_storage_unavailable_sanitized(workspace, monkeypatch):
    bad = workspace/'private-location'
    bad.write_text('not a directory')
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(bad))
    r = summary()
    assert r.status_code == 503
    assert r.json() == {'detail': 'Project summary storage unavailable'}
    assert str(bad) not in r.text and bad.read_text() == 'not a directory'


def test_linked_database_rejected(workspace, monkeypatch):
    inside = workspace/'inside'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(inside))
    store()
    db = inside/'projects.sqlite3'
    external = workspace/'external.sqlite3'
    db.rename(external)
    before = external.read_bytes()
    db.symlink_to(external)
    assert summary().status_code == 503
    assert external.read_bytes() == before


def test_summary_size_limit(monkeypatch):
    store()
    monkeypatch.setattr('backend.api.project_summary.MAX_SUMMARY_BYTES', 10, raising=False)
    assert summary().status_code == 413
