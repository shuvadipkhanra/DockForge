"""GS14A: inert project backup, conflict protection and workspace diagnostics."""
import base64
import hashlib
import json
import sqlite3
from uuid import uuid4

import pytest
from test_projects import req, HEAD, URL, ID, sample

@pytest.fixture(autouse=True)
def workspace(monkeypatch, tmp_path):
    path = tmp_path / 'workspace'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(path))
    return path

PATH = URL + '/' + ID

def put(value=None, headers=None):
    return req('PUT', PATH, json=value or sample(), headers={**HEAD, **(headers or {})})

def capture():
    response = put()
    assert response.status_code == 200
    sha = response.json()['sha256']
    archive = req('POST', PATH+'/archives', json={'expected_sha256':sha}, headers=HEAD)
    assert archive.status_code == 201
    raw = b'\x00\xff inert archive'
    imported = req('POST', PATH+'/imported-records', json={'name':'opaque.bin','data_base64':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()}, headers=HEAD)
    assert imported.status_code == 201
    return archive.json()['archive_id'], imported.json()['record_id'], raw

def backup():
    response = req('GET', PATH+'/backup')
    assert response.status_code == 200
    assert 'attachment' in response.headers['content-disposition']
    return response.json()

def restore(value, headers=HEAD):
    return req('POST', URL+'/restore', json=value, headers=headers)

def rehash(value):
    value['sha256'] = hashlib.sha256(json.dumps(value['backup'], sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode()).hexdigest()
    return value

def test_workspace_status_missing_path_without_creation(workspace):
    r = req('GET','/api/v1/workspace')
    assert r.status_code == 200
    assert r.json() == {'location':str(workspace),'storage_class':'temporary-location','state':'creatable'}
    assert not workspace.exists()

def test_workspace_status_existing(workspace):
    assert put().status_code == 200
    r = req('GET','/api/v1/workspace')
    assert r.status_code == 200 and r.json()['state']=='accessible'

def test_workspace_link_is_rejected(workspace, tmp_path):
    external = tmp_path/'external'; external.mkdir()
    workspace.symlink_to(external, target_is_directory=True)
    r = req('GET','/api/v1/workspace')
    assert r.status_code==503 and str(external) not in r.text and list(external.iterdir())==[]

def test_workspace_file_is_rejected(workspace):
    workspace.write_text('untouched')
    r=req('GET','/api/v1/workspace')
    assert r.status_code==503 and str(workspace) not in r.text and workspace.read_text()=='untouched'

def test_workspace_permissions_rejected(workspace, monkeypatch):
    workspace.mkdir()
    from backend.api import workspace as diagnostics
    monkeypatch.setattr(diagnostics.os,'access',lambda *args: False)
    r=req('GET','/api/v1/workspace')
    assert r.status_code==503 and str(workspace) not in r.text

def test_conflicting_create_and_stale_save_preserve_record(workspace):
    first=put(headers={'X-Project-Expected-Updated':'0'}); assert first.status_code==200
    before=req('GET',PATH).json(); assert put({**sample(),'name':'collision'}, {'X-Project-Expected-Updated':'0'}).status_code==409
    good=put({**sample(),'name':'new'}, {'X-Project-Expected-Updated':str(before['updated'])}); assert good.status_code==200
    assert good.json()['updated']>before['updated']
    assert put({**sample(),'name':'stale'}, {'X-Project-Expected-Updated':str(before['updated'])}).status_code==409
    assert req('GET',PATH).json()['name']=='new'

def test_deleted_project_not_recreated_by_stale_save():
    first=put().json(); assert req('DELETE',PATH,headers=HEAD).status_code==200
    assert put(headers={'X-Project-Expected-Updated':str(first['updated'])}).status_code==409
    assert req('GET',PATH).status_code==404

@pytest.mark.parametrize('bad',['-1','abc','1.0','99999999999999999999999'])
def test_invalid_revision_rejected(bad):
    assert put(headers={'X-Project-Expected-Updated':bad}).status_code==422
    assert req('GET',PATH).status_code==404

def test_backup_roundtrip_restores_exact_project_and_owned_archives(workspace, tmp_path, monkeypatch):
    aid,rid,raw=capture(); saved=req('GET',PATH).json(); archived=req('GET',PATH+'/archives/'+aid).json(); package=backup()
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE',str(tmp_path/'restored'))
    result=restore(package); assert result.status_code==201
    assert req('GET',PATH).json()==saved
    assert req('GET',PATH+'/archives/'+aid).json()==archived
    assert req('GET',PATH+'/imported-records/'+rid+'/content').content==raw
    assert backup()==package

def test_restore_conflict_and_write_guard_preserve_database(workspace):
    capture(); package=backup(); before=(workspace/'projects.sqlite3').read_bytes()
    assert restore(package).status_code==409
    assert restore(package,{}).status_code==403
    assert (workspace/'projects.sqlite3').read_bytes()==before

@pytest.mark.parametrize('variant',['outer','snapshot','archive_owner','manual_bytes','flags','duplicate_archive'])
def test_corrupt_backup_rejected_atomically(variant, tmp_path, monkeypatch):
    capture(); package=backup(); data=package['backup']
    if variant=='outer': package['sha256']='0'*64
    elif variant=='snapshot': data['project']['payload']+=' '
    elif variant=='archive_owner': data['archives'][0]['project_id']=str(uuid4())
    elif variant=='manual_bytes': data['imports'][0]['data_base64']='YQ=='
    elif variant=='flags': data['association_verified']=True
    elif variant=='duplicate_archive': data['archives'].append(data['archives'][0])
    if variant!='outer': rehash(package)
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE',str(tmp_path/'restored'))
    r=restore(package); assert r.status_code in (409,422)
    assert req('GET').json()==[]

def test_corrupt_stored_archive_prevents_backup(workspace):
    capture()
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute("UPDATE review_archives SET record_digest='bad'")
    assert req('GET',PATH+'/backup').status_code==409

def test_backup_missing_project():
    assert req('GET',PATH+'/backup').status_code==404


def test_backup_original_bytes_and_archived_originals(tmp_path, monkeypatch):
    from test_original_bytes import sample as original_sample
    raw = b'\xef\xbb\xbf\x00\xff inert bytes'
    assert put(original_sample(raw)).status_code==200
    sha=req('GET',PATH+'/archive-preview').json()['snapshot_sha256']
    aid=req('POST',PATH+'/archives',json={'expected_sha256':sha},headers=HEAD).json()['archive_id']
    package=backup(); original=req('GET',PATH).json()['original_files']
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE',str(tmp_path/'restored'))
    assert restore(package).status_code==201
    assert req('GET',PATH).json()['original_files']==original
    archived=json.loads(req('GET',PATH+'/archives/'+aid).json()['snapshot_json'])
    assert archived['original_files']==original
    assert base64.b64decode(original[0]['data_base64'])==raw


@pytest.mark.parametrize('variant',['archive','manual'])
def test_restore_rejects_other_project_record_id_collision(variant, tmp_path, monkeypatch):
    capture(); package=backup()
    destination=tmp_path/'destination'; monkeypatch.setenv('GNINA_STUDIO_WORKSPACE',str(destination))
    other=str(uuid4()); other_path=URL+'/'+other
    p={**sample(),'id':other}; sha=req('PUT',other_path,json=p,headers=HEAD).json()['sha256']
    req('POST',other_path+'/archives',json={'expected_sha256':sha},headers=HEAD)
    raw=b'unrelated'; req('POST',other_path+'/imported-records',json={'name':'other.bin','data_base64':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()},headers=HEAD)
    # Simulate a colliding opaque ID in a disposable database. Existing content
    # must not be changed, regardless of its integrity state.
    with sqlite3.connect(destination/'projects.sqlite3') as con:
        if variant=='archive':
            con.execute('UPDATE review_archives SET id=? WHERE project_id=?',(package['backup']['archives'][0]['id'],other))
        else:
            con.execute('UPDATE imported_records SET id=? WHERE project_id=?',(package['backup']['imports'][0]['id'],other))
    before=(destination/'projects.sqlite3').read_bytes()
    assert restore(package).status_code==409
    assert (destination/'projects.sqlite3').read_bytes()==before
    assert req('GET',PATH).status_code==404 and req('GET',other_path).json()['id']==other


def test_restore_rejects_out_of_range_timestamp(tmp_path, monkeypatch):
    put(); package=backup(); project=package['backup']['project']; payload=json.loads(project['payload']); payload['updated']=2**63
    project['payload']=json.dumps(payload,ensure_ascii=True,separators=(',',':')); project['sha256']=hashlib.sha256(project['payload'].encode()).hexdigest(); rehash(package)
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE',str(tmp_path/'destination'))
    assert restore(package).status_code in (409,422)
    assert req('GET').json()==[]


def test_backup_refuses_inconsistent_index_metadata(workspace):
    put()
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute("UPDATE projects SET name='wrong index'")
    assert req('GET',PATH+'/backup').status_code==409


def test_restore_never_bypasses_unverified_preview_guard(tmp_path, monkeypatch):
    put(); package=backup(); project=package['backup']['project']; payload=json.loads(project['payload']); payload['files'][0]['source']='decoded_output_preview'
    project['payload']=json.dumps(payload,ensure_ascii=True,separators=(',',':')); project['sha256']=hashlib.sha256(project['payload'].encode()).hexdigest(); rehash(package)
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE',str(tmp_path/'destination'))
    assert restore(package).status_code==409
    assert req('GET').json()==[]


@pytest.mark.parametrize('headers', [{}, {**HEAD, 'Origin': 'https://example.org'}])
def test_workspace_switch_rejects_unprotected_write(workspace, tmp_path, headers):
    target = tmp_path / 'unapproved'
    response = req('POST', '/api/v1/workspace', json={'path': str(target)}, headers=headers)
    assert response.status_code == 403
    assert not target.exists()
    assert req('GET', '/api/v1/workspace').json()['location'] == str(workspace)


@pytest.mark.parametrize('unsafe', ['directory', 'symlink', 'hardlink', 'sidecar'])
def test_workspace_switch_rejects_unsafe_storage_without_changing_owner(workspace, tmp_path, unsafe):
    assert put().status_code == 200
    before = (workspace / 'projects.sqlite3').read_bytes()
    target = tmp_path / 'destination'
    target.mkdir()
    external = tmp_path / 'external.txt'
    external.write_bytes(b'inert original bytes')
    database = target / 'projects.sqlite3'
    if unsafe == 'directory':
        database.mkdir()
    elif unsafe == 'symlink':
        database.symlink_to(external)
    elif unsafe == 'hardlink':
        database.hardlink_to(external)
    else:
        (target / 'projects.sqlite3-wal').symlink_to(external)
    response = req('POST', '/api/v1/workspace', json={'path': str(target)}, headers=HEAD)
    assert response.status_code in (400, 503)
    assert req('GET', '/api/v1/workspace').json()['location'] == str(workspace)
    assert external.read_bytes() == b'inert original bytes'
    assert (workspace / 'projects.sqlite3').read_bytes() == before
    assert req('GET', PATH).status_code == 200


def test_workspace_switch_rejects_linked_directory_before_creation(workspace, tmp_path):
    external = tmp_path / 'external'
    external.mkdir()
    alias = tmp_path / 'alias'
    alias.symlink_to(external, target_is_directory=True)
    response = req('POST', '/api/v1/workspace', json={'path': str(alias / 'new')}, headers=HEAD)
    assert response.status_code in (400, 503)
    assert not (external / 'new').exists()
    assert req('GET', '/api/v1/workspace').json()['location'] == str(workspace)


def test_workspace_switch_preserves_saved_project_and_can_return(workspace, tmp_path):
    assert put().status_code == 200
    before = (workspace / 'projects.sqlite3').read_bytes()
    destination = tmp_path / 'destination'
    response = req('POST', '/api/v1/workspace', json={'path': str(destination)}, headers=HEAD)
    assert response.status_code == 200
    assert response.json()['location'] == str(destination)
    assert req('GET', PATH).status_code == 404
    assert (workspace / 'projects.sqlite3').read_bytes() == before
    response = req('POST', '/api/v1/workspace', json={'path': str(workspace)}, headers=HEAD)
    assert response.status_code == 200
    assert req('GET', PATH).status_code == 200
