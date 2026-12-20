"""Tests for Scientific QC endpoints (/api/v1/qc/inputs and /api/v1/qc/pose)."""
import stat
from fastapi.testclient import TestClient

from backend.main import app

BASE = 'http://127.0.0.1:8505'
HEADERS = {'Content-Type': 'application/json', 'X-Studio-Request': 'review-project'}


def test_qc_disabled_by_default(monkeypatch):
    monkeypatch.delenv('GNINA_STUDIO_PROLIF_PYTHON', raising=False)
    with TestClient(app, base_url=BASE) as client:
        r = client.post('/api/v1/qc/inputs', headers=HEADERS, json={'receptor_pdb': 'ATOM ...'})
        assert r.status_code == 503


def test_qc_requires_guard_header():
    with TestClient(app, base_url=BASE) as client:
        r = client.post('/api/v1/qc/inputs', json={'receptor_pdb': 'ATOM ...'})
        assert r.status_code == 403


def test_qc_inputs_and_pose_isolated_subprocess(tmp_path, monkeypatch):
    fake_py = tmp_path / 'fake-qc-python'
    fake_py.write_text(
        '#!/usr/bin/env python3\n'
        'import json, sys\n'
        'req = json.loads(sys.stdin.read())\n'
        'if req.get("mode") == "inputs":\n'
        '    print(json.dumps({"receptor": {"atoms": 10, "waters": 1, "checks": [{"id": "receptor_waters", "status": "warn", "detail": "1 water"}]}}))\n'
        'else:\n'
        '    print(json.dumps({"clashes": {"clash_count": 0, "min_distance": 2.91, "status": "pass"}, "rmsd": {"rmsd_angstrom": 1.12, "method": "symmetry_heavy_atom"}}))\n',
        encoding='utf-8',
    )
    fake_py.chmod(fake_py.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv('GNINA_STUDIO_PROLIF_PYTHON', str(fake_py))

    with TestClient(app, base_url=BASE) as client:
        r1 = client.post('/api/v1/qc/inputs', headers=HEADERS, json={'receptor_pdb': 'ATOM      1  CA  ALA A   1       0.0   0.0   0.0'})
        assert r1.status_code == 200
        assert r1.json()['receptor']['waters'] == 1

        r2 = client.post('/api/v1/qc/pose', headers=HEADERS, json={
            'receptor_pdb': 'ATOM      1  CA  ALA A   1       0.0   0.0   0.0',
            'pose_data': 'dummy', 'pose_ext': 'sdf',
            'reference_data': 'dummy', 'reference_ext': 'mol2',
        })
        assert r2.status_code == 200
        data = r2.json()
        assert data['clashes']['clash_count'] == 0
        assert data['rmsd']['rmsd_angstrom'] == 1.12


def test_qc_worker_descriptors_and_pains():
    import json
    import subprocess
    import sys
    from pathlib import Path
    import pytest

    worker = Path(__file__).resolve().parent.parent / 'backend' / 'qc_worker.py'
    # Try RDKit via current python or GNINA_STUDIO_PROLIF_PYTHON
    import os
    py = os.environ.get('GNINA_STUDIO_PROLIF_PYTHON') or sys.executable
    chk = subprocess.run([py, '-c', 'import rdkit'], capture_output=True, text=True)
    if chk.returncode != 0:
        pytest.skip('RDKit not installed in test python')

    # Generate clean molecule (aspirin) and PAINS molecule (rhodanine-ene) SDF blocks via RDKit
    gen = subprocess.run(
        [py, '-c', (
            'import json; from rdkit import Chem; '
            'm1=Chem.MolFromSmiles("CC(=O)Oc1ccccc1C(=O)O"); '
            'm2=Chem.MolFromSmiles("O=C1NC(=S)SC1=Cc1ccccc1"); '
            'print(json.dumps({"clean": Chem.MolToMolBlock(m1), "pains": Chem.MolToMolBlock(m2)}))'
        )],
        capture_output=True, text=True, check=True,
    )
    mols = json.loads(gen.stdout)
    payload = {
        'mode': 'descriptors',
        'ligands': [
            {'id': 'clean1', 'data': mols['clean'], 'ext': 'sdf'},
            {'id': 'pains1', 'data': mols['pains'], 'ext': 'sdf'},
        ],
    }
    res = subprocess.run([py, str(worker)], input=json.dumps(payload), capture_output=True, text=True, check=True)
    out = json.loads(res.stdout)['results']
    c = out['clean1']
    assert c['ok'] is True
    assert 179.0 < c['mw'] < 181.0
    assert c['heavy_atoms'] == 13
    assert c['ro5_violations'] == 0
    assert c['pains_count'] == 0
    assert 0.0 < c['qed'] <= 1.0

    p = out['pains1']
    assert p['ok'] is True
    assert p['pains_count'] >= 1
    assert len(p['pains_alerts']) >= 1


def test_qc_rmsd_batch_validation_and_scoring_gap(monkeypatch):
    from pathlib import Path
    sci_py = Path.home() / 'miniconda3' / 'envs' / 'dockforge-sci' / 'bin' / 'python'
    if not sci_py.exists():
        pytest.skip('dockforge-sci python environment not present')
    monkeypatch.setenv('GNINA_STUDIO_PROLIF_PYTHON', str(sci_py))

    # Build a small 3D benzene SDF and a translated copy (+3.5 A on X)
    import subprocess, json
    mol_script = (
        "from rdkit import Chem; from rdkit.Chem import AllChem; import json; "
        "m = Chem.MolFromSmiles('c1ccccc1O'); m = Chem.AddHs(m); AllChem.EmbedMolecule(m, AllChem.ETKDGv3()); "
        "sdf0 = Chem.MolToMolBlock(m); "
        "conf = m.GetConformer(); "
        "[conf.SetAtomPosition(i, (conf.GetAtomPosition(i).x + 3.5, conf.GetAtomPosition(i).y, conf.GetAtomPosition(i).z)) for i in range(m.GetNumAtoms())]; "
        "sdf_shift = Chem.MolToMolBlock(m); "
        "print(json.dumps({'ref': sdf0, 'shift': sdf_shift}))"
    )
    gen = subprocess.run([str(sci_py), '-c', mol_script], capture_output=True, text=True, check=True)
    mols = json.loads(gen.stdout)

    client = TestClient(app)
    headers = {'X-Studio-Request': 'review-project'}

    # Missing reference -> 422
    r_bad = client.post('/api/v1/qc/rmsd-batch', headers=headers, json={'poses': [{'id': '0', 'data': mols['ref'], 'ext': 'sdf'}]})
    assert r_bad.status_code == 422

    # Pose 0 shifted 3.5 A, Pose 1 exact 0.0 A -> scoring_gap
    r = client.post(
        '/api/v1/qc/rmsd-batch',
        headers=headers,
        json={
            'reference_data': mols['ref'],
            'reference_ext': 'sdf',
            'poses': [
                {'id': '0', 'data': mols['shift'], 'ext': 'sdf'},
                {'id': '1', 'data': mols['ref'], 'ext': 'sdf'},
            ],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['results']['0']['rmsd_angstrom'] == pytest.approx(3.5, abs=0.05)
    assert body['results']['1']['rmsd_angstrom'] == pytest.approx(0.0, abs=0.01)
    assert body['summary']['total_evaluated'] == 2
    assert body['summary']['top1_rmsd'] == pytest.approx(3.5, abs=0.05)
    assert body['summary']['best_rmsd'] == pytest.approx(0.0, abs=0.01)
    assert body['summary']['best_pose_id'] == '1'
    assert body['summary']['pass_2a_count'] == 1
    assert body['summary']['diagnosis'] == 'scoring_gap'
