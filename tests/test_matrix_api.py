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


def test_stage0_triage_worker_parses_pymol_mol2():
    import json
    import subprocess
    from pathlib import Path
    import pytest
    from backend.engine.screening import _split_sdf_blocks

    sci_py = Path.home() / 'miniconda3' / 'envs' / 'dockforge-sci' / 'bin' / 'python'
    if not sci_py.exists():
        pytest.skip('dockforge-sci python environment not present')

    mol2_sample = (
        "# created with PyMOL 2.5.0\n"
        "@<TRIPOS>MOLECULE\n"
        "ccl_test\n"
        " 3 2 0 0 0\n"
        "SMALL\n"
        "GASTEIGER\n\n"
        "@<TRIPOS>ATOM\n"
        "      1 C1          0.0000    0.0000    0.0000 C.3     1  LIG        0.0000\n"
        "      2 C2          1.5200    0.0000    0.0000 C.3     1  LIG        0.0000\n"
        "      3 O1          2.0000    1.3000    0.0000 O.3     1  LIG        0.0000\n"
        "@<TRIPOS>BOND\n"
        "     1     1     2    1\n"
        "     2     2     3    1\n"
    )
    blocks = _split_sdf_blocks(mol2_sample)
    assert len(blocks) == 1
    assert blocks[0][0] == 'ccl_test'

    worker = Path('backend/engine/screening_triage_worker.py')
    done = subprocess.run(
        [str(sci_py), str(worker)],
        input=json.dumps({'sdf_blocks': blocks, 'prefilter': {'enabled': True}}),
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(done.stdout)
    lig = out['ligands'][0]
    assert lig['name'] == 'ccl_test'
    assert lig['triage_status'] == 'passed'
    assert '$$$$' in lig['sdf_text']
