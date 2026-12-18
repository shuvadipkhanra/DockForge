"""Cancellation and migration qualification on disposable synthetic data only."""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from backend.demo_jobs import DemoJobStore, JobStoreError, event, timestamp
from backend.main import app

URL = '/api/v1/demo-jobs'
HEADERS = {'x-studio-request': 'review-project'}
LEGACY = """CREATE TABLE IF NOT EXISTS demo_jobs (
                seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
                workload TEXT NOT NULL CHECK(workload IN ('success','failure')),
                status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','interrupted')),
                progress INTEGER NOT NULL CHECK(progress IN (0,33,66,100)),
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, logs TEXT NOT NULL
            )"""


def legacy(workspace, states):
    path = workspace / 'demo-jobs.sqlite3'
    rows = []
    for seq, (workload, status, progress, names) in enumerate(states, 1):
        when = timestamp()
        rows.append((seq * 3, str(uuid4()), workload, status, progress, when, when,
                     json.dumps([event(name, when) for name in names], indent=2)))
    with sqlite3.connect(path) as con:
        con.execute(LEGACY)
        con.executemany('INSERT INTO demo_jobs VALUES (?,?,?,?,?,?,?,?)', rows)
    return rows


def snapshot(workspace):
    with sqlite3.connect(workspace / 'demo-jobs.sqlite3') as con:
        return (con.execute('PRAGMA user_version').fetchone()[0],
                con.execute('SELECT * FROM demo_jobs ORDER BY seq').fetchall(),
                con.execute('SELECT type,name,sql FROM sqlite_master ORDER BY name').fetchall())


TERMINALS = [
    ('success', 'succeeded', 100, ['queued','started','progress','progress','succeeded']),
    ('failure', 'failed', 33, ['queued','started','progress','failed']),
    ('success', 'interrupted', 66, ['queued','started','progress','progress','interrupted']),
]
ACTIVE = [('success', 'queued', 0, ['queued']),
          ('success', 'running', 66, ['queued','started','progress','progress'])]


def test_legacy_migration_preserves_records_and_restart(tmp_path):
    rows = legacy(tmp_path, TERMINALS + ACTIVE)
    project = tmp_path / 'projects.sqlite3'
    with sqlite3.connect(project) as con:
        con.execute('CREATE TABLE sentinel (value TEXT)')
        con.execute("INSERT INTO sentinel VALUES ('unchanged')")
    before = project.read_bytes()
    store = DemoJobStore(tmp_path)
    store.initialize()
    version, migrated, schema = snapshot(tmp_path)
    assert version == 2
    assert migrated[:3] == rows[:3]
    for old, new in zip(rows[3:], migrated[3:]):
        assert new[:3] == old[:3] and new[3] == 'interrupted' and new[4:6] == old[4:6]
        assert json.loads(new[-1])[:-1] == json.loads(old[-1])
    store.initialize()
    assert snapshot(tmp_path) == (version, migrated, schema)
    assert project.read_bytes() == before


def test_migration_failure_rolls_back_ddl_and_rows(tmp_path, monkeypatch):
    legacy(tmp_path, TERMINALS + ACTIVE)
    before = snapshot(tmp_path)
    store = DemoJobStore(tmp_path)
    original = store._transition
    def fail_after_write(*args):
        original(*args)
        raise sqlite3.OperationalError('injected failure')
    monkeypatch.setattr(store, '_transition', fail_after_write)
    with pytest.raises(sqlite3.OperationalError):
        store.initialize()
    assert snapshot(tmp_path) == before
    assert store.worker_available is False


@pytest.mark.parametrize('damage', ['invalid logs', 'unknown version', 'extra table'])
def test_migration_refuses_unrecognized_storage(tmp_path, damage):
    legacy(tmp_path, TERMINALS)
    with sqlite3.connect(tmp_path / 'demo-jobs.sqlite3') as con:
        if damage == 'invalid logs':
            con.execute("UPDATE demo_jobs SET logs='bad'")
        elif damage == 'unknown version':
            con.execute('PRAGMA user_version=99')
        else:
            con.execute('CREATE TABLE unexpected (x TEXT)')
    before = snapshot(tmp_path)
    with pytest.raises((JobStoreError, ValueError)):
        DemoJobStore(tmp_path).initialize()
    assert snapshot(tmp_path) == before


def test_project_database_alias_rejected(tmp_path):
    project = tmp_path / 'projects.sqlite3'
    with sqlite3.connect(project) as con:
        con.execute('CREATE TABLE sentinel (x TEXT)')
    before = project.read_bytes()
    (tmp_path / 'demo-jobs.sqlite3').hardlink_to(project)
    with pytest.raises(JobStoreError):
        DemoJobStore(tmp_path).initialize()
    assert project.read_bytes() == before


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(tmp_path))
    monkeypatch.setattr('backend.demo_jobs.TICK_SECONDS', 60)
    with TestClient(app, base_url='http://127.0.0.1') as c:
        yield c


def submit(client, workload='success'):
    response = client.post(URL, headers=HEADERS, json={'workload':workload})
    assert response.status_code == 201
    return response.json()


@pytest.mark.parametrize('workload,ticks,progress', [('success',0,0),('success',1,0),('success',2,33),('success',3,66),('failure',2,33)])
def test_cancel_active_job(client, tmp_path, workload, ticks, progress):
    job = submit(client, workload)
    store = app.state.demo_jobs
    for _ in range(ticks):
        store.tick()
    before = store.get(job['id'])
    url = f"{URL}/{job['id']}/cancel"
    result = client.post(url, headers=HEADERS)
    assert result.status_code == 200, result.text
    record = result.json()
    assert record['status'] == 'cancelled' and record['progress'] == progress
    assert record['logs'][:-1] == before['logs'] and record['logs'][-1]['event'] == 'cancelled'
    assert record['created_at'] == before['created_at'] and record['error'] is None
    assert all(record[k] is False for k in ('execution_verified','association_verified','scientifically_validated'))
    assert record['demonstration'] is True
    saved = snapshot(tmp_path)
    assert client.post(url, headers=HEADERS).status_code == 409
    store.tick()
    store.initialize()
    assert snapshot(tmp_path) == saved
    assert client.get(f"{URL}/{job['id']}").json() == record
    assert client.get(URL).json() == [record]


@pytest.mark.parametrize('workload,ticks', [('success',4),('failure',3)])
def test_terminal_cancellation_conflict(client, tmp_path, workload, ticks):
    job = submit(client, workload)
    for _ in range(ticks):
        app.state.demo_jobs.tick()
    before = snapshot(tmp_path)
    assert client.post(f"{URL}/{job['id']}/cancel", headers=HEADERS).status_code == 409
    assert snapshot(tmp_path) == before


def test_cancel_protected_and_bounded(client, tmp_path):
    job = submit(client)
    url = f"{URL}/{job['id']}/cancel"
    before = snapshot(tmp_path)
    assert client.post(url).status_code == 403
    assert client.post(url, headers={**HEADERS,'origin':'http://foreign.invalid'}).status_code == 403
    assert client.post(url, headers=HEADERS, json={}).status_code == 422
    assert client.post(url, headers=HEADERS, content=b'x'*1025).status_code == 413
    assert client.post(f'{URL}/not-a-uuid/cancel', headers=HEADERS).status_code == 422
    assert client.post(f'{URL}/{uuid4()}/cancel', headers=HEADERS).status_code == 404
    assert snapshot(tmp_path) == before


def test_cancel_completion_race_and_queue_continues(client):
    first, second = submit(client), submit(client)
    store = app.state.demo_jobs
    for _ in range(3):
        store.tick()
    gate = Barrier(2)
    def finish():
        gate.wait(timeout=3)
        store.tick()
    def cancel():
        gate.wait(timeout=3)
        return client.post(f"{URL}/{first['id']}/cancel", headers=HEADERS)
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(finish), pool.submit(cancel)
        a.result(timeout=5)
        result = b.result(timeout=5)
    final = store.get(first['id'])
    assert (result.status_code, final['status']) in {(200,'cancelled'),(409,'succeeded')}
    for _ in range(4):
        store.tick()
    assert store.get(first['id']) == final
    assert store.get(second['id'])['status'] == 'succeeded'


def test_project_reverse_symlink_rejected(tmp_path):
    legacy(tmp_path, TERMINALS)
    project = tmp_path / 'projects.sqlite3'
    project.symlink_to(tmp_path / 'demo-jobs.sqlite3')
    before = project.read_bytes()
    with pytest.raises(JobStoreError):
        DemoJobStore(tmp_path).initialize()
    assert project.read_bytes() == before


def test_project_dangling_alias_prevents_creation(tmp_path):
    path = tmp_path / 'demo-jobs.sqlite3'
    (tmp_path / 'projects.sqlite3').symlink_to(path)
    with pytest.raises(JobStoreError):
        DemoJobStore(tmp_path).initialize()
    assert not path.exists()


def test_lifespan_restart_keeps_cancelled_and_interrupts_other(tmp_path, monkeypatch):
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(tmp_path))
    monkeypatch.setattr('backend.demo_jobs.TICK_SECONDS', 60)
    with TestClient(app, base_url='http://127.0.0.1') as c:
        first, second = submit(c), submit(c)
        response = c.post(f"{URL}/{first['id']}/cancel", headers=HEADERS)
        assert response.status_code == 200
        cancelled = response.json()
    with TestClient(app, base_url='http://127.0.0.1') as c:
        assert c.get(f"{URL}/{first['id']}").json() == cancelled
        interrupted = c.get(f"{URL}/{second['id']}").json()
        assert interrupted['status'] == 'interrupted'
        before = snapshot(tmp_path)
        assert c.post(f"{URL}/{second['id']}/cancel", headers=HEADERS).status_code == 409
        assert snapshot(tmp_path) == before
