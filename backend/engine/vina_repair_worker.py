"""Standalone RDKit worker to restore bond orders, formal charges, and 3D hydrogens
on AutoDock Vina poses converted from PDBQT, using the original input ligand as template.

Executed via GNINA_STUDIO_PROLIF_PYTHON -E -B <this_script> <template_path> <raw_sdf> <out_sdf>.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def _unlock_raw_pose(mol):
    """Clear V2000 explicit-valence locks (NoImplicit) and stray radicals from Open Babel PDBQT->SDF."""
    from rdkit import Chem

    m = Chem.Mol(mol)
    for atom in m.GetAtoms():
        if atom.GetNoImplicit() or atom.GetNumRadicalElectrons() > 0:
            atom.SetNoImplicit(False)
            atom.SetNumRadicalElectrons(0)
            if not atom.GetIsAromatic():
                atom.SetNumExplicitHs(0)
    m.UpdatePropertyCache(strict=False)
    return m


def _try_sanitize_mol(mol):
    from rdkit import Chem

    if mol is None:
        return None
    m = Chem.Mol(mol)
    try:
        Chem.SanitizeMol(m)
        return m
    except Exception:
        return None


def _mol_from_obabel_sdf(src_path: Path, in_fmt: str):
    from rdkit import Chem

    ob = shutil.which('obabel')
    if not ob:
        return None
    with tempfile.NamedTemporaryFile(suffix='.sdf', delete=True) as tmp:
        res = subprocess.run(
            [ob, f'-i{in_fmt}', str(src_path), '-osdf', '-O', tmp.name],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if res.returncode != 0:
            return None
        suppl = Chem.SDMolSupplier(tmp.name, sanitize=True, removeHs=True)
        for cand in suppl:
            if cand is not None:
                return cand
    return None


def _load_template(path: Path):
    """Load a cleanly kekulizable heavy-atom template; return None if template itself is invalid."""
    from rdkit import Chem

    ext = path.suffix.lower()
    mol = None

    if ext == '.mol2':
        mol = Chem.MolFromMol2File(str(path), sanitize=True, removeHs=True)
        if mol is None:
            mol = _mol_from_obabel_sdf(path, 'mol2')
    elif ext in ('.sdf', '.mol'):
        suppl = Chem.SDMolSupplier(str(path), sanitize=True, removeHs=True)
        for cand in suppl:
            if cand is not None:
                mol = cand
                break
        if mol is None:
            mol = _mol_from_obabel_sdf(path, 'sdf' if ext == '.sdf' else 'mol')
    elif ext == '.pdb':
        mol = Chem.MolFromPDBFile(str(path), sanitize=True, removeHs=True)
        if mol is None:
            mol = _mol_from_obabel_sdf(path, 'pdb')

    if mol is None:
        return None
    return Chem.RemoveHs(mol)


def repair_poses(template_path: Path, raw_sdf: Path, out_sdf: Path) -> int:
    from rdkit import Chem
    from rdkit.Chem import AllChem

    template = _load_template(template_path) if (str(template_path) and template_path.is_file()) else None
    suppl = Chem.SDMolSupplier(str(raw_sdf), sanitize=False, removeHs=True)
    writer = Chem.SDWriter(str(out_sdf))
    count = 0
    try:
        for idx, pose in enumerate(suppl):
            if pose is None:
                continue
            name = pose.GetProp('_Name') if pose.HasProp('_Name') else ''
            props = {k: pose.GetProp(k) for k in pose.GetPropNames()}
            pose_unlocked = _unlock_raw_pose(pose)
            repaired = None

            if template is not None:
                try:
                    cand = AllChem.AssignBondOrdersFromTemplate(template, pose_unlocked)
                    Chem.SanitizeMol(cand)
                    repaired = Chem.AddHs(cand, addCoords=True)
                except Exception as exc:
                    sys.stderr.write(
                        f'vina_repair_worker: pose {idx} template bond-order fallback: {exc}\n'
                    )

            if repaired is None:
                san = _try_sanitize_mol(pose_unlocked)
                target = san if san is not None else pose_unlocked
                try:
                    repaired = Chem.AddHs(target, addCoords=True)
                except Exception:
                    repaired = target

            if name:
                repaired.SetProp('_Name', name)
            for k, v in props.items():
                repaired.SetProp(k, v)
            writer.write(repaired)
            count += 1
    finally:
        writer.close()
    return count


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        sys.stderr.write('Usage: vina_repair_worker.py <template_path> <raw_sdf> <out_sdf>\n')
        return 2
    n = repair_poses(Path(argv[1]), Path(argv[2]), Path(argv[3]))
    return 0 if n > 0 else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
