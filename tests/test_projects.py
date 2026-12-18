import asyncio
import sqlite3
import httpx
import pytest
from backend.main import app

ID='1f5c36c1-7e2d-4b4d-8bd9-d22695dc3198'
URL='/api/v1/projects'
HEAD={'X-Studio-Request':'review-project'}

@pytest.fixture(autouse=True)
def workspace(monkeypatch,tmp_path):
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE',str(tmp_path))
    return tmp_path

def req(method,path=URL,**kw):
    async def call():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1:8505') as c:
            return await c.request(method,path,**kw)
    return asyncio.run(call())

def sample():
    return {'id':ID,'name':'Review test','notes':'Original text','files':[{'id':'a','name':'notes.txt','role':'artifact','data':'sample\n','size':7}]}

def save(data=None):
    return req('PUT',URL+'/'+ID,json=data or sample(),headers=HEAD)

def test_roundtrip(workspace):
    r=save(); assert r.status_code==200 and len(r.json()['sha256'])==64
    assert req('GET').json()[0]['name']=='Review test'
    assert req('GET',URL+'/'+ID).json()['files']==sample()['files']
    assert (workspace/'projects.sqlite3').is_file()

def test_rename():
    assert save().status_code==200
    assert save({**sample(),'name':'Renamed'}).status_code==200
    assert len(req('GET').json())==1 and req('GET').json()[0]['name']=='Renamed'

def test_delete():
    assert save().status_code==200
    assert req('DELETE',URL+'/'+ID,headers=HEAD).status_code==200
    assert req('GET',URL+'/'+ID).status_code==404

def test_write_guard():
    assert req('PUT',URL+'/'+ID,json=sample()).status_code==403
    assert req('PUT',URL+'/'+ID,json=sample(),headers={**HEAD,'Origin':'https://example.org'}).status_code==403

def test_identity():
    assert save({**sample(),'id':'wrong'}).status_code==422
    assert req('GET',URL+'/not-a-uuid').status_code==422
    assert req('GET').json()==[]

def test_integrity(workspace):
    assert save().status_code==200
    with sqlite3.connect(workspace/'projects.sqlite3') as con:
        con.execute("UPDATE projects SET payload='{}'")
    assert req('GET',URL+'/'+ID).status_code==409

def test_duplicate_files():
    p=sample();p['files']*=2
    assert save(p).status_code==422

def test_limit(monkeypatch):
    monkeypatch.setattr('backend.api.projects.MAX_BODY',50)
    assert save().status_code==413
