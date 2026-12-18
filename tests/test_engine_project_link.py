"""Tests for persistent project_id association and filtering on engine jobs."""
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

import engine_helpers as h
from backend.engine.spec import SpecError, parse_request
from backend.main import app

URL = '/api/v1/engine-jobs'
HEADERS = {'x-studio-request': 'review-project'}


def test_project_id_validation():
    pid = str(uuid4())
    spec = parse_request(h.request_body('ok', project_id=pid))
    assert spec.project_id == pid
    assert spec.public()['project_id'] == pid
    with pytest.raises(SpecError, match='project_id'):
        parse_request(h.request_body('ok', project_id='not-a-uuid'))


def test_engine_jobs_persist_and_filter_by_project_id(tmp_path, monkeypatch):
    ws = tmp_path / 'ws'
    ws.mkdir()
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(ws))
    for k, v in h.make_environment(bindir).items():
        monkeypatch.setenv(k, v)

    pid_a, pid_b = str(uuid4()), str(uuid4())
    with TestClient(app, base_url='http://127.0.0.1') as client:
        r_a = client.post(URL, headers=HEADERS, json=h.request_body('ok', project_id=pid_a))
        r_b = client.post(URL, headers=HEADERS, json=h.request_body('ok', project_id=pid_b))
        assert r_a.status_code == 201 and r_b.status_code == 201
        id_a, id_b = r_a.json()['id'], r_b.json()['id']

        for jid in (id_a, id_b):
            for _ in range(100):
                st = client.get(f'{URL}/{jid}').json()['status']
                if st in ('succeeded', 'failed'):
                    break
                time.sleep(0.05)

        only_a = client.get(f'{URL}?project_id={pid_a}').json()['jobs']
        assert [j['id'] for j in only_a] == [id_a]
        assert only_a[0]['spec']['project_id'] == pid_a

        only_b = client.get(f'{URL}?project_id={pid_b}').json()['jobs']
        assert [j['id'] for j in only_b] == [id_b]
        assert client.get(f'{URL}?project_id=not-a-uuid').status_code == 422
