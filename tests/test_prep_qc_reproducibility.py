"""Offline-first scientific reproducibility & regression tests for ligand prep and QC.

Mocks only the network boundary (urllib.request.urlopen) with frozen official RCSB CCD
payloads so RDKit, AssignBondOrdersFromTemplate, OpenBabel pH 7.4, and qc_worker all
execute for real with zero network dependency.

Run the optional live RCSB schema check before releases with:
    DOCKFORGE_LIVE_NETWORK_TESTS=1 pytest -v tests/test_prep_qc_reproducibility.py
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

try:
    import pytest
except ModuleNotFoundError:  # Fallback when executed directly inside dockforge-sci Python
    import types

    class _Mark:
        @staticmethod
        def parametrize(*args, **kwargs):
            def _deco(fn):
                return fn
            return _deco

        @staticmethod
        def skipif(*args, **kwargs):
            def _deco(fn):
                return fn
            return _deco

    def _fixture(fn=None, **kwargs):
        return fn

    def _importorskip(modname):
        return __import__(modname)

    pytest = types.SimpleNamespace(mark=_Mark(), fixture=_fixture, importorskip=_importorskip)

rdkit = pytest.importorskip("rdkit")
from rdkit import Chem
from rdkit.Chem import AllChem, rdMolAlign

from backend.prep_worker import _fetch_rcsb_ccd_smiles, prepare_ligand
from backend.qc_worker import _check_stereochemistry, _compute_ligand_strain

FROZEN_CCD_SMILES: dict[str, str] = {
    "W32": "FC(F)(F)c4cc(Oc1ccc(cc1Cl)Nc3ncnc2c3C=C(C(=O)NCCS(=O)(=O)C)CCN2)ccc4",
    "AQ4": "n2c1c(cc(OCCOC)c(OCCOC)c1)c(nc2)Nc3cc(C#C)ccc3",
    "STI": "O=C(Nc3ccc(c(Nc2nc(c1cccnc1)ccn2)c3)C)c4ccc(cc4)CN5CCN(CC5)C",
    "IRE": "Fc1ccc(cc1Cl)Nc1ncnc2cc(OC)c(cc12)OCCCN1CCOCC1"
}


class _FakeUrlResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _make_pdb_with_resname(smi: str, resname: str, seed: int = 42) -> str:
    mol = Chem.AddHs(Chem.MolFromSmiles(smi))
    params = AllChem.ETKDGv3()
    params.randomSeed = seed
    assert AllChem.EmbedMolecule(mol, params) == 0
    AllChem.MMFFOptimizeMolecule(mol, mmffVariant="MMFF94s", maxIters=250)
    return Chem.MolToPDBBlock(Chem.RemoveHs(mol)).replace("UNL", f"{resname:<3}")


def _bond_counts(mol) -> dict[str, int]:
    counts: dict[str, int] = {}
    for b in mol.GetBonds():
        key = str(b.GetBondType())
        counts[key] = counts.get(key, 0) + 1
    return counts


@pytest.fixture
def offline_ccd(monkeypatch, tmp_path):
    """Isolate disk cache to tmp_path and serve frozen official CCD JSON offline."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))

    def _fake_urlopen(req, timeout=5):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        code = url.rstrip("/").split("/")[-1].upper()
        if code not in FROZEN_CCD_SMILES:
            raise urllib.error.URLError(f"Unmocked CCD code: {code}")
        body = json.dumps({"rcsb_chem_comp_descriptor": {"smilesstereo": FROZEN_CCD_SMILES[code]}}).encode("utf-8")
        return _FakeUrlResponse(body)

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    return tmp_path


def test_w32_prep_3x_deterministic_repeatability(offline_ccd):
    """Repeated PDB -> prepared SDF runs must yield identical SMILES, H-count, bond orders, and 3D coords."""
    pdb_text = _make_pdb_with_resname(FROZEN_CCD_SMILES["W32"], "W32")
    runs = []
    for _ in range(3):
        out = prepare_ligand({
            "ligand_data": pdb_text,
            "ligand_ext": "pdb",
            "ph": 7.4,
            "desalt": True,
            "standardize": True,
            "protonate": True,
            "minimize": True,
        })
        mol = Chem.MolFromMolBlock(out["prepared_sdf"], sanitize=True, removeHs=False)
        assert mol is not None
        runs.append((
            mol,
            Chem.MolToSmiles(Chem.RemoveHs(mol), isomericSmiles=True, canonical=True),
            sum(1 for a in mol.GetAtoms() if a.GetAtomicNum() == 1),
            _bond_counts(mol),
        ))

    for idx in (1, 2):
        assert runs[idx][1] == runs[0][1], f"SMILES drift on run {idx + 1}"
        assert runs[idx][2] == runs[0][2], f"H-count drift on run {idx + 1}"
        assert runs[idx][3] == runs[0][3], f"Bond-order drift on run {idx + 1}"
        rmsd = rdMolAlign.GetBestRMS(Chem.RemoveHs(runs[0][0]), Chem.RemoveHs(runs[idx][0]))
        assert rmsd < 1e-3, f"3D coordinate drift on run {idx + 1}: {rmsd:.4f} A"


def test_flattened_all_single_bond_sdf_recovery(offline_ccd):
    """A 3D SDF with planar all-single-bond rings must auto-repair bond orders before pH protonation."""
    ref = Chem.AddHs(Chem.MolFromSmiles(FROZEN_CCD_SMILES["AQ4"]))
    params = AllChem.ETKDGv3()
    params.randomSeed = 42
    assert AllChem.EmbedMolecule(ref, params) == 0
    AllChem.MMFFOptimizeMolecule(ref, mmffVariant="MMFF94s", maxIters=250)

    rw = Chem.RWMol(Chem.RemoveHs(ref))
    for b in rw.GetBonds():
        b.SetBondType(Chem.BondType.SINGLE)
        b.SetIsAromatic(False)
    for a in rw.GetAtoms():
        a.SetIsAromatic(False)
    corrupt_sdf = Chem.MolToMolBlock(rw.GetMol()) + "\n$$$$\n"

    out = prepare_ligand({
        "ligand_data": corrupt_sdf,
        "ligand_ext": "sdf",
        "ph": 7.4,
        "protonate": True,
    })
    assert "repaired_3d_bond_orders" in (out.get("steps") or [])
    mol = Chem.MolFromMolBlock(out["prepared_sdf"], sanitize=True, removeHs=False)
    assert mol is not None
    bonds = _bond_counts(mol)
    assert "AROMATIC" in bonds
    charged_arom_n = [a.GetIdx() for a in mol.GetAtoms() if a.GetAtomicNum() == 7 and a.GetIsAromatic() and a.GetFormalCharge() != 0]
    assert not charged_arom_n, f"Spurious charged aromatic nitrogens: {charged_arom_n}"


def test_qc_stereochemistry_and_strain_determinism(offline_ccd):
    """Untemplated PDB reference vs prepared SDF must preserve chirality and return deterministic low strain."""
    pdb_text = _make_pdb_with_resname(FROZEN_CCD_SMILES["W32"], "W32")
    out = prepare_ligand({
        "ligand_data": pdb_text,
        "ligand_ext": "pdb",
        "ph": 7.4,
        "protonate": True,
        "minimize": True,
    })
    prep_mol = Chem.MolFromMolBlock(out["prepared_sdf"], sanitize=True, removeHs=False)
    raw_pdb_mol = Chem.MolFromPDBBlock(pdb_text, sanitize=False, removeHs=True)

    st1 = _check_stereochemistry(prep_mol, raw_pdb_mol)
    st2 = _check_stereochemistry(prep_mol, raw_pdb_mol)
    assert st1 == st2
    assert st1["chirality_preserved"] is True

    e1 = _compute_ligand_strain(prep_mol)
    e2 = _compute_ligand_strain(prep_mol)
    assert e1 is not None and e1 == e2
    assert e1["strain_kcal"] <= 5.0


@pytest.mark.parametrize("code", ["W32", "AQ4", "STI", "IRE"])
def test_multiligand_ccd_generalization(offline_ccd, code):
    """Tier-0 CCD templating must preserve aromaticity and neutral aromatic N across diverse kinase inhibitors."""
    pdb_text = _make_pdb_with_resname(FROZEN_CCD_SMILES[code], code)
    out = prepare_ligand({
        "ligand_data": pdb_text,
        "ligand_ext": "pdb",
        "ph": 7.4,
        "protonate": True,
        "minimize": True,
    })
    mol = Chem.MolFromMolBlock(out["prepared_sdf"], sanitize=True, removeHs=False)
    assert mol is not None
    bonds = _bond_counts(mol)
    assert "AROMATIC" in bonds, f"{code} lost aromaticity: {bonds}"
    charged_arom_n = [a.GetIdx() for a in mol.GetAtoms() if a.GetAtomicNum() == 7 and a.GetIsAromatic() and a.GetFormalCharge() != 0]
    assert not charged_arom_n, f"{code} has spurious charged aromatic N: {charged_arom_n}"


@pytest.mark.skipif(
    os.environ.get("DOCKFORGE_LIVE_NETWORK_TESTS") != "1",
    reason="Opt-in live RCSB CCD schema check (set DOCKFORGE_LIVE_NETWORK_TESTS=1)",
)
def test_rcsb_ccd_live_schema(monkeypatch, tmp_path):
    """Verify live RCSB REST API still returns a valid parseable SMILES for W32."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    smi = _fetch_rcsb_ccd_smiles("W32")
    assert smi and Chem.MolFromSmiles(smi) is not None
