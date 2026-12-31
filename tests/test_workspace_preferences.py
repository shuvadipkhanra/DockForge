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


def test_default_user_data_storage_and_flexible_workspace_switching_with_auth(tmp_path, monkeypatch):
    from uuid import uuid4
    from fastapi.testclient import TestClient
    from backend.main import app

    write_headers = {'x-studio-request': 'review-project'}

    def _payload(pid: str, name: str) -> dict:
        return {
            'id': pid,
            'name': name,
            'mode': 'docking',
            'rows': [],
            'demo': False,
            'updated': 1700000000,
        }

    def _extract_ids(resp_json) -> set[str]:
        items = resp_json.get('projects', []) if isinstance(resp_json, dict) else resp_json
        return {item['id'] for item in items}

    user_data = tmp_path / 'dockforge-user-data'
    custom_a = tmp_path / 'project-folder-a'
    custom_b = tmp_path / 'project-folder-b'
    cfg_file = tmp_path / 'config' / 'workspace.json'

    monkeypatch.setenv('DOCKFORGE_AUTH_ENABLED', '1')
    monkeypatch.setenv('DOCKFORGE_USER_DATA_DIR', str(user_data))
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE_CONFIG', str(cfg_file))
    monkeypatch.delenv('GNINA_STUDIO_WORKSPACE', raising=False)
    monkeypatch.delenv('DOCKFORGE_STORAGE_DIR', raising=False)
    monkeypatch.delenv('DOCKFORGE_AUTH_DIR', raising=False)
    monkeypatch.delenv('DOCKFORGE_PINNED_AUTH_ROOT', raising=False)

    default_ws = user_data / 'workspace'

    with TestClient(app, base_url='http://127.0.0.1') as client:
        reg = client.post('/api/v1/auth/register', json={
            'user_id': 'researcher1',
            'password': 'DockForge!2026',
            'display_name': 'Researcher One',
        })
        assert reg.status_code in (200, 201), reg.text

        # 1. Default workspace is DockForge user data (outside repo), accessible with auth enabled.
        st0 = client.get('/api/v1/workspace')
        assert st0.status_code == 200, st0.text
        assert st0.json()['location'] == str(default_ws)

        pid_default = str(uuid4())
        save0 = client.put(f'/api/v1/projects/{pid_default}', json=_payload(pid_default, 'Default-Project'), headers=write_headers)
        assert save0.status_code == 200, save0.text
        assert (default_ws / 'users' / 'researcher1' / 'projects.sqlite3').exists()
        assert (user_data / '.auth' / 'auth.db').exists()

        # 2. Switch to custom folder A while authenticated -> no 401, no 503.
        sw_a = client.post('/api/v1/workspace', json={'path': str(custom_a), 'expected_location': str(default_ws)}, headers=write_headers)
        assert sw_a.status_code == 200, sw_a.text
        assert sw_a.json()['location'] == str(custom_a)
        assert sw_a.json()['configuration_persisted'] is True

        st_a = client.get('/api/v1/workspace')
        assert st_a.status_code == 200 and st_a.json()['location'] == str(custom_a)

        pid_a = str(uuid4())
        save_a = client.put(f'/api/v1/projects/{pid_a}', json=_payload(pid_a, 'Frag0-Project'), headers=write_headers)
        assert save_a.status_code == 200, save_a.text
        assert (custom_a / 'users' / 'researcher1' / 'projects.sqlite3').exists()
        # Auth stays anchored in DockForge user data, not duplicated into custom folder A.
        assert not (custom_a / '.auth').exists()

        # 3. Switch to custom folder B while still logged in -> session stays valid.
        sw_b = client.post('/api/v1/workspace', json={'path': str(custom_b), 'expected_location': str(custom_a)}, headers=write_headers)
        assert sw_b.status_code == 200, sw_b.text
        assert client.get('/api/v1/workspace').status_code == 200

        # 4. Reset back to default DockForge user-data workspace via DELETE /workspace.
        rst = client.delete('/api/v1/workspace', headers=write_headers)
        assert rst.status_code == 200, rst.text
        assert rst.json()['location'] == str(default_ws)
        assert rst.json()['configuration_persisted'] is False
        assert not cfg_file.exists()

        listed = client.get('/api/v1/projects')
        assert listed.status_code == 200, listed.text
        assert pid_default in _extract_ids(listed.json())

        # Switch back to custom folder A before simulating a full server restart.
        sw_a2 = client.post('/api/v1/workspace', json={'path': str(custom_a)}, headers=write_headers)
        assert sw_a2.status_code == 200, sw_a2.text

    # 5. Simulate fresh server restart with saved workspace.json -> login still works, no 503.
    with TestClient(app, base_url='http://127.0.0.1') as client2:
        login = client2.post('/api/v1/auth/login', json={'user_id': 'researcher1', 'password': 'DockForge!2026'})
        assert login.status_code == 200, login.text

        st_restart = client2.get('/api/v1/workspace')
        assert st_restart.status_code == 200, st_restart.text
        assert st_restart.json()['location'] == str(custom_a)
        assert st_restart.json()['configuration_persisted'] is True

        listed2 = client2.get('/api/v1/projects')
        assert listed2.status_code == 200, listed2.text
        assert pid_a in _extract_ids(listed2.json())
