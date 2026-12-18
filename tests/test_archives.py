from test_projects import req, sample, save, ID, URL, HEAD, workspace
import hashlib
import sqlite3

BASE=URL+'/'+ID
OTHER='2f5c36c1-7e2d-4b4d-8bd9-d22695dc3198'

def create():
    m=req('GET',BASE+'/archive-preview').json()
    return req('POST',BASE+'/archives',json={'expected_sha256':m['snapshot_sha256']},headers=HEAD)

def test_snapshot_and_hashes():
    assert save().status_code==200
    r=create(); assert r.status_code==201
    a=r.json(); assert a['files'][0]['sha256']==hashlib.sha256(b'sample\n').hexdigest()
    assert a['scientifically_validated'] is False and a['execution_verified'] is False
    assert save({**sample(),'name':'Later name','files':[]}).status_code==200
    data=req('GET',BASE+'/archives/'+a['archive_id']).json()
    assert data['manifest']['project_name']=='Review test'
    assert hashlib.sha256(data['snapshot_json'].encode()).hexdigest()==a['snapshot_sha256']
    assert len(req('GET',BASE+'/archives').json())==1

def test_project_isolation_and_delete():
    assert save().status_code==200
    a=create().json()['archive_id']
    assert req('PUT',URL+'/'+OTHER,json={**sample(),'id':OTHER},headers=HEAD).status_code==200
    assert req('GET',URL+'/'+OTHER+'/archives').json()==[]
    assert req('GET',URL+'/'+OTHER+'/archives/'+a).status_code==404
    assert req('DELETE',BASE,headers=HEAD).status_code==200
    assert save().status_code==200
    assert req('GET',BASE+'/archives').json()==[]

def test_stale_and_guard():
    assert save().status_code==200
    old=req('GET',BASE+'/archive-preview').json()['snapshot_sha256']
    assert save({**sample(),'notes':'changed'}).status_code==200
    assert req('POST',BASE+'/archives',json={'expected_sha256':old},headers=HEAD).status_code==409
    assert req('POST',BASE+'/archives',json={'expected_sha256':old}).status_code==403
    assert req('GET',BASE+'/archives').json()==[]

def test_tampered_archive(workspace):
    assert save().status_code==200
    aid=create().json()['archive_id']
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute("UPDATE review_archives SET payload='{}'")
    assert req('GET',BASE+'/archives/'+aid).status_code==409

def test_demo_label_and_limit(monkeypatch):
    assert save({**sample(),'demo':True,'rows':[{'value':'synthetic'}]}).status_code==200
    monkeypatch.setattr('backend.api.archives.MAX_ARCHIVES',1)
    a=create().json(); assert a['source']=='synthetic_demo' and a['result_row_count']==1
    assert create().status_code==409

def test_unknown_project():
    assert req('GET',BASE+'/archive-preview').status_code==404
    assert req('GET',BASE+'/archives').status_code==404
