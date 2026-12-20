"""Tests for Protein & Ligand Preparation endpoints."""
from pathlib import Path
import os
import pytest
from fastapi.testclient import TestClient

from backend.main import app

SCI_PY = Path.home() / 'miniconda3' / 'envs' / 'dockforge-sci' / 'bin' / 'python'
HEADERS = {'X-Studio-Request': 'review-project'}

SAMPLE_PDB = """\
ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00 20.00           N
ATOM      2  CA AALA A   1       1.458   0.000   0.000  0.70 20.00           C
ATOM      3  CA BALA A   1       1.500   0.100   0.000  0.30 20.00           C
ATOM      4  C   ALA A   1       2.009   1.420   0.000  1.00 20.00           C
ATOM      5  O   ALA A   1       1.251   2.390   0.000  1.00 20.00           O
ATOM      6  CB  ALA A   1       1.986  -0.760  -1.220  1.00 20.00           C
TER
HETATM    7  MG   MG A 101      10.000  10.000  10.000  1.00 20.00          MG
HETATM    8  O   HOH A 201      15.000  15.000  15.000  1.00 20.00           O
HETATM    9  S   SO4 A 301      18.000  18.000  18.000  1.00 20.00           S
END
"""


@pytest.fixture
def prep_env(monkeypatch):
    if not SCI_PY.exists():
        pytest.skip('dockforge-sci environment not installed')
    monkeypatch.setenv('GNINA_STUDIO_PROLIF_PYTHON', str(SCI_PY))
    return TestClient(app, base_url='http://127.0.0.1:8505')


def test_prep_status(prep_env):
    r = prep_env.get('/api/v1/prep/status')
    assert r.status_code == 200
    body = r.json()
    assert body['enabled'] is True
    assert body['capabilities']['rdkit'] is True
    assert body['capabilities']['pdbfixer'] is True


def test_prep_receptor_cleans_and_protonates(prep_env):
    r = prep_env.post('/api/v1/prep/receptor', headers=HEADERS, json={
        'receptor_pdb': SAMPLE_PDB,
        'ph': 7.4,
        'remove_water': True,
        'remove_heterogens': True,
        'keep_metals_cofactors': True,
        'fix_missing_atoms': True,
        'add_hydrogens': True,
    })
    assert r.status_code == 200, r.text
    body = r.json()
    stats = body['stats']
    assert stats['altlocs_resolved'] == 1
    assert stats['waters_removed'] == 1
    assert stats['buffer_hetatms_removed'] == 1
    assert stats['cofactors_kept'] == 1
    assert stats['hydrogens_after'] > 0
    assert 'HOH' not in body['prepared_pdb']
    assert 'SO4' not in body['prepared_pdb']
    assert 'MG' in body['prepared_pdb']


def test_prep_ligand_desalt_ionize_3d(prep_env):
    # Sodium benzoate SMILES: should strip [Na+], ionize carboxylate at pH 7.4 (charge -1), embed 3D
    r = prep_env.post('/api/v1/prep/ligand', headers=HEADERS, json={
        'ligand_data': 'O=C([O-])c1ccccc1.[Na+] benzoate_na\n',
        'ligand_ext': 'smi',
        'ph': 7.4,
        'desalt': True,
        'standardize': True,
        'protonate': True,
        'generate_3d': True,
        'minimize': True,
    })
    assert r.status_code == 200, r.text
    body = r.json()
    stats = body['stats']
    assert stats['molecules_prepared'] == 1
    assert stats['salts_removed'] == 1
    assert stats['embedded_3d'] == 1
    assert stats['hydrogens'] > 0
    assert stats['formal_charges'] == [-1]
    assert '$$$$' in body['prepared_sdf']


def test_prep_batch_multi_protein_and_multi_ligand_live_monitor(prep_env):
    import time
    r = prep_env.post('/api/v1/prep/batch', headers=HEADERS, json={
        'receptors': [
            {'id': 'r1', 'name': 'target_a.pdb', 'data': SAMPLE_PDB},
            {'id': 'r2', 'name': 'target_b.pdb', 'data': SAMPLE_PDB},
        ],
        'ligands': [
            {'id': 'l1', 'name': 'lig_a.smi', 'ext': 'smi', 'data': 'O=C([O-])c1ccccc1.[Na+] benz\n'},
            {'id': 'l2', 'name': 'lig_b.smi', 'ext': 'smi', 'data': 'CCN(CC)CC triethylamine\n'},
        ],
        'receptor_options': {'ph': 7.4, 'remove_water': True, 'add_hydrogens': True},
        'ligand_options': {'ph': 7.4, 'desalt': True, 'protonate': True, 'generate_3d': True},
    })
    assert r.status_code == 200, r.text
    job_id = r.json()['job_id']
    assert r.json()['total'] == 4

    snap = None
    for _ in range(80):
        poll = prep_env.get(f'/api/v1/prep/batch/{job_id}?include_data=true')
        assert poll.status_code == 200
        snap = poll.json()
        if snap['status'] in ('completed', 'failed', 'cancelled'):
            break
        time.sleep(0.25)

    assert snap is not None and snap['status'] == 'completed', snap
    assert snap['succeeded'] == 4 and snap['failed'] == 0
    assert snap['percent'] == 100.0
    assert len(snap['logs']) >= 5
    out_names = [it['out_name'] for it in snap['items']]
    assert out_names == ['target_a_prepared.pdb', 'target_b_prepared.pdb', 'lig_a_prepared.sdf', 'lig_b_prepared.sdf']
    assert all(it['status'] == 'done' and it.get('prepared_data') for it in snap['items'])


def test_prep_batch_unknown_job_404(prep_env):
    r = prep_env.get('/api/v1/prep/batch/nonexistent999')
    assert r.status_code == 404
    c = prep_env.post('/api/v1/prep/batch/nonexistent999/cancel', headers=HEADERS)
    assert c.status_code == 404
