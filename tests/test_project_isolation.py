"""Synthetic project-scoped ownership and storage regressions."""
import base64
import hashlib
import sqlite3
from test_projects import req, ID, URL, HEAD, workspace
from test_archives import OTHER


def payload(owner, data, file_id='shared-file'):
    raw = data.encode()
    return {'id': owner, 'name': 'Synthetic ' + owner, 'files': [
        {'id': file_id, 'name': 'same.txt', 'role': 'artifact', 'size': len(raw), 'data': data}],
        'original_files': [{'file_id': file_id, 'encoding': 'base64',
                            'data_base64': base64.b64encode(raw).decode(),
                            'sha256': hashlib.sha256(raw).hexdigest()}],
        'rows': [{'record': data}]}


def store(owner, value):
    return req('PUT', URL+'/'+owner, json=value, headers=HEAD)


def capture(owner, sha):
    r = req('POST', URL+'/'+owner+'/archives', json={'expected_sha256': sha}, headers=HEAD)
    assert r.status_code == 201, r.text
    return r.json()['archive_id']


def records(workspace):
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        return (con.execute('SELECT * FROM projects ORDER BY id').fetchall(),
                con.execute('SELECT * FROM review_archives ORDER BY id').fetchall())


def test_same_file_id_is_project_local(workspace):
    a, b = payload(ID, 'alpha'), payload(OTHER, 'bravo')
    aid = capture(ID, store(ID, a).json()['sha256'])
    bid = capture(OTHER, store(OTHER, b).json()['sha256'])
    before = records(workspace)
    for owner, expected, own, foreign in [(ID, a, aid, bid), (OTHER, b, bid, aid)]:
        path = URL+'/'+owner
        saved = req('GET', path).json()
        assert saved['files'] == expected['files'] and saved['original_files'] == expected['original_files']
        assert [x['archive_id'] for x in req('GET', path+'/archives').json()] == [own]
        for suffix in ('', '/comparison'):
            assert req('GET', path+'/archives/'+foreign+suffix).status_code == 404
        assert req('GET', path+'/archives/'+own+'/comparison').json()['review_content_changed'] is False
    assert records(workspace) == before
    assert store(OTHER, payload(OTHER, 'updated')).status_code == 200
    assert req('GET', URL+'/'+ID).json()['files'] == a['files']
    assert req('DELETE', URL+'/'+OTHER, headers=HEAD).status_code == 200
    assert req('GET', URL+'/'+ID+'/archives/'+aid).status_code == 200
    assert req('GET', URL+'/'+OTHER+'/archives/'+bid).status_code == 404


def test_wrong_owner_and_orphan_rejected_without_writes(workspace):
    a, b = payload(ID, 'alpha'), payload(OTHER, 'bravo', 'other-file')
    sha = store(ID, a).json()['sha256']; store(OTHER, b)
    before = records(workspace)
    assert store(OTHER, a).status_code == 422
    assert store(OTHER, {**b, 'original_files': a['original_files']}).status_code == 422
    assert req('POST', URL+'/'+OTHER+'/archives', json={'expected_sha256':sha}, headers=HEAD).status_code == 409
    assert records(workspace) == before


def test_invalid_index_identifier_cannot_be_used_to_access_record(workspace):
    store(ID, payload(ID, 'alpha'))
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute('UPDATE projects SET id=? WHERE id=?', ('invalid-project-id', ID))
    before = records(workspace)
    # The existing index is metadata-only; invalid IDs must not grant access.
    assert req('GET', URL).status_code == 200
    assert req('GET', URL+'/invalid-project-id').status_code == 422
    assert req('GET', URL+'/invalid-project-id/archives').status_code == 422
    assert records(workspace) == before


def test_workspace_override_separates_same_owner_id(workspace, monkeypatch, tmp_path):
    a = payload(ID, 'alpha')
    b = payload(ID, 'bravo')
    aid = capture(ID, store(ID, a).json()['sha256'])
    original = records(workspace)
    other_workspace = tmp_path/'other-workspace'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(other_workspace))
    assert req('GET', URL+'/'+ID).status_code == 404
    bid = capture(ID, store(ID, b).json()['sha256'])
    assert req('GET', URL+'/'+ID+'/archives/'+aid).status_code == 404
    assert req('GET', URL+'/'+ID).json()['files'] == b['files']
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(workspace))
    assert req('GET', URL+'/'+ID+'/archives/'+bid).status_code == 404
    assert req('GET', URL+'/'+ID).json()['files'] == a['files']
    assert records(workspace) == original
