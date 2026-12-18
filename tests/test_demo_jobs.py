"""Synthetic, fixed-workload job API. No scientific data or subprocesses."""
import time
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from backend.main import app

URL = '/api/v1/demo-jobs'
HEADERS = {'x-studio-request': 'review-project'}
FLAGS = ('execution_verified', 'association_verified', 'scientifically_validated')


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(tmp_path))
    return tmp_path


@pytest.fixture
def client(workspace):
    with TestClient(app, base_url='http://127.0.0.1') as client:
        yield client


def create(client, workload='success'):
    response = client.post(URL, headers=HEADERS, json={'workload': workload})
    assert response.status_code == 201, response.text
    job = response.json()
    assert str(UUID(job['id'])) == job['id']
    assert job['status'] == 'queued' and job['progress'] == 0
    assert job['demonstration'] is True
    assert all(job[key] is False for key in FLAGS)
    return job


def wait_for(client, job_id, states):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f'{URL}/{job_id}')
        assert response.status_code == 200, response.text
        record = response.json()
        if record['status'] in states:
            return record
        time.sleep(0.025)
    pytest.fail(f'No expected state {states}; last record: {record}')


def test_success_progress_logs_and_list(client):
    job = create(client)
    running = wait_for(client, job['id'], {'running'})
    assert running['progress'] < 100
    done = wait_for(client, job['id'], {'succeeded'})
    assert done['progress'] == 100 and done['error'] is None
    assert [event['event'] for event in done['logs']] == ['queued', 'started', 'progress', 'progress', 'succeeded']
    assert all(event['timestamp'] for event in done['logs'])
    assert all(done[key] is False for key in FLAGS)
    assert client.get(URL).json() == [done]


def test_fixed_failure(client):
    job = create(client, 'failure')
    failed = wait_for(client, job['id'], {'failed'})
    assert 0 < failed['progress'] < 100
    assert failed['error'] == 'Demonstration failure (fixed synthetic workload).'
    assert failed['logs'][-1]['event'] == 'failed'
    assert all(failed[key] is False for key in FLAGS)


def test_queue_has_unique_ids_and_serial_processing(client):
    a, b = create(client), create(client)
    assert a['id'] != b['id']
    wait_for(client, a['id'], {'running'})
    assert client.get(f"{URL}/{b['id']}").json()['status'] == 'queued'
    wait_for(client, a['id'], {'succeeded'})
    wait_for(client, b['id'], {'succeeded'})


@pytest.mark.parametrize('payload', [
    {}, {'workload': 'arbitrary'}, {'workload': 'success', 'command': 'not allowed'},
    {'workload': 'success', 'project_id': 'not allowed'}, {'workload': True},
    {'workload': ['success']},
])
def test_strict_fixed_workload(client, payload):
    assert client.post(URL, headers=HEADERS, json=payload).status_code == 422
    assert client.get(URL).json() == []


def test_write_security_and_body_cap(client):
    assert client.post(URL, json={'workload':'success'}).status_code == 403
    assert client.post(URL, headers={**HEADERS, 'origin':'http://other.invalid'}, json={'workload':'success'}).status_code == 403
    assert client.post(URL, headers=HEADERS, content='{}').status_code == 415
    assert client.post(URL, headers={**HEADERS, 'content-type':'application/json'}, content=b' ' * 1025).status_code == 413
    assert client.post(URL, headers={**HEADERS, 'content-type':'application/json'}, content='{"workload":"success","workload":"failure"}').status_code == 422
    assert client.get(URL).json() == []
    assert client.get('/api/v1/jobs').status_code == 404
    assert client.get('/api/v1/health').json()['engine_execution'] is False


def test_identifier_validation(client):
    assert client.get(f'{URL}/not-an-id').status_code == 422
    assert client.get(f'{URL}/{uuid4()}').status_code == 404


def test_restart_preserves_terminal_and_marks_unfinished(workspace):
    with TestClient(app, base_url='http://127.0.0.1') as first:
        terminal = wait_for(first, create(first)['id'], {'succeeded'})
        active = create(first)
        wait_for(first, active['id'], {'running'})
        queued = create(first)
    with TestClient(app, base_url='http://127.0.0.1') as second:
        assert second.get(f"{URL}/{terminal['id']}").json() == terminal
        for unfinished in (active, queued):
            record = second.get(f"{URL}/{unfinished['id']}").json()
            assert record['status'] == 'interrupted'
            assert record['logs'][-1]['event'] == 'interrupted'
            assert record['progress'] < 100
        assert len(second.get(URL).json()) == 3


def test_separate_workspace_and_project_storage(client, workspace):
    identifier = str(uuid4())
    assert client.put('/api/v1/projects/' + identifier, headers=HEADERS,
                      json={'id':identifier, 'name':'Synthetic review'}).status_code == 200
    original = (workspace / 'projects.sqlite3').read_bytes()
    wait_for(client, create(client)['id'], {'succeeded'})
    assert (workspace / 'projects.sqlite3').read_bytes() == original
    assert (workspace / 'demo-jobs.sqlite3').is_file()


def test_symlink_database_refused_without_touching_target(workspace):
    target = workspace.parent / (workspace.name + '-outside')
    target.write_bytes(b'not a database')
    (workspace / 'demo-jobs.sqlite3').symlink_to(target)
    with TestClient(app, base_url='http://127.0.0.1') as client:
        assert client.get(URL).status_code == 503
        assert client.get('/api/v1/health').status_code == 200
    assert target.read_bytes() == b'not a database'


def test_record_cap_rejects_without_discarding_history(client, monkeypatch):
    monkeypatch.setattr('backend.demo_jobs.MAX_JOBS', 2)
    a, b = create(client), create(client)
    assert client.post(URL, headers=HEADERS, json={'workload':'success'}).status_code == 409
    assert {record['id'] for record in client.get(URL).json()} == {a['id'], b['id']}


def test_invalid_stored_log_not_silently_repaired(workspace):
    import sqlite3
    with TestClient(app, base_url='http://127.0.0.1') as first:
        job = wait_for(first, create(first)['id'], {'succeeded'})
    with sqlite3.connect(workspace / 'demo-jobs.sqlite3') as con:
        con.execute("UPDATE demo_jobs SET logs='invalid' WHERE id=?", (job['id'],))
    with TestClient(app, base_url='http://127.0.0.1') as second:
        assert second.get(URL).status_code == 503
        assert second.get('/api/v1/health').status_code == 200
    with sqlite3.connect(workspace / 'demo-jobs.sqlite3') as con:
        assert con.execute('SELECT logs FROM demo_jobs WHERE id=?', (job['id'],)).fetchone() == ('invalid',)


def test_missing_database_during_service_is_not_recreated(client, workspace):
    path = workspace / 'demo-jobs.sqlite3'
    path.unlink()
    assert client.get(URL).status_code == 503
    assert not path.exists()


def test_distinct_workspace_cannot_read_another_jobs(workspace, monkeypatch):
    with TestClient(app, base_url='http://127.0.0.1') as first:
        job = create(first)
    second_workspace = workspace / 'separate-workspace'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(second_workspace))
    with TestClient(app, base_url='http://127.0.0.1') as second:
        assert second.get(URL).json() == []
        assert second.get(f"{URL}/{job['id']}").status_code == 404
        assert second.get(URL, headers={'host':'external.invalid'}).status_code == 400
