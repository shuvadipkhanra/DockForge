"""Server-side project-reference checks on inert review records only."""
import copy
import hashlib
import json
import sqlite3

import pytest

from test_projects import HEAD, ID, URL, req, sample, save, workspace
from test_archives import OTHER

MISSING = 'ca05ff17-b189-46c0-8c16-1890ba357170'
FLAGS = ('execution_verified', 'association_verified', 'scientifically_validated')


def database_bytes(workspace):
    return (workspace / 'projects.sqlite3').read_bytes()


def put(owner, payload):
    return req('PUT', f'{URL}/{owner}', json=payload, headers=HEAD)


def seed():
    assert save().status_code == 200
    assert put(OTHER, {'id': OTHER, 'name': 'Other inert project'}).status_code == 200


def with_reference(owner=ID, kind='files', **metadata):
    payload = sample()
    if kind == 'files':
        payload['files'][0].update({'project_id': owner, **metadata})
    else:
        payload['rows'] = [{'note': 'inert row', 'project_id': owner, **metadata}]
    return payload


@pytest.mark.parametrize('kind', ['files', 'rows'])
def test_matching_reference_is_recorded_not_verified(workspace, kind):
    seed()
    payload = with_reference(kind=kind, **dict.fromkeys(FLAGS, False))
    other_before = req('GET', f'{URL}/{OTHER}').json()
    assert save(payload).status_code == 200
    restored = req('GET', f'{URL}/{ID}').json()
    assert restored[kind] == payload[kind]
    assert req('GET', f'{URL}/{OTHER}').json() == other_before
    report = req('GET', f'{URL}/{ID}/summary').json()
    assert all(report[flag] is False for flag in FLAGS)


@pytest.mark.parametrize('kind', ['files', 'rows'])
@pytest.mark.parametrize('reference', [OTHER, MISSING, 'not-a-uuid', None, 17, ID.upper()])
def test_invalid_reference_preserves_both_projects(workspace, kind, reference):
    seed()
    before = database_bytes(workspace)
    response = save(with_reference(reference, kind))
    assert response.status_code == 422, response.text
    assert 'project' in response.json()['detail'].lower()
    assert database_bytes(workspace) == before


@pytest.mark.parametrize('kind', ['files', 'rows'])
def test_reference_to_not_yet_saved_project_rejected(workspace, kind):
    seed()
    before = database_bytes(workspace)
    payload = with_reference(MISSING, kind)
    payload['id'] = MISSING
    response = put(MISSING, payload)
    assert response.status_code == 404, response.text
    assert 'saved project' in response.json()['detail'].lower()
    assert database_bytes(workspace) == before
    assert req('GET', f'{URL}/{MISSING}').status_code == 404


@pytest.mark.parametrize('flag', FLAGS)
def test_record_cannot_claim_verification(workspace, flag):
    seed()
    before = database_bytes(workspace)
    response = save(with_reference(**{flag: True}))
    assert response.status_code == 422, response.text
    assert 'verification' in response.json()['detail'].lower()
    assert database_bytes(workspace) == before


@pytest.mark.parametrize('kind', ['files', 'rows'])
def test_unverified_preview_cannot_be_saved(workspace, kind):
    seed()
    before = database_bytes(workspace)
    response = save(with_reference(kind=kind, source='decoded_output_preview'))
    assert response.status_code == 409, response.text
    assert 'unverified' in response.json()['detail'].lower()
    assert database_bytes(workspace) == before


def replace_stored_payload(workspace, edit):
    """Construct a legacy or corrupt inert record without using the new write path."""
    with sqlite3.connect(workspace / 'projects.sqlite3') as con:
        raw = con.execute('SELECT payload FROM projects WHERE id=?', (ID,)).fetchone()[0]
        payload = json.loads(raw)
        edit(payload)
        raw = json.dumps(payload, ensure_ascii=True, separators=(',', ':'))
        con.execute('UPDATE projects SET payload=?,digest=? WHERE id=?',
                    (raw, hashlib.sha256(raw.encode()).hexdigest(), ID))
    return payload


def test_legacy_preview_retained_but_not_relabelled_or_copied(workspace):
    seed()
    legacy = replace_stored_payload(workspace, lambda p: p['files'][0].update(source='decoded_output_preview'))
    assert req('GET', f'{URL}/{ID}').json() == legacy
    assert save({**legacy, 'notes': 'Unrelated edit'}).status_code == 200
    before = database_bytes(workspace)
    changed = copy.deepcopy(legacy)
    changed['files'][0].pop('source')
    assert save(changed).status_code == 409
    copy_to_other = {'id': OTHER, 'name': 'Other inert project', 'files': legacy['files']}
    assert put(OTHER, copy_to_other).status_code == 409
    assert database_bytes(workspace) == before


def test_legacy_preview_cannot_gain_unverified_original_bytes(workspace):
    import base64
    seed()
    legacy = replace_stored_payload(workspace, lambda p: p['files'][0].update(source='decoded_output_preview'))
    raw = legacy['files'][0]['data'].encode()
    before = database_bytes(workspace)
    legacy['original_files'] = [{'file_id': 'a', 'encoding': 'base64',
                                  'data_base64': base64.b64encode(raw).decode(),
                                  'sha256': hashlib.sha256(raw).hexdigest()}]
    assert save(legacy).status_code == 409
    assert database_bytes(workspace) == before


@pytest.mark.parametrize('kind', ['files', 'rows'])
def test_corrupt_stored_project_reference_is_not_served(workspace, kind):
    seed()
    def edit(payload):
        if kind == 'files':
            payload['files'][0]['project_id'] = OTHER
        else:
            payload['rows'] = [{'project_id': OTHER, 'note': 'inert'}]
    replace_stored_payload(workspace, edit)
    before = database_bytes(workspace)
    for endpoint in ('', '/summary', '/archive-preview'):
        response = req('GET', f'{URL}/{ID}{endpoint}')
        assert response.status_code == 409, response.text
        assert 'project' in response.json()['detail'].lower()
    assert save().status_code == 409
    assert database_bytes(workspace) == before
    assert req('GET', f'{URL}/{OTHER}').status_code == 200


def test_archive_and_manual_record_reads_remain_project_scoped(workspace):
    from test_imported_records import payload as manual_payload
    seed()
    assert save(with_reference()).status_code == 200
    archive = req('POST', f'{URL}/{ID}/archives', json={
        'expected_sha256': req('GET', f'{URL}/{ID}/archive-preview').json()['snapshot_sha256']}, headers=HEAD)
    assert archive.status_code == 201
    archive_id = archive.json()['archive_id']
    imported = req('POST', f'{URL}/{ID}/imported-records', json=manual_payload(b'inert note'), headers=HEAD)
    assert imported.status_code == 201
    record_id = imported.json()['record_id']
    before = database_bytes(workspace)
    assert req('GET', f'{URL}/{ID}/archives/{archive_id}').status_code == 200
    assert req('GET', f'{URL}/{ID}/imported-records/{record_id}').status_code == 200
    for endpoint in (f'/archives/{archive_id}', f'/archives/{archive_id}/comparison',
                     f'/imported-records/{record_id}', f'/imported-records/{record_id}/content'):
        assert req('GET', f'{URL}/{OTHER}{endpoint}').status_code == 404
    assert req('GET', f'{URL}/{OTHER}/archives').json() == []
    assert req('GET', f'{URL}/{OTHER}/imported-records').json() == []
    assert database_bytes(workspace) == before


def test_legacy_unmarked_manual_records_remain_valid(workspace):
    p = sample()
    p['files'][0]['custom'] = {'note': 'opaque metadata'}
    p['rows'] = [{'record_id': 'local arbitrary column', 'note': 'inert text'}]
    assert save(p).status_code == 200
    assert req('GET', f'{URL}/{ID}').json()['files'] == p['files']
    assert req('GET', f'{URL}/{ID}').json()['rows'] == p['rows']


def test_unverified_flag_without_project_label_rejected(workspace):
    seed()
    p = sample()
    p['rows'] = [{'note': 'inert text', 'association_verified': True}]
    before = database_bytes(workspace)
    assert save(p).status_code == 422
    assert database_bytes(workspace) == before
