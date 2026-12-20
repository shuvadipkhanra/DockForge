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


def test_phase1_unbiased_conformer_and_physics_checks():
    import json
    import subprocess
    from pathlib import Path
    import pytest

    sci_py = Path.home() / 'miniconda3' / 'envs' / 'dockforge-sci' / 'bin' / 'python'
    if not sci_py.exists():
        pytest.skip('dockforge-sci python environment not present')

    # Build a chiral test molecule (L-alanine) and its mirror image (D-alanine) via dockforge-sci
    prep = subprocess.run(
        [
            str(sci_py), '-c',
            (
                "import json\n"
                "from rdkit import Chem\n"
                "from rdkit.Chem import AllChem\n"
                "m1 = Chem.AddHs(Chem.MolFromSmiles('C[C@H](N)C(=O)O'))\n"
                "AllChem.EmbedMolecule(m1, AllChem.ETKDGv3())\n"
                "m2 = Chem.Mol(m1)\n"
                "conf = m2.GetConformer()\n"
                "for i in range(m2.GetNumAtoms()):\n"
                "    p = conf.GetAtomPosition(i)\n"
                "    conf.SetAtomPosition(i, (-p.x, p.y, p.z))\n"
                "m3 = Chem.Mol(m1)\n"
                "c3 = m3.GetConformer()\n"
                "for i in range(m3.GetNumAtoms()):\n"
                "    p = c3.GetAtomPosition(i)\n"
                "    c3.SetAtomPosition(i, (p.x + 2.2, p.y, p.z))\n"
                "p0 = m1.GetConformer().GetAtomPosition(0)\n"
                "print(json.dumps({'ref': Chem.MolToMolBlock(m1), 'mirror': Chem.MolToMolBlock(m2), 'shifted': Chem.MolToMolBlock(m3), 'x0': p0.x, 'y0': p0.y, 'z0': p0.z}))\n"
            ),
        ],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(prep.stdout)
    worker = Path('backend/qc_worker.py')

    # 1. Unbiased conformer generation
    unb = subprocess.run(
        [str(sci_py), str(worker)],
        input=json.dumps({'mode': 'unbiased_conformer', 'ligand_data': data['ref'], 'ligand_ext': 'sdf', 'seed': 42}),
        capture_output=True, text=True, check=True,
    )
    unb_out = json.loads(unb.stdout)
    assert unb_out['ok'] is True
    assert '$$$$' in unb_out['sdf_data']
    assert unb_out['method'].startswith('etkdgv3_')

    # 2. Steric clash check (place a receptor carbon 1.0 A away from atom 0 -> clash)
    clash_pdb = f"ATOM      1  CA  ALA A   1    {data['x0'] + 1.0:8.3f}{data['y0']:8.3f}{data['z0']:8.3f}  1.00 20.00           C  \n"
    res_clash = subprocess.run(
        [str(sci_py), str(worker)],
        input=json.dumps({
            'mode': 'redock_bench',
            'reference_data': data['ref'],
            'reference_ext': 'sdf',
            'receptor_data': clash_pdb,
            'cutoff_angstrom': 2.0,
            'poses': [{'id': 'p1', 'label': 'Pose 1', 'data': data['ref'], 'ext': 'sdf', 'score': -7.0}],
        }),
        capture_output=True, text=True, check=True,
    )
    clash_out = json.loads(res_clash.stdout)
    assert clash_out['poses'][0]['clash_count'] >= 1
    assert clash_out['poses'][0]['clash_pass'] is False
    assert clash_out['poses'][0]['tier_verdict'] == 'physics_fail'
    assert clash_out['summary']['diagnosis'] == 'physics_fail'

    # 3. Chirality inversion check (mirror image must fail stereochemistry)
    res_stereo = subprocess.run(
        [str(sci_py), str(worker)],
        input=json.dumps({
            'mode': 'redock_bench',
            'reference_data': data['ref'],
            'reference_ext': 'sdf',
            'cutoff_angstrom': 2.5,
            'poses': [
                {'id': 'p_shifted', 'label': 'Shifted 2.2A', 'data': data['shifted'], 'ext': 'sdf', 'score': -6.5},
                {'id': 'p_mirror', 'label': 'Mirror', 'data': data['mirror'], 'ext': 'sdf', 'score': -6.0},
            ],
        }),
        capture_output=True, text=True, check=True,
    )
    st_out = json.loads(res_stereo.stdout)
    assert st_out['poses'][0]['pass_2a'] is False
    assert st_out['poses'][0]['pass_25a'] is True
    assert st_out['poses'][0]['tier_verdict'] == 'accepted_pass'
    assert st_out['poses'][0]['chirality_preserved'] is True
    assert st_out['poses'][1]['chirality_preserved'] is False
