"""Inert local project storage only; no scientific services or inputs."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from backend.main import app
from test_projects import HEAD, ID, sample

WORKSPACE = '/api/v1/workspace'
PROJECT = '/api/v1/projects/' + ID


@pytest.fixture
def locations(monkeypatch, tmp_path):
    initial = tmp_path / 'initial'
    target = tmp_path / 'selected'
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(initial))
    return initial, target, Path(os.environ['GNINA_STUDIO_WORKSPACE_CONFIG'])


def switch(client, target, **kwargs):
    return client.post(WORKSPACE, json={'path': str(target), **kwargs}, headers=HEAD)


def test_preference_survives_fresh_process_and_browser_session(locations):
    initial, target, config = locations
    with TestClient(app, base_url='http://localhost') as client:
        assert switch(client, target).status_code == 200
        assert client.get(WORKSPACE).json()['configuration_persisted'] is True
        assert client.put(PROJECT, json=sample(), headers=HEAD).status_code == 200
        expected = client.get(PROJECT).json()
    # New interpreter, new client, original bootstrap environment, no browser storage.
    code = '''import json
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app, base_url='http://localhost') as c:
    print(json.dumps([c.get('/api/v1/workspace').json(), c.get(%r).json()]))
''' % PROJECT
    result = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, check=True, timeout=30)
    status, reopened = json.loads(result.stdout.strip().splitlines()[-1])
    assert status['location'] == str(target)
    assert status['configuration_persisted'] is True
    assert reopened == expected
    assert json.loads(config.read_text()) == {'schema_version': 1, 'location': str(target)}
    assert config.stat().st_mode & 0o777 == 0o600


def test_switch_isolation_and_backup_restore(locations):
    initial, target, config = locations
    with TestClient(app, base_url='http://localhost') as c:
        assert c.put(PROJECT, json=sample(), headers=HEAD).status_code == 200
        original = c.get(PROJECT).json()
        backup = c.get(PROJECT + '/backup').json()
        assert switch(c, target).status_code == 200
        assert c.get(PROJECT).status_code == 404
        assert c.post('/api/v1/projects/restore', json=backup, headers=HEAD).status_code == 201
        assert c.get(PROJECT).json() == original
        assert switch(c, initial).status_code == 200
        assert c.get(PROJECT).json() == original
    with TestClient(app, base_url='http://localhost') as c:
        assert c.get(WORKSPACE).json()['location'] == str(initial)
        assert c.get(PROJECT).json() == original


def test_protected_and_stale_switch_no_preference_write(locations):
    initial, target, config = locations
    with TestClient(app, base_url='http://localhost') as c:
        for headers in ({}, {**HEAD, 'Origin': 'https://example.org'}):
            assert c.post(WORKSPACE, json={'path': str(target)}, headers=headers).status_code == 403
        assert switch(c, target, expected_location='/not-active').status_code == 409
        assert not target.exists() and not config.exists()


def test_invalid_and_unwritable_targets_keep_selection(locations, monkeypatch):
    initial, target, config = locations
    with TestClient(app, base_url='http://localhost') as c:
        assert switch(c, target).status_code == 200
        before = config.read_bytes()
        bad = initial.parent / 'bad'
        bad.write_text('unchanged')
        assert switch(c, bad).status_code in (400, 503)
        assert switch(c, Path('relative')).status_code == 400
        from backend.api import workspace
        def denied(_):
            raise PermissionError('inert permission failure')
        monkeypatch.setattr(workspace, '_check_writable_directory', denied)
        assert switch(c, initial).status_code in (400, 503)
        assert c.get(WORKSPACE).json()['location'] == str(target)
        assert config.read_bytes() == before and bad.read_text() == 'unchanged'


def test_config_write_failure_keeps_selection(locations, monkeypatch):
    initial, target, config = locations
    with TestClient(app, base_url='http://localhost') as c:
        assert switch(c, target).status_code == 200
        before = config.read_bytes()
        from backend import workspace_preferences
        def denied(*args):
            raise OSError('inert replace failure')
        monkeypatch.setattr(workspace_preferences.os, 'replace', denied)
        assert switch(c, initial).status_code == 503
        assert c.get(WORKSPACE).json()['location'] == str(target)
        assert config.read_bytes() == before
        assert list(config.parent.glob('.workspace-*')) == []


def test_missing_selected_directory_fails_closed(locations):
    initial, target, config = locations
    with TestClient(app, base_url='http://localhost') as c:
        assert switch(c, target).status_code == 200
        # Rename rather than delete any data.
        target.rename(target.with_name('offline'))
        assert c.get(WORKSPACE).status_code == 503
        assert c.get(PROJECT).status_code == 503
        assert not target.exists()
    with pytest.raises(RuntimeError, match='Saved workspace unavailable'):
        with TestClient(app, base_url='http://localhost'):
            pass
    assert not target.exists()


def test_invalid_preference_fails_closed(locations):
    initial, target, config = locations
    config.parent.mkdir()
    config.write_text('{broken')
    with pytest.raises(RuntimeError, match='Saved workspace unavailable'):
        with TestClient(app, base_url='http://localhost'):
            pass
    assert config.read_text() == '{broken'


def test_temporary_location_and_preference_are_distinct(locations):
    initial, target, config = locations
    with TestClient(app, base_url='http://localhost') as c:
        r = switch(c, target)
        assert r.status_code == 200
        assert r.json()['storage_class'] == 'temporary-location'
        assert r.json()['configuration_persisted'] is True


def test_loopback_server_restart(locations):
    """Actual Uvicorn stop/start, separate processes and fresh HTTP clients."""
    import socket
    import time
    from contextlib import contextmanager
    import httpx

    initial, target, config = locations

    @contextmanager
    def server():
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        process = subprocess.Popen([sys.executable, '-B', '-m', 'uvicorn', 'backend.main:app',
                                    '--host', '127.0.0.1', '--port', str(port), '--log-level', 'warning'],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=2, trust_env=False) as client:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        pytest.fail('Disposable server exited during startup: ' + process.stdout.read().decode(errors='replace'))
                    try:
                        if client.get(WORKSPACE).status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(.05)
                else:
                    pytest.fail('Disposable loopback server did not become ready')
                yield client
        finally:
            process.terminate()
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate(timeout=5)

    with server() as c:
        assert switch(c, target).status_code == 200
        assert c.put(PROJECT, json=sample(), headers=HEAD).status_code == 200
        expected = c.get(PROJECT).json()
    with server() as c:
        assert c.get(WORKSPACE).json()['location'] == str(target)
        assert c.get(PROJECT).json() == expected
