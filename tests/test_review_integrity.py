from test_projects import req, sample, save, ID, URL, HEAD, workspace
from test_archives import create, OTHER
import sqlite3

BASE=URL+'/'+ID

def setup_archive(data=None):
    assert save(data).status_code==200
    return create().json()['archive_id']

def compare(aid, project=ID):
    return req('GET',URL+'/'+project+'/archives/'+aid+'/comparison')

def test_same_snapshot():
    aid=setup_archive()
    r=compare(aid); assert r.status_code==200
    x=r.json(); assert x['snapshot_identical'] and not x['review_content_changed']
    assert x['file_changes'][0]['status']=='unchanged'
    assert not x['execution_verified'] and not x['association_verified'] and not x['scientifically_validated']

def test_changed_notes_and_opaque_rows():
    aid=setup_archive()
    assert save({**sample(),'notes':'edited','rows':[{'value':'user record'}]}).status_code==200
    x=compare(aid).json(); assert x['changed_review_fields']==['notes']
    assert x['result_records_changed'] and x['current_result_row_count']==1
    assert not x['files_changed'] and x['review_content_changed']

def test_duplicate_names_and_modified_identity():
    a=sample(); a['files'].append({**a['files'][0], 'id':'b'})
    aid=setup_archive(a)
    b=sample(); b['files'][0]['data']='different'; b['files'][0]['size']=9
    b['files'].append({**b['files'][0],'id':'c'})
    assert save(b).status_code==200
    x=compare(aid).json(); assert {f['id']:f['status'] for f in x['file_changes']}=={'a':'changed','b':'removed','c':'added'}

def test_cross_project():
    aid=setup_archive()
    assert req('PUT',URL+'/'+OTHER,json={**sample(),'id':OTHER},headers=HEAD).status_code==200
    assert compare(aid,OTHER).status_code==404

def test_tampered_current(workspace):
    aid=setup_archive()
    with sqlite3.connect(workspace/'projects.sqlite3') as con: con.execute("UPDATE projects SET payload='{}'")
    assert compare(aid).status_code==409

def test_tampered_archive(workspace):
    aid=setup_archive()
    with sqlite3.connect(workspace/'projects.sqlite3') as con: con.execute("UPDATE review_archives SET payload='{}'")
    assert compare(aid).status_code==409

def test_read_only():
    aid=setup_archive()
    before=req('GET',BASE+'/archives/'+aid).json()
    assert compare(aid).status_code==200
    assert req('GET',BASE+'/archives/'+aid).json()==before
    assert len(req('GET',BASE+'/archives').json())==1


def test_comparison_reads_in_one_transaction(monkeypatch):
    """Trace the existing comparison transaction without altering the schema."""
    aid = setup_archive()
    statements = []
    connect = sqlite3.connect

    def traced_connect(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.set_trace_callback(statements.append)
        return con

    monkeypatch.setattr(sqlite3, 'connect', traced_connect)
    response = compare(aid)
    assert response.status_code == 200
    transaction = [sql.strip().upper() for sql in statements]
    begin = transaction.index('BEGIN')
    current = next(i for i, sql in enumerate(transaction)
                   if sql.startswith('SELECT PAYLOAD,DIGEST FROM PROJECTS'))
    archived = next(i for i, sql in enumerate(transaction)
                    if sql.startswith('SELECT ID,CREATED,PAYLOAD,DIGEST,RECORD_DIGEST FROM REVIEW_ARCHIVES'))
    commit = transaction.index('COMMIT')
    assert begin < current < archived < commit
    assert transaction.count('BEGIN') == transaction.count('COMMIT') == 1
    assert not any(sql.startswith(('INSERT ', 'UPDATE ', 'DELETE ', 'REPLACE ', 'ALTER ', 'DROP '))
                   for sql in transaction)
