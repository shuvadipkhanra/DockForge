"""Scientific QC tests for AutoDock Vina PDBQT -> SDF chemistry preservation."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import pytest

from backend.engine.vina import REPAIR_WORKER


def _find_rdkit_python() -> Path | None:
    candidates = [
        os.environ.get('GNINA_STUDIO_PROLIF_PYTHON', ''),
        str(Path.home() / 'miniconda3' / 'bin' / 'python'),
    ]
    for raw in candidates:
        if not raw:
            continue
        p = Path(raw)
        if p.is_file() and os.access(p, os.X_OK):
            chk = subprocess.run(
                [str(p), '-E', '-B', '-c', 'import rdkit'],
                capture_output=True, text=True, timeout=15, check=False,
            )
            if chk.returncode == 0:
                return p
    return None


def test_vina_repair_worker_restores_bond_orders_valences_and_hbd(tmp_path):
    rdkit_py = _find_rdkit_python()
    if rdkit_py is None:
        pytest.skip('RDKit Python runtime not available')

    template_sdf = tmp_path / 'template.sdf'
    raw_sdf = tmp_path / 'raw_pdbqt_like.sdf'
    out_sdf = tmp_path / 'repaired.sdf'

    # Build an intact uridine-like template and a stripped single-bond/no-H PDBQT-like pose
    prep_code = f"""
from rdkit import Chem
from rdkit.Chem import AllChem

tpl = Chem.AddHs(Chem.MolFromSmiles('O=c1ccn([C@@H]2O[C@H](CO)[C@@H](O)[C@H]2O)c(=O)[nH]1'))
AllChem.EmbedMolecule(tpl, randomSeed=42)
AllChem.MMFFOptimizeMolecule(tpl)
tpl.SetProp('_Name', '4jx9_test')
w1 = Chem.SDWriter({str(template_sdf)!r})
w1.write(tpl)
w1.close()

# Simulate PDBQT->SDF bond-order loss: strip Hs and flatten all bonds to SINGLE
stripped = Chem.RWMol(Chem.RemoveHs(tpl))
for b in stripped.GetBonds():
    b.SetBondType(Chem.BondType.SINGLE)
    b.SetIsAromatic(False)
for a in stripped.GetAtoms():
    a.SetIsAromatic(False)
    a.SetFormalCharge(0)
    a.SetNumExplicitHs(0)
stripped_mol = stripped.GetMol()
stripped_mol.SetProp('_Name', '4jx9_test')
w2 = Chem.SDWriter({str(raw_sdf)!r})
w2.write(stripped_mol)
w2.close()
"""
    p1 = subprocess.run([str(rdkit_py), '-E', '-B', '-c', prep_code], capture_output=True, text=True, check=False)
    assert p1.returncode == 0, p1.stderr

    # Run the production repair worker
    p2 = subprocess.run(
        [str(rdkit_py), '-E', '-B', str(REPAIR_WORKER), str(template_sdf), str(raw_sdf), str(out_sdf)],
        capture_output=True, text=True, check=False,
    )
    assert p2.returncode == 0, p2.stderr
    assert out_sdf.is_file() and out_sdf.stat().st_size > 0

    # Scientific QC assertions: zero radicals, intact formal charge, exact HBD/HBA, preserved heavy-atom coords
    qc_code = f"""
from rdkit import Chem
from rdkit.Chem import Descriptors, rdMolDescriptors

tpl = Chem.SDMolSupplier({str(template_sdf)!r}, sanitize=True, removeHs=False)[0]
rep = Chem.SDMolSupplier({str(out_sdf)!r}, sanitize=True, removeHs=False)[0]
assert rep is not None, 'Repaired pose failed RDKit sanitization'
assert Descriptors.NumRadicalElectrons(rep) == 0, 'Radical electrons detected!'
assert Chem.GetFormalCharge(rep) == Chem.GetFormalCharge(tpl), 'Formal charge mismatch!'
assert rdMolDescriptors.CalcNumHBD(rep) == rdMolDescriptors.CalcNumHBD(tpl), 'HBD count mismatch!'
assert rdMolDescriptors.CalcNumHBA(rep) == rdMolDescriptors.CalcNumHBA(tpl), 'HBA count mismatch!'
assert rep.GetNumAtoms() == tpl.GetNumAtoms(), 'Explicit hydrogen count mismatch!'

# Heavy-atom coordinate preservation
tpl_noH = Chem.RemoveHs(tpl)
rep_noH = Chem.RemoveHs(rep)
c1, c2 = tpl_noH.GetConformer(), rep_noH.GetConformer()
max_delta = max(
    c1.GetAtomPosition(i).Distance(c2.GetAtomPosition(i))
    for i in range(tpl_noH.GetNumAtoms())
)
assert max_delta < 1e-3, f'Heavy-atom coordinates shifted by {{max_delta:.4f}} A'
print(f'QC PASS: radicals=0, charge=0, HBD={{rdMolDescriptors.CalcNumHBD(rep)}}, HBA={{rdMolDescriptors.CalcNumHBA(rep)}}, max_delta={{max_delta:.6f}} A')
"""
    p3 = subprocess.run([str(rdkit_py), '-E', '-B', '-c', qc_code], capture_output=True, text=True, check=False)
    assert p3.returncode == 0, p3.stderr
    assert 'QC PASS:' in p3.stdout
