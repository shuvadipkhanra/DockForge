"""Tests for Multi-Protein x Multi-Ligand Matrix Docking endpoints."""
from fastapi.testclient import TestClient

from backend.engine.screening import ScreeningStore
from backend.main import app

BASE = 'http://127.0.0.1:8505'
HEADERS = {'Content-Type': 'application/json', 'X-Studio-Request': 'review-project'}


def test_matrix_create_poll_and_export_csv(tmp_path):
    store = ScreeningStore(tmp_path / 'screening.sqlite3')
    app.state.screening_store = store
    with TestClient(app, base_url=BASE) as client:
        r = client.post(
            '/api/v1/screening/matrix',
            headers=HEADERS,
            json={
                'project_id': '11111111-1111-4111-8111-111111111111',
                'name': 'Kinase Selectivity',
                'engine': 'gnina',
                'receptors': [
                    {'id': 'r1', 'name': 'CDK2_prepared.pdb'},
                    {'id': 'r2', 'name': 'CDK9_prepared.pdb'},
                ],
                'ligands': [
                    {'id': 'l1', 'name': 'cmpd_a.sdf'},
                    {'id': 'l2', 'name': 'cmpd_b.sdf'},
                ],
            },
        )
        assert r.status_code == 201, r.text
        data = r.json()
        mid = data['matrix_id']
        assert data['counts']['total'] == 4

        r_get = client.get(f'/api/v1/screening/matrix/{mid}')
        assert r_get.status_code == 200
        assert len(r_get.json()['selectivity']) == 2

        r_csv = client.get(f'/api/v1/screening/matrix/{mid}/export.csv')
        assert r_csv.status_code == 200
        assert 'CDK2_prepared.pdb' in r_csv.text
        assert 'Delta Selectivity' in r_csv.text
