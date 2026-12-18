"""GS-09B engine API through FastAPI's TestClient, using the fake GNINA stub only."""
import json
import time

import pytest
from fastapi.testclient import TestClient

import engine_helpers as h
from backend.main import app

URL = '/api/v1/engine-jobs'
HEADERS = {'x-studio-request': 'review-project'}
FLAGS = ('execution_verified', 'association_verified', 'scientifically_validated', 'demonstration')
ZERO = '00000000-0000-4000-8000-000000000000'


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    path = tmp_path / 'ws'
    path.mkdir()
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(path))
    return path


@pytest.fixture
def enabled(tmp_path, workspace, monkeypatch):
    (tmp_path / 'bin').mkdir()
    for key, value in h.make_environment(tmp_path / 'bin').items():
        monkeypatch.setenv(key, value)
    return tmp_path / 'bin'


def new_client():
    return TestClient(app, base_url='http://127.0.0.1')


def post(client, mode='ok', **extra):
    return client.post(URL, headers=HEADERS, json=h.request_body(mode, **extra))


def wait_for(client, ident, states, limit=15):
    end = time.monotonic() + limit
    record = None
    while time.monotonic() < end:
        response = client.get(f'{URL}/{ident}')
        assert response.status_code == 200, response.text
        record = response.json()
        if record['status'] in states:
            return record
        time.sleep(0.05)
    pytest.fail(f'No state in {states}; last: {record}')


def engine_files(workspace):
    return sorted(p.name for p in workspace.iterdir() if p.name.startswith('engine-jobs'))


def test_default_off_every_route_is_503_and_nothing_is_created(workspace):
    with new_client() as client:
        assert client.get('/api/v1/health').json()['engine_execution'] is False
        assert 'disabled' in post(client).json()['detail']
        assert post(client).status_code == 503
        assert client.get(URL).status_code == 503
        assert client.get(f'{URL}/{ZERO}').status_code == 503
        assert client.post(f'{URL}/{ZERO}/cancel', headers=HEADERS).status_code == 503
    assert engine_files(workspace) == []


def test_enabled_but_misconfigured_is_503_and_health_stays_false(enabled, workspace, monkeypatch):
    monkeypatch.setenv('GNINA_STUDIO_GNINA_SHA256', 'not-a-hash')
    with new_client() as client:
        assert client.get('/api/v1/health').json()['engine_execution'] is False
        response = client.get(URL)
        assert response.status_code == 503 and 'misconfigured' in response.json()['detail']
    assert engine_files(workspace) == []


def test_full_run_through_the_api(enabled, workspace):
    with new_client() as client:
        assert client.get('/api/v1/health').json()['engine_execution'] is True
        created = post(client, exhaustiveness=4)
        assert created.status_code == 201, created.text
        job = created.json()
        assert job['status'] == 'queued' and all(job[f] is False for f in FLAGS)
        done = wait_for(client, job['id'], {'succeeded', 'failed'})
        assert done['status'] == 'succeeded', done
        assert all(done[f] is False for f in FLAGS)
        assert done['output']['sha256'] and done['binary']['banner'].startswith('gnina v0.0.0 FAKE-STUB')
        assert client.get(URL).json()['jobs'][0]['id'] == job['id']
        # the synthetic demonstration API is unaffected by the engine being on
        demo = client.post('/api/v1/demo-jobs', headers=HEADERS, json={'workload': 'success'})
        assert demo.status_code == 201 and demo.json()['demonstration'] is True


def test_validation_and_guards(enabled):
    with new_client() as client:
        body = h.request_body()
        assert client.post(URL, json=body).status_code == 403
        assert client.post(URL, headers=HEADERS, content=json.dumps(body),
                           ).status_code == 415
        for bad in ({**body, 'cpu': True}, {**body, 'exhaustiveness': 0}, {**body, 'cnn_scoring': 'x'}, [], {}):
            assert client.post(URL, headers=HEADERS, json=bad).status_code == 422
        assert client.post(URL, headers={**HEADERS, 'content-type': 'application/json'}, content=b'{').status_code == 422
        assert client.get(f'{URL}/not-a-uuid').status_code == 422
        assert client.get(f'{URL}/{ZERO}').status_code == 404
        assert client.get(URL).json() == {'jobs': []}


def test_cancel_running_and_conflicts(enabled):
    with new_client() as client:
        job = post(client, 'child').json()
        wait_for(client, job['id'], {'running'})
        assert client.post(f"{URL}/{job['id']}/cancel", headers=HEADERS, content=b'x').status_code == 422
        assert client.post(f"{URL}/{job['id']}/cancel").status_code == 403
        cancelled = client.post(f"{URL}/{job['id']}/cancel", headers=HEADERS)
        assert cancelled.status_code == 200 and cancelled.json()['status'] == 'cancelled'
        assert client.post(f"{URL}/{job['id']}/cancel", headers=HEADERS).status_code == 409
        assert client.post(f'{URL}/{ZERO}/cancel', headers=HEADERS).status_code == 404


def test_missing_gpu_is_refused_without_creating_a_job(enabled, workspace):
    h.nvidia_smi(enabled, h.OTHER_UUID)
    with new_client() as client:
        response = post(client)
        assert response.status_code == 503 and 'GPU' in response.json()['detail']
        assert client.get(URL).json() == {'jobs': []}


def test_service_stop_interrupts_and_a_restart_keeps_the_record(enabled, workspace):
    with new_client() as client:
        job = post(client, 'child').json()
        wait_for(client, job['id'], {'running'})
    with new_client() as client:
        record = client.get(f"{URL}/{job['id']}").json()
        assert (record['status'], record['error_code']) == ('interrupted', 'interrupted')
        assert client.post(f"{URL}/{job['id']}/cancel", headers=HEADERS).status_code == 409
