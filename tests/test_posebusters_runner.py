from __future__ import annotations

import io
import pytest
from fastapi.testclient import TestClient

pytest.importorskip("rdkit")
from rdkit import Chem
from rdkit.Chem import AllChem

from backend.api.posebusters_runner import evaluate_sdf_poses
from backend.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000")
HDR = {"X-Studio-Request": "review-project"}


def _make_clean_benzene_sdf(
    name: str = "BENZ",
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    affinity: float = -8.5,
    cnn_score: float = 0.88,
    rmsd: float = 1.1,
) -> str:
    mol = Chem.AddHs(Chem.MolFromSmiles("c1ccccc1"))
    AllChem.EmbedMolecule(mol, randomSeed=42)
    AllChem.MMFFOptimizeMolecule(mol)
    conf = mol.GetConformer()
    p0 = conf.GetAtomPosition(0)
    ox, oy, oz = offset
    for i in range(mol.GetNumAtoms()):
        pt = conf.GetAtomPosition(i)
        conf.SetAtomPosition(i, (pt.x - p0.x + ox, pt.y - p0.y + oy, pt.z - p0.z + oz))
    mol.SetProp("_Name", name)
    mol.SetProp("minimizedAffinity", str(affinity))
    mol.SetProp("CNNscore", str(cnn_score))
    mol.SetProp("rmsd", str(rmsd))
    buf = io.StringIO()
    w = Chem.SDWriter(buf)
    w.write(mol)
    w.close()
    return buf.getvalue()


def _make_stretched_bond_sdf() -> str:
    mol = Chem.AddHs(Chem.MolFromSmiles("CC"))
    AllChem.EmbedMolecule(mol, randomSeed=7)
    conf = mol.GetConformer()
    # Stretch C-C bond to 3.5 A (severe bond_lengths violation)
    p0 = conf.GetAtomPosition(0)
    conf.SetAtomPosition(1, (p0.x + 3.5, p0.y, p0.z))
    mol.SetProp("_Name", "BAD_BOND")
    mol.SetProp("minimizedAffinity", "-6.0")
    mol.SetProp("CNNscore", "0.35")
    buf = io.StringIO()
    w = Chem.SDWriter(buf)
    w.write(mol)
    w.close()
    return buf.getvalue()


_RECEPTOR_ATOM_AT_ORIGIN = (
    "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00 20.00           C  \n"
    "ATOM      2  CB  ALA A   1       0.500   0.000   0.000  1.00 20.00           C  \n"
    "END\n"
)


def test_clean_pose_passes_all_posebusters_checks():
    # Place benzene 10 A away from receptor atoms -> zero steric clash
    sdf = _make_clean_benzene_sdf(offset=(10.0, 10.0, 10.0))
    res = evaluate_sdf_poses(sdf, receptor_pdb=_RECEPTOR_ATOM_AT_ORIGIN, receptor_id="8A2D")
    assert res["metrics"]["pb_pass_count"] == 1
    assert res["metrics"]["pb_pass_rate"] == 1.0
    assert res["rows"][0]["pb_overall"] == "PASS"
    assert res["rows"][0]["affinity_kcal_mol"] == pytest.approx(-8.5)
    assert res["rows"][0]["cnn_score"] == pytest.approx(0.88)
    assert "<svg" in res["affinity_vs_cnn_svg"]


def test_stretched_bond_and_protein_clash_fail_appropriately():
    # Pose 1: stretched C-C bond far from receptor
    # Pose 2: clean benzene placed directly on top of receptor atoms at (0,0,0)
    sdf = _make_stretched_bond_sdf() + _make_clean_benzene_sdf(name="CLASH_LIG", offset=(0.0, 0.0, 0.0))
    res = evaluate_sdf_poses(sdf, receptor_pdb=_RECEPTOR_ATOM_AT_ORIGIN, receptor_id="8A2D")
    assert len(res["rows"]) == 2
    assert res["rows"][0]["pb_overall"] == "FAIL"
    assert res["rows"][0]["bond_lengths"] is False
    assert res["rows"][1]["pb_overall"] == "FAIL"
    assert res["rows"][1]["non_covalent_steric_clash"] is False


def test_posebusters_evaluate_api_endpoint():
    sdf = _make_clean_benzene_sdf(offset=(12.0, 12.0, 12.0))
    resp = client.post(
        "/api/v1/analytics/posebusters-evaluate",
        json={
            "sdf_block": sdf,
            "receptor_pdb": _RECEPTOR_ATOM_AT_ORIGIN,
            "receptor_id": "8A2D",
            "engine": "gnina",
        },
        headers=HDR,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["metrics"]["pb_pass_count"] == 1
    assert "pose_id,ligand_id" in data["csv"]
    assert "<svg" in data["affinity_vs_rmsd_svg"]
def test_posebusters_evaluate_returns_503_when_rdkit_unavailable(monkeypatch):
    import backend.api.posebusters_runner as runner_mod

    monkeypatch.setattr(runner_mod, "RDKIT_AVAILABLE", False)
    resp = client.post(
        "/api/v1/analytics/posebusters-evaluate",
        json={
            "sdf_block": "fake\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n",
            "receptor_id": "8A2D",
        },
        headers=HDR,
    )
    assert resp.status_code == 503
