# DockForge — Developed by Shuvadip Khanra (ORCID: 0009-0007-7782-2909)
"""End-to-end tests for multi-user auth, recovery codes, and workspace isolation."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from uuid import uuid4
from fastapi.testclient import TestClient

from backend.main import app


def _make_project(name: str) -> dict:
    return {
        'id': str(uuid4()),
        'name': name,
        'mode': 'Docking project',
        'notes': '',
        'config': {},
        'configNotes': '',
        'smiles': '',
        'library': [],
        'rankMetric': 'CNNscore',
        'ligMode': 'files',
        'files': [],
        'rows': [],
        'demo': False,
        'updated': 1,
    }


def test_multiuser_auth_and_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(tmp_path))
    monkeypatch.setenv('DOCKFORGE_AUTH_ENABLED', '1')

    with TestClient(app, base_url='http://127.0.0.1') as client_a, TestClient(app, base_url='http://127.0.0.1') as client_b:
        # 1. Unauthenticated API call is blocked
        r = client_a.get('/api/v1/projects')
        assert r.status_code == 401

        # 2. Register User A (first user becomes admin)
        reg_a = client_a.post('/api/v1/auth/register', json={
            'user_id': 'shuvadip',
            'password': 'StrongPassword!1',
            'display_name': 'Shuvadip Khanra',
        })
        assert reg_a.status_code == 201
        data_a = reg_a.json()
        assert data_a['user']['role'] == 'admin'
        codes_a = data_a['recovery_codes']
        assert len(codes_a) == 6
        assert (tmp_path / 'users' / 'shuvadip').is_dir()

        # 3. User A saves a project
        proj_a = _make_project('Shuvadip Kinase Run')
        save_a = client_a.put(
            f"/api/v1/projects/{proj_a['id']}",
            json=proj_a,
            headers={'x-studio-request': 'review-project'},
        )
        assert save_a.status_code in (200, 201)
        assert (tmp_path / 'users' / 'shuvadip' / 'projects.sqlite3').is_file()

        # 4. Register User B -> isolated workspace, cannot see User A's project
        reg_b = client_b.post('/api/v1/auth/register', json={
            'user_id': 'researcher2',
            'password': 'AnotherPassword!2',
            'display_name': 'Researcher Two',
        })
        assert reg_b.status_code == 201
        assert reg_b.json()['user']['role'] == 'user'
        list_b = client_b.get('/api/v1/projects')
        assert list_b.status_code == 200
        body_b = list_b.json()
        items_b = body_b.get('projects', []) if isinstance(body_b, dict) else body_b
        assert items_b == []
        get_a_as_b = client_b.get(f"/api/v1/projects/{proj_a['id']}")
        assert get_a_as_b.status_code == 404

        # 5. User A logs out -> cookie revoked immediately
        assert client_a.post('/api/v1/auth/logout').status_code == 200
        assert client_a.get('/api/v1/projects').status_code == 401

        # 6. User A recovers password using one-time recovery code
        rec = client_a.post('/api/v1/auth/recover', json={
            'user_id': 'shuvadip',
            'recovery_code': codes_a[0],
            'new_password': 'RecoveredPassword!9',
        })
        assert rec.status_code == 200
        assert rec.json()['user']['remaining_recovery_codes'] == 5

        # 7. User A still sees their own project after recovery login
        list_a = client_a.get('/api/v1/projects')
        assert list_a.status_code == 200
        body_a = list_a.json()
        items_a = body_a.get('projects', []) if isinstance(body_a, dict) else body_a
        ids_a = [item['id'] for item in items_a]
        assert proj_a['id'] in ids_a
