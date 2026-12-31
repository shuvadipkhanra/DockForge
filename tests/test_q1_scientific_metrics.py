"""Unit and API tests for Phase 2-4 Q1 scientific metrics.

Covers:
  - backend.engine.validation_metrics.compute_enrichment & POST /api/v1/qc/enrichment
  - backend.api.engine_jobs._parse_sdf_poses (LE, CNNvariance, Heavy Atoms, Rank Gap)
  - backend.qc_worker._compute_ligand_strain (MMFF94) & _compute_buried_sasa (rdFreeSASA)
  - backend.prolif_worker interaction angle_deg & unique_residue_count schema contract
"""
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.api.engine_jobs import _parse_sdf_poses
from backend.engine.validation_metrics import compute_enrichment

BASE = 'http://127.0.0.1:8505'
HEADERS = {'Content-Type': 'application/json', 'X-Studio-Request': 'review-project'}


# ---------------------------------------------------------------------------
# 1. Enrichment & Correlation (validation_metrics.py + /api/v1/qc/enrichment)
# ---------------------------------------------------------------------------

def test_enrichment_binary_perfect_separation():
    pairs = [
        {'name': f'act_{i}', 'score': 0.95 - i * 0.02, 'target': 1} for i in range(5)
    ] + [
        {'name': f'dec_{i}', 'score': 0.30 - i * 0.01, 'target': 0} for i in range(15)
    ]
    res = compute_enrichment(pairs, higher_is_better=True, mode='auto', alpha=20.0, n_boot=100, seed=42)
    assert res['mode'] == 'binary'
    assert res['n_total'] == 20
    assert res['n_actives'] == 5
    assert res['n_decoys'] == 15
    assert res['roc_auc'] == 1.0
    assert res['pr_auc'] == 1.0
    assert res['bedroc'] >= 0.99
    assert res['ef_1pct'] == 4.0
    assert res['ef_5pct'] == 4.0
    assert res['ef_10pct'] == 4.0
    assert isinstance(res['roc_auc_ci95'], list) and len(res['roc_auc_ci95']) == 2
    assert isinstance(res['bedroc_ci95'], list) and len(res['bedroc_ci95']) == 2
    assert len(res['roc_curve']) >= 2
    assert len(res['pr_curve']) >= 2


def test_enrichment_binary_lower_is_better_affinity():
    pairs = [
        {'name': 'a1', 'score': -10.5, 'target': 1},
        {'name': 'a2', 'score': -9.8, 'target': 1},
        {'name': 'a3', 'score': -9.1, 'target': 1},
        {'name': 'd1', 'score': -6.2, 'target': 0},
        {'name': 'd2', 'score': -5.4, 'target': 0},
        {'name': 'd3', 'score': -4.9, 'target': 0},
    ]
    res = compute_enrichment(pairs, higher_is_better=False, mode='binary', n_boot=80, seed=7)
    assert res['roc_auc'] == 1.0
    assert res['bedroc'] >= 0.99


def test_enrichment_continuous_correlation():
    pairs = [
        {'name': f'lig_{i}', 'score': float(i), 'target': float(2.0 * i + 1.0)}
        for i in range(1, 11)
    ]
    res = compute_enrichment(pairs, higher_is_better=True, mode='auto', n_boot=80, seed=42)
    assert res['mode'] == 'continuous'
    assert res['n_total'] == 10
    assert res['pearson_r'] == pytest.approx(1.0, abs=1e-4)
    assert res['r_squared'] == pytest.approx(1.0, abs=1e-4)
    assert res['spearman_rho'] == pytest.approx(1.0, abs=1e-4)
    assert len(res['points']) == 10


def test_enrichment_api_endpoint_and_guards():
    payload = {
        'higher_is_better': True,
        'mode': 'auto',
        'alpha': 20.0,
        'pairs': [
            {'name': 'a1', 'score': 0.91, 'target': 1},
            {'name': 'a2', 'score': 0.85, 'target': 1},
            {'name': 'd1', 'score': 0.30, 'target': 0},
            {'name': 'd2', 'score': 0.20, 'target': 0},
            {'name': 'd3', 'score': 0.10, 'target': 0},
        ],
    }
    with TestClient(app, base_url=BASE) as client:
        # Missing X-Studio-Request header -> 403
        r_forbid = client.post('/api/v1/qc/enrichment', json=payload)
        assert r_forbid.status_code == 403

        # Valid binary request -> 200
        r_ok = client.post('/api/v1/qc/enrichment', headers=HEADERS, json=payload)
        assert r_ok.status_code == 200
        data = r_ok.json()
        assert data['mode'] == 'binary'
        assert data['roc_auc'] == 1.0

        # Fewer than 3 pairs -> 422
        r_short = client.post(
            '/api/v1/qc/enrichment',
            headers=HEADERS,
            json={'pairs': [{'name': 'a', 'score': 0.9, 'target': 1}, {'name': 'b', 'score': 0.2, 'target': 0}]},
        )
        assert r_short.status_code == 422

        # Binary mode with only actives (no decoys) -> 422
        r_single = client.post(
            '/api/v1/qc/enrichment',
            headers=HEADERS,
            json={
                'mode': 'binary',
                'pairs': [
                    {'name': 'a1', 'score': 0.9, 'target': 1},
                    {'name': 'a2', 'score': 0.8, 'target': 1},
                    {'name': 'a3', 'score': 0.7, 'target': 1},
                ],
            },
        )
        assert r_single.status_code == 422


# ---------------------------------------------------------------------------
# 2. SDF Pose Parsing: LE, CNNvariance, Heavy Atoms, Rank Gap
# ---------------------------------------------------------------------------

def _make_v2000_block(name: str, affinity: float, cnn_score: float, cnn_aff: float, cnn_var: float) -> str:
    # Ethanol heavy-atom skeleton (3 heavy atoms: C, C, O + 1 H)
    return (
        f"{name}\n"
        "  DockForgeTest\n"
        "\n"
        "  4  3  0  0  0  0  0  0  0  0999 V2000\n"
        "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    1.5400    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    2.1000    1.2500    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    3.0500    1.2500    0.0000 H   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "  1  2  1  0\n"
        "  2  3  1  0\n"
        "  3  4  1  0\n"
        "M  END\n"
        f"> <minimizedAffinity>\n{affinity}\n\n"
        f"> <CNNscore>\n{cnn_score}\n\n"
        f"> <CNNaffinity>\n{cnn_aff}\n\n"
        f"> <CNNvariance>\n{cnn_var}\n\n"
        "$$$$\n"
    )


def test_parse_sdf_poses_le_cnnvariance_and_rank_gap():
    # Pose 1: best Vina (-9.0, rank 1), worst CNN (0.40, rank 3) -> Rank Gap = 2
    # Pose 2: mid  Vina (-7.5, rank 2), mid   CNN (0.70, rank 2) -> Rank Gap = 0
    # Pose 3: worst Vina (-6.0, rank 3), best CNN (0.95, rank 1) -> Rank Gap = 2
    sdf = (
        _make_v2000_block('PoseA', -9.0, 0.40, 6.1, 0.012)
        + _make_v2000_block('PoseB', -7.5, 0.70, 7.2, 0.025)
        + _make_v2000_block('PoseC', -6.0, 0.95, 8.4, 0.008)
    )
    rows = _parse_sdf_poses(sdf, output_filename='bench_out.sdf')
    assert len(rows) == 3

    assert rows[0]['Heavy Atoms'] == '3'
    assert rows[0]['LE (kcal/mol/HA)'] == '3.000'
    assert rows[0]['CNNvariance'] == '0.012'
    assert rows[0]['Rank Gap'] == '2'

    assert rows[1]['LE (kcal/mol/HA)'] == '2.500'
    assert rows[1]['Rank Gap'] == '0'

    assert rows[2]['LE (kcal/mol/HA)'] == '2.000'
    assert rows[2]['CNNvariance'] == '0.008'
    assert rows[2]['Rank Gap'] == '2'


# ---------------------------------------------------------------------------
# 3. MMFF94 Conformational Strain & rdFreeSASA Buried Surface Area
# ---------------------------------------------------------------------------

def test_mmff94_ligand_strain_relaxed_vs_distorted():
    Chem = pytest.importorskip('rdkit.Chem')
    AllChem = pytest.importorskip('rdkit.Chem.AllChem')
    from backend.qc_worker import _compute_ligand_strain

    mol = Chem.AddHs(Chem.MolFromSmiles('c1ccccc1CC(=O)O'))
    assert AllChem.EmbedMolecule(mol, AllChem.ETKDGv3()) == 0
    AllChem.MMFFOptimizeMolecule(mol, mmffVariant='MMFF94', maxIters=300)

    relaxed = _compute_ligand_strain(mol)
    assert relaxed is not None
    assert relaxed['forcefield'] in ('MMFF94s', 'MMFF94')
    assert relaxed['strain_kcal'] <= 5.0
    assert relaxed['status'] == 'pass'

    # Deliberately stretch one atom by 1.2 A to induce high conformational strain
    distorted_mol = Chem.Mol(mol)
    conf = distorted_mol.GetConformer()
    pos = conf.GetAtomPosition(0)
    conf.SetAtomPosition(0, (pos.x + 1.2, pos.y + 0.8, pos.z))

    strained = _compute_ligand_strain(distorted_mol)
    assert strained is not None
    assert strained['strain_kcal'] > relaxed['strain_kcal']
    assert strained['strain_kcal'] > 5.0
    assert strained['status'] in ('warn', 'fail')


def test_rdfreesasa_buried_sasa():
    Chem = pytest.importorskip('rdkit.Chem')
    AllChem = pytest.importorskip('rdkit.Chem.AllChem')
    pytest.importorskip('rdkit.Chem.rdFreeSASA')
    from backend.qc_worker import _compute_buried_sasa

    mol = Chem.AddHs(Chem.MolFromSmiles('c1ccccc1'))
    assert AllChem.EmbedMolecule(mol, AllChem.ETKDGv3()) == 0
    AllChem.MMFFOptimizeMolecule(mol, mmffVariant='MMFF94', maxIters=200)

    # Surround benzene centroid with 12 receptor pocket carbon atoms ~3.6 A away
    conf = mol.GetConformer()
    xs = [conf.GetAtomPosition(i).x for i in range(mol.GetNumAtoms())]
    ys = [conf.GetAtomPosition(i).y for i in range(mol.GetNumAtoms())]
    zs = [conf.GetAtomPosition(i).z for i in range(mol.GetNumAtoms())]
    cx, cy, cz = sum(xs) / len(xs), sum(ys) / len(ys), sum(zs) / len(zs)

    offsets = [
        (3.6, 0, 0), (-3.6, 0, 0), (0, 3.6, 0), (0, -3.6, 0), (0, 0, 3.6), (0, 0, -3.6),
        (2.8, 2.8, 0), (-2.8, 2.8, 0), (2.8, -2.8, 0), (-2.8, -2.8, 0), (0, 2.8, 2.8), (0, -2.8, -2.8),
    ]
    pdb_lines = []
    for idx, (dx, dy, dz) in enumerate(offsets, start=1):
        x, y, z = cx + dx, cy + dy, cz + dz
        pdb_lines.append(
            f"ATOM  {idx:5d}  CA  ALA A{idx:4d}    {x:8.3f}{y:8.3f}{z:8.3f}  1.00 20.00           C  "
        )
    receptor_pdb = '\n'.join(pdb_lines) + '\n'

    sasa = _compute_buried_sasa(receptor_pdb, mol, cutoff=8.0)
    assert sasa is not None
    assert sasa['pocket_atoms_used'] == len(offsets)
    assert sasa['free_sasa_a2'] > 0
    assert 0.0 < sasa['buried_sasa_a2'] <= sasa['free_sasa_a2']
    assert 0.0 < sasa['buried_pct'] <= 100.0
    assert _compute_buried_sasa('', mol) is None


# ---------------------------------------------------------------------------
# 4. ProLIF Worker Output Contract (angle_deg & unique_residue_count)
# ---------------------------------------------------------------------------

def test_prolif_worker_emits_angle_and_unique_residue_count():
    src = Path('backend/prolif_worker.py').read_text(encoding='utf-8')
    assert "'angle_deg':" in src
    assert "'unique_residue_count':" in src
