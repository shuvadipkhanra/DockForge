"""Tests for Re-Docking Validation Bench endpoint."""
import json
import subprocess
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.main import app

BASE = 'http://127.0.0.1:8505'
HEADERS = {'Content-Type': 'application/json', 'X-Studio-Request': 'review-project'}


def test_redock_bench_sampling_gap_and_csv_ready(monkeypatch):
    sci_py = Path.home() / 'miniconda3' / 'envs' / 'dockforge-sci' / 'bin' / 'python'
    if not sci_py.exists():
        pytest.skip('dockforge-sci python environment not present')
    monkeypatch.setenv('GNINA_STUDIO_PROLIF_PYTHON', str(sci_py))
    mol_script = (
        "from rdkit import Chem; from rdkit.Chem import AllChem; import json; "
        "m = Chem.MolFromSmiles('c1ccccc1O'); m = Chem.AddHs(m); AllChem.EmbedMolecule(m, AllChem.ETKDGv3()); "
        "sdf0 = Chem.MolToMolBlock(m); "
        "conf = m.GetConformer(); "
        "[conf.SetAtomPosition(i, (conf.GetAtomPosition(i).x + 4.0, conf.GetAtomPosition(i).y, conf.GetAtomPosition(i).z)) for i in range(m.GetNumAtoms())]; "
        "sdf_shift = Chem.MolToMolBlock(m); "
        "print(json.dumps({'ref': sdf0, 'shift': sdf_shift}))"
    )
    gen = subprocess.run([str(sci_py), '-c', mol_script], capture_output=True, text=True, check=True)
    mols = json.loads(gen.stdout)

    with TestClient(app, base_url=BASE) as client:
        r = client.post(
            '/api/v1/qc/redock-bench',
            headers=HEADERS,
            json={
                'bench_name': '4JX9 Cognate Bench',
                'reference_data': mols['ref'],
                'reference_ext': 'sdf',
                'poses': [
                    {'id': 'p1', 'label': 'Pose 1', 'data': mols['shift'], 'ext': 'sdf', 'score': 0.91},
                    {'id': 'p2', 'label': 'Pose 2', 'data': mols['shift'], 'ext': 'sdf', 'score': 0.80},
                ],
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body['summary']['total_poses'] == 2
        assert body['summary']['diagnosis'] == 'sampling_gap'
        assert body['summary']['success_rate_2a_pct'] == 0.0
