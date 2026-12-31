"""Isolated RDKit/ProLIF scientific QC worker for DockForge.
Never imported by the FastAPI process; executed via subprocess only.
"""
from __future__ import annotations
import sys as _df_sys
from pathlib import Path as _df_Path
_df_dir = str(_df_Path(__file__).resolve().parent)
if _df_dir not in _df_sys.path:
    _df_sys.path.insert(0, _df_dir)
from residue_ids import format_canonical_residue

import json
import math
import sys
import tempfile
from pathlib import Path

WATER_RES = {'HOH', 'WAT', 'DOD', 'H2O', 'SOL', 'TIP3', 'TIP'}
VDW_RADII = {
    'H': 1.20, 'C': 1.70, 'N': 1.55, 'O': 1.52, 'F': 1.47,
    'P': 1.80, 'S': 1.80, 'CL': 1.75, 'BR': 1.85, 'I': 1.98,
    'MG': 1.73, 'ZN': 1.39, 'FE': 1.40, 'CA': 1.97, 'MN': 1.40,
}


def _elem_from_pdb_line(line: str) -> str:
    el = line[76:78].strip().upper() if len(line) >= 78 else ''
    if el:
        return el
    atom = line[12:16].strip().upper()
    digits = ''.join(ch for ch in atom if ch.isalpha())
    if not digits:
        return 'C'
    if digits.startswith(('CL', 'BR', 'MG', 'ZN', 'FE', 'CA', 'MN', 'NA')):
        return digits[:2]
    return digits[0]


def _check_receptor_pdb(pdb_text: str) -> dict:
    atoms = 0
    hydrogens = 0
    waters = set()
    hetatms = set()
    altlocs = set()
    chains = set()
    for line in pdb_text.splitlines():
        rec = line[:6].strip()
        if rec not in ('ATOM', 'HETATM'):
            continue
        resn = line[17:20].strip().upper()
        chain = (line[21:22].strip() or 'A')
        resi = line[22:26].strip()
        alt = line[16:17].strip()
        el = _elem_from_pdb_line(line)
        if rec == 'ATOM':
            atoms += 1
            chains.add(chain)
            if el == 'H':
                hydrogens += 1
            if alt and alt not in ('A', '1'):
                altlocs.add(f'{resn}{resi}.{chain}')
        else:
            if resn in WATER_RES:
                waters.add(f'{chain}:{resi}')
            else:
                hetatms.add(f'{resn}({chain}:{resi})')

    checks = []
    if atoms == 0:
        checks.append({'id': 'receptor_atoms', 'label': 'Receptor atoms', 'status': 'fail',
                       'detail': 'No ATOM records found in receptor PDB.'})
    else:
        checks.append({'id': 'receptor_atoms', 'label': 'Receptor structure', 'status': 'pass',
                       'detail': f'{atoms} protein atoms across {len(chains)} chain(s).'})
    if waters:
        checks.append({'id': 'receptor_waters', 'label': 'Crystallographic waters', 'status': 'warn',
                       'detail': f'{len(waters)} water molecule(s) present (consider removing unless structurally conserved).'})
    else:
        checks.append({'id': 'receptor_waters', 'label': 'Crystallographic waters', 'status': 'pass',
                       'detail': 'No water molecules present.'})
    if hetatms:
        sample = ', '.join(sorted(hetatms)[:4]) + ('...' if len(hetatms) > 4 else '')
        checks.append({'id': 'receptor_hetatm', 'label': 'HETATM / co-ligands', 'status': 'warn',
                       'detail': f'{len(hetatms)} non-water HETATM group(s): {sample}'})
    else:
        checks.append({'id': 'receptor_hetatm', 'label': 'HETATM / co-ligands', 'status': 'pass',
                       'detail': 'No stray HETATM ligands or ions.'})
    if altlocs:
        checks.append({'id': 'receptor_altloc', 'label': 'Alternate conformations', 'status': 'warn',
                       'detail': f'{len(altlocs)} residue(s) have alternate conformations (altloc).'})
    if atoms > 0 and hydrogens == 0:
        checks.append({'id': 'receptor_h', 'label': 'Polar hydrogens', 'status': 'warn',
                       'detail': 'No hydrogens detected (GNINA adds implicit/polar H, but explicit H is recommended for ProLIF).'})
    elif atoms > 0:
        checks.append({'id': 'receptor_h', 'label': 'Polar hydrogens', 'status': 'pass',
                       'detail': f'{hydrogens} hydrogen atom(s) present.'})
    return {
        'atoms': atoms, 'chains': sorted(chains), 'waters': len(waters),
        'hetatms': len(hetatms), 'altlocs': len(altlocs), 'hydrogens': hydrogens,
        'checks': checks,
    }


def _load_rdkit_mol(text: str, ext: str, meta: dict | None = None):
    from rdkit import Chem
    ext = (ext or '').lower().lstrip('.')
    mol = None
    relaxed = False
    if ext in ('sdf', 'sd', 'mol'):
        _norm = text.replace('\r\n', '\n').replace('\r', '\n')
        _lines = _norm.split('\n')
        for _i, _ln in enumerate(_lines[:4]):
            if _ln.rstrip().endswith(('V2000', 'V3000')):
                if _i < 3:
                    _lines = [''] * (3 - _i) + _lines
                    text = '\n'.join(_lines)
                break
        suppl = Chem.SDMolSupplier()
        suppl.SetData(text, removeHs=False, sanitize=True)
        for m in suppl:
            if m is not None:
                mol = m
                break
        if mol is None:
            mol = Chem.MolFromMolBlock(text, removeHs=False, sanitize=True)
        if mol is None:
            mol = Chem.MolFromMolBlock(text, removeHs=False, sanitize=False)
            if mol is not None:
                relaxed = True
    elif ext == 'mol2':
        mol = Chem.MolFromMol2Block(text, removeHs=False, sanitize=True, cleanupSubstructures=True)
        if mol is None:
            mol = Chem.MolFromMol2Block(text, removeHs=False, sanitize=True, cleanupSubstructures=False)
        if mol is None:
            # Fallback 1: MDAnalysis -> RDKit converter (handles Tripos/Sybyl MOL2 quirks)
            try:
                import MDAnalysis as mda
                with tempfile.TemporaryDirectory(prefix='gnina-qc-mol2-') as tmp:
                    fp = Path(tmp) / 'lig.mol2'
                    fp.write_text(text, encoding='utf-8')
                    u = mda.Universe(str(fp))
                    mol = u.atoms.convert_to('RDKIT')
                    if mol is not None:
                        relaxed = True
            except Exception:
                mol = None
        if mol is None:
            # Fallback 2: relaxed sanitization (skip Kekulize/valence strictness)
            mol = Chem.MolFromMol2Block(text, removeHs=False, sanitize=False, cleanupSubstructures=False)
            if mol is not None:
                try:
                    ops = Chem.SanitizeFlags.SANITIZE_ALL ^ Chem.SanitizeFlags.SANITIZE_KEKULIZE ^ Chem.SanitizeFlags.SANITIZE_PROPERTIES
                    Chem.SanitizeMol(mol, sanitizeOps=ops)
                except Exception:
                    pass
                relaxed = True
    elif ext == 'pdb':
        mol = Chem.MolFromPDBBlock(text, removeHs=False, sanitize=True)
        if mol is None:
            mol = Chem.MolFromPDBBlock(text, removeHs=False, sanitize=False)
            if mol is not None:
                relaxed = True
    else:
        mol = Chem.MolFromMolBlock(text, removeHs=False, sanitize=True) or Chem.MolFromMol2Block(text, removeHs=False, sanitize=True)
    if mol is not None and relaxed:
        try:
            mol.UpdatePropertyCache(strict=False)
            Chem.FastFindRings(mol)
        except Exception:
            pass
    if meta is not None:
        meta['relaxed'] = relaxed
    return mol


def _check_ligand(lig_text: str, ext: str) -> dict:
    from rdkit import Chem
    from rdkit.Chem import Descriptors
    checks = []
    meta = {'relaxed': False}
    mol = _load_rdkit_mol(lig_text, ext, meta)
    if mol is None:
        checks.append({'id': 'lig_parse', 'label': 'Ligand sanitization', 'status': 'fail',
                       'detail': 'RDKit could not parse or sanitize the ligand (check valence/format).'})
        return {'valid': False, 'checks': checks}
    if meta.get('relaxed'):
        checks.append({'id': 'lig_parse', 'label': 'Ligand sanitization', 'status': 'warn',
                       'detail': 'Parsed with relaxed MOL2/PDB sanitization (verify Tripos bond orders/protonation).'})

    frags = Chem.GetMolFrags(mol)
    if len(frags) > 1:
        checks.append({'id': 'lig_frags', 'label': 'Disconnected fragments', 'status': 'warn',
                       'detail': f'{len(frags)} disconnected components detected (possible salt or counterion).'})
    else:
        checks.append({'id': 'lig_frags', 'label': 'Single component', 'status': 'pass',
                       'detail': 'Single connected molecule (no salts/counterions).'})

    has_conf = mol.GetNumConformers() > 0
    is_3d = False
    if has_conf:
        conf = mol.GetConformer()
        zs = [conf.GetAtomPosition(i).z for i in range(mol.GetNumAtoms())]
        is_3d = (max(zs) - min(zs)) > 1e-3 if zs else False
    if not has_conf or not is_3d:
        checks.append({'id': 'lig_3d', 'label': '3D coordinates', 'status': 'warn',
                       'detail': 'Coordinates appear flat (2D) or missing; verify 3D conformer before docking.'})
    else:
        checks.append({'id': 'lig_3d', 'label': '3D coordinates', 'status': 'pass',
                       'detail': 'Valid 3D coordinates detected.'})

    n_h = sum(1 for a in mol.GetAtoms() if a.GetAtomicNum() == 1)
    if n_h == 0:
        checks.append({'id': 'lig_h', 'label': 'Explicit hydrogens', 'status': 'warn',
                       'detail': 'No explicit hydrogens detected; check protonation state at target pH.'})
    else:
        checks.append({'id': 'lig_h', 'label': 'Explicit hydrogens', 'status': 'pass',
                       'detail': f'{n_h} explicit hydrogen(s) present.'})

    heavy = mol.GetNumHeavyAtoms()
    try:
        mw = round(float(Descriptors.MolWt(mol)), 2)
    except Exception:
        mw = None
    return {'valid': True, 'heavy_atoms': heavy, 'hydrogens': n_h, 'mw': mw, 'checks': checks}


def _compute_clashes(receptor_pdb: str, pose_mol) -> dict:
    if pose_mol is None or pose_mol.GetNumConformers() == 0:
        return {'clash_count': 0, 'min_distance': None, 'worst_pair': None, 'status': 'warn'}
    conf = pose_mol.GetConformer()
    lig_atoms = []
    min_x = min_y = min_z = float('inf')
    max_x = max_y = max_z = float('-inf')
    for i, a in enumerate(pose_mol.GetAtoms()):
        if a.GetAtomicNum() <= 1:
            continue
        pos = conf.GetAtomPosition(i)
        el = a.GetSymbol().upper()
        r = VDW_RADII.get(el, 1.70)
        lig_atoms.append((pos.x, pos.y, pos.z, r, f'{el}{i+1}'))
        if pos.x < min_x: min_x = pos.x
        if pos.x > max_x: max_x = pos.x
        if pos.y < min_y: min_y = pos.y
        if pos.y > max_y: max_y = pos.y
        if pos.z < min_z: min_z = pos.z
        if pos.z > max_z: max_z = pos.z
    if not lig_atoms:
        return {'clash_count': 0, 'min_distance': None, 'worst_pair': None, 'status': 'warn'}

    pad = 4.5
    clash_count = 0
    min_dist = float('inf')
    worst_pair = None
    worst_residue = None
    for line in receptor_pdb.splitlines():
        if not line.startswith('ATOM'):
            continue
        el = _elem_from_pdb_line(line)
        if el == 'H':
            continue
        try:
            rx = float(line[30:38])
            ry = float(line[38:46])
            rz = float(line[46:54])
        except ValueError:
            continue
        if rx < min_x - pad or rx > max_x + pad or ry < min_y - pad or ry > max_y + pad or rz < min_z - pad or rz > max_z + pad:
            continue
        rr = VDW_RADII.get(el, 1.70)
        res_canon = format_canonical_residue(line[21:22].strip() or 'A', line[17:20].strip(), line[22:26].strip(), line[26:27].strip() if len(line) > 26 else '')
        res_lbl = f'{res_canon}:{line[12:16].strip()}'
        for lx, ly, lz, lr, llbl in lig_atoms:
            d = math.sqrt((rx - lx) ** 2 + (ry - ly) ** 2 + (rz - lz) ** 2)
            if d < min_dist:
                min_dist = d
                worst_pair = f'{llbl}–{res_lbl}'
                worst_residue = res_canon
            if d < 0.75 * (rr + lr):
                clash_count += 1

    return {
        'clash_count': clash_count,
        'min_distance': round(min_dist, 2) if min_dist < float('inf') else None,
        'worst_pair': worst_pair,
        'worst_residue': worst_residue,
        'status': 'pass' if clash_count == 0 else ('warn' if clash_count <= 2 else 'fail'),
    }


def _compute_rmsd(pose_mol, ref_mol) -> dict:
    from rdkit import Chem
    from rdkit.Chem import rdMolAlign, rdFMCS
    if pose_mol is None or ref_mol is None:
        return {'rmsd_angstrom': None, 'method': 'unavailable'}
    try:
        p_noh = Chem.RemoveHs(pose_mol, sanitize=False)
        p_noh.UpdatePropertyCache(strict=False)
        Chem.FastFindRings(p_noh)
    except Exception:
        p_noh = pose_mol
    try:
        r_noh = Chem.RemoveHs(ref_mol, sanitize=False)
        r_noh.UpdatePropertyCache(strict=False)
        Chem.FastFindRings(r_noh)
    except Exception:
        r_noh = ref_mol
    if p_noh.GetNumConformers() == 0 or r_noh.GetNumConformers() == 0:
        return {'rmsd_angstrom': None, 'method': 'no_3d'}
    # 1) Direct symmetry-aware CalcRMS (no superposition — true redocking RMSD)
    try:
        if p_noh.GetNumAtoms() == r_noh.GetNumAtoms() and p_noh.HasSubstructMatch(r_noh):
            val = float(rdMolAlign.CalcRMS(p_noh, r_noh))
            return {'rmsd_angstrom': round(val, 3), 'method': 'symmetry_heavy_atom'}
    except Exception:
        pass
    # 2) Symmetry-aware MCS fallback (handles differing atom order and MOL2/SDF bond-order perception)
    try:
        mcs = rdFMCS.FindMCS([p_noh, r_noh], timeout=3)
        if mcs.numAtoms < min(p_noh.GetNumAtoms(), r_noh.GetNumAtoms()):
            mcs_any = rdFMCS.FindMCS(
                [p_noh, r_noh],
                bondCompare=rdFMCS.BondCompare.CompareAny,
                ringMatchesRingOnly=True,
                timeout=3,
            )
            if mcs_any.numAtoms > mcs.numAtoms:
                mcs = mcs_any
        if mcs.numAtoms >= 4:
            patt = Chem.MolFromSmarts(mcs.smartsString)
            p_matches = p_noh.GetSubstructMatches(patt, uniquify=False, maxMatches=256)
            rm = r_noh.GetSubstructMatch(patt)
            if p_matches and rm:
                pc = p_noh.GetConformer()
                rc = r_noh.GetConformer()
                r_pts = [rc.GetAtomPosition(ri) for ri in rm]
                best_sq = None
                for pm in p_matches:
                    if len(pm) != len(rm):
                        continue
                    sq = 0.0
                    for pi, rp in zip(pm, r_pts):
                        dp = pc.GetAtomPosition(pi) - rp
                        sq += dp.x * dp.x + dp.y * dp.y + dp.z * dp.z
                    if best_sq is None or sq < best_sq:
                        best_sq = sq
                if best_sq is not None:
                    val = math.sqrt(best_sq / len(rm))
                    return {'rmsd_angstrom': round(val, 3), 'method': f'mcs_sym_{len(rm)}_atoms'}
    except Exception:
        pass
    # 3) Bond-order-agnostic heavy-atom graph match (handles SYBYL/aromaticity mismatches)
    try:
        def _strip_bonds(m):
            rw = Chem.RWMol(m)
            for b in rw.GetBonds():
                b.SetBondType(Chem.BondType.SINGLE)
                b.SetIsAromatic(False)
            for a in rw.GetAtoms():
                a.SetIsAromatic(False)
            out = rw.GetMol()
            out.UpdatePropertyCache(strict=False)
            return out

        p_plain = _strip_bonds(p_noh)
        r_plain = _strip_bonds(r_noh)
        if p_plain.GetNumAtoms() == r_plain.GetNumAtoms() and p_plain.HasSubstructMatch(r_plain):
            val = float(rdMolAlign.CalcRMS(p_plain, r_plain))
            return {'rmsd_angstrom': round(val, 3), 'method': 'symmetry_heavy_atom_graph'}
    except Exception:
        pass
    return {'rmsd_angstrom': None, 'method': 'mismatch'}


def _compute_ifp_recovery(receptor_pdb: str, pose_mol, ref_mol) -> dict | None:
    try:
        import prolif as plf
        from rdkit import Chem, RDLogger
        RDLogger.DisableLog('rdApp.*')
        worker_dir = str(Path(__file__).resolve().parent)
        if worker_dir not in sys.path:
            sys.path.insert(0, worker_dir)
        from prolif_worker import _load_receptor
    except Exception:
        return None
    if pose_mol is None or ref_mol is None:
        return None

    def _to_plf_lig(mol):
        try:
            mol.UpdatePropertyCache(strict=False)
            Chem.FastFindRings(mol)
        except Exception:
            pass
        try:
            m_h = Chem.AddHs(mol, addCoords=True)
        except Exception:
            m_h = mol
        return plf.Molecule.from_rdkit(m_h)

    try:
        with tempfile.TemporaryDirectory(prefix='gnina-qc-ifp-') as tmp:
            rec_path = Path(tmp) / 'rec.pdb'
            rec_path.write_text(receptor_pdb, encoding='utf-8')
            rec_rd, _offset = _load_receptor(rec_path)
            prot = plf.Molecule.from_rdkit(rec_rd)
            ref_plf = _to_plf_lig(ref_mol)
            pose_plf = _to_plf_lig(pose_mol)
            fp = plf.Fingerprint()
            fp.run_from_iterable([ref_plf, pose_plf], prot, progress=False)
            ref_set = {(str(res), str(itype)) for (_, res), itypes in fp.ifp[0].items() for itype in itypes}
            pose_set = {(str(res), str(itype)) for (_, res), itypes in fp.ifp[1].items() for itype in itypes}
            if not ref_set:
                return {'native_contacts': 0, 'recovered_contacts': 0, 'recovery_pct': None, 'tanimoto': None}
            inter = ref_set & pose_set
            union = ref_set | pose_set
            return {
                'native_contacts': len(ref_set),
                'recovered_contacts': len(inter),
                'recovery_pct': round(100.0 * len(inter) / len(ref_set), 1),
                'tanimoto': round(len(inter) / len(union), 3) if union else 0.0,
            }
    except Exception:
        return None




def _compute_pose_geometry(pose_mol) -> dict | None:
    """PoseBusters-style intramolecular ligand geometry QC (bond lengths, angles, internal clashes, ring flatness)."""
    if pose_mol is None or pose_mol.GetNumConformers() == 0:
        return None
    import numpy as np
    from rdkit import Chem
    from rdkit.Chem import rdDistGeom

    mol = Chem.RemoveHs(Chem.Mol(pose_mol))
    n = mol.GetNumAtoms()
    if n < 2 or mol.GetNumConformers() == 0:
        return None
    conf = mol.GetConformer()
    coords = np.array([[conf.GetAtomPosition(i).x, conf.GetAtomPosition(i).y, conf.GetAtomPosition(i).z] for i in range(n)], dtype=float)
    pt = Chem.GetPeriodicTable()
    cov_r = [float(pt.GetRcovalent(mol.GetAtomWithIdx(i).GetAtomicNum()) or 0.77) for i in range(n)]

    try:
        bm = rdDistGeom.GetMoleculeBoundsMatrix(mol)
    except Exception:
        bm = None

    # 1) Bond length outliers (1-2 pairs)
    bond_outliers = 0
    for b in mol.GetBonds():
        i, j = b.GetBeginAtomIdx(), b.GetEndAtomIdx()
        d = float(np.linalg.norm(coords[i] - coords[j]))
        if bm is not None:
            lo, hi = (i, j) if i < j else (j, i)
            lb, ub = float(bm[hi, lo]), float(bm[lo, hi])
            if d < max(0.5, lb * 0.75) or d > ub * 1.25:
                bond_outliers += 1
        else:
            r_sum = cov_r[i] + cov_r[j]
            if d < 0.70 * r_sum or d > 1.35 * r_sum:
                bond_outliers += 1

    # 2) Bond angle / 1-3 distance outliers
    angle_outliers = 0
    if bm is not None:
        seen_13 = set()
        for atom in mol.GetAtoms():
            nbrs = [nb.GetIdx() for nb in atom.GetNeighbors()]
            for a_idx in range(len(nbrs)):
                for b_idx in range(a_idx + 1, len(nbrs)):
                    i, j = (nbrs[a_idx], nbrs[b_idx]) if nbrs[a_idx] < nbrs[b_idx] else (nbrs[b_idx], nbrs[a_idx])
                    if (i, j) in seen_13:
                        continue
                    seen_13.add((i, j))
                    d = float(np.linalg.norm(coords[i] - coords[j]))
                    lb, ub = float(bm[j, i]), float(bm[i, j])
                    if d < max(0.8, lb * 0.75) or d > ub * 1.25:
                        angle_outliers += 1

    # 3) Internal steric clashes (topological distance >= 4)
    dmat = Chem.GetDistanceMatrix(mol)
    internal_clashes = 0
    for i in range(n):
        for j in range(i + 1, n):
            if dmat[i, j] >= 4:
                d = float(np.linalg.norm(coords[i] - coords[j]))
                if d < 0.70 * (cov_r[i] + cov_r[j]):
                    internal_clashes += 1

    # 4) Aromatic ring planarity (max out-of-plane deviation <= 0.25 A)
    nonplanar_rings = 0
    max_oop = 0.0
    ring_count = 0
    for ring in mol.GetRingInfo().AtomRings():
        if len(ring) in (5, 6) and all(mol.GetAtomWithIdx(idx).GetIsAromatic() for idx in ring):
            ring_count += 1
            pts = coords[list(ring)]
            centered = pts - pts.mean(axis=0)
            _, _, vh = np.linalg.svd(centered, full_matrices=False)
            normal = vh[-1]
            oop = float(np.max(np.abs(centered @ normal)))
            if oop > max_oop:
                max_oop = oop
            if oop > 0.25:
                nonplanar_rings += 1


    # 5) PoseBusters double-bond planarity (non-ring sp2 C=C / C=N substituents <= 0.25 A)
    nonplanar_dbonds = 0
    for bond in mol.GetBonds():
        if bond.GetBondType() != Chem.BondType.DOUBLE or bond.IsInRing():
            continue
        a1, a2 = bond.GetBeginAtom(), bond.GetEndAtom()
        if a1.GetHybridization() != Chem.HybridizationType.SP2 or a2.GetHybridization() != Chem.HybridizationType.SP2:
            continue
        nbrs = [a1.GetIdx(), a2.GetIdx()]
        for a in (a1, a2):
            for nb in a.GetNeighbors():
                if nb.GetIdx() not in nbrs and nb.GetAtomicNum() > 1:
                    nbrs.append(nb.GetIdx())
        if len(nbrs) >= 4:
            pts = coords[nbrs]
            centered = pts - pts.mean(axis=0)
            _, _, vh = np.linalg.svd(centered, full_matrices=False)
            oop = float(np.max(np.abs(centered @ vh[-1])))
            if oop > 0.25:
                nonplanar_dbonds += 1

    # 6) Tetrahedral stereocenter sanity (chiral centers must not collapse flat)
    flat_chiral = 0
    for atom in mol.GetAtoms():
        if atom.GetChiralTag() == Chem.ChiralType.CHI_UNSPECIFIED:
            continue
        heavy_nbrs = [nb.GetIdx() for nb in atom.GetNeighbors() if nb.GetAtomicNum() > 1]
        if len(heavy_nbrs) >= 3:
            c0 = coords[atom.GetIdx()]
            vecs = coords[heavy_nbrs[:3]] - c0
            vol = abs(float(np.linalg.det(vecs)))
            if vol < 0.08:
                flat_chiral += 1

    issues = []
    if bond_outliers:
        issues.append(f'{bond_outliers} bond length outlier(s)')
    if angle_outliers:
        issues.append(f'{angle_outliers} bond angle outlier(s)')
    if internal_clashes:
        issues.append(f'{internal_clashes} internal steric clash(es)')
    if nonplanar_rings:
        issues.append(f'{nonplanar_rings} non-planar aromatic ring(s) (max {max_oop:.2f} A)')
    if nonplanar_dbonds:
        issues.append(f'{nonplanar_dbonds} non-planar double bond(s)')
    if flat_chiral:
        issues.append(f'{flat_chiral} flattened tetrahedral stereocenter(s)')

    checks_passed = (
        int(bond_outliers == 0)
        + int(angle_outliers == 0)
        + int(internal_clashes == 0)
        + int(nonplanar_rings == 0)
        + int(nonplanar_dbonds == 0)
        + int(flat_chiral == 0)
    )
    status = 'pass' if checks_passed == 6 else ('fail' if (bond_outliers > 0 or internal_clashes > 0 or flat_chiral > 0) else 'warn')
    return {
        'status': status,
        'bond_length_outliers': bond_outliers,
        'bond_angle_outliers': angle_outliers,
        'internal_clashes': internal_clashes,
        'nonplanar_rings': nonplanar_rings,
        'nonplanar_double_bonds': nonplanar_dbonds,
        'flattened_chiral_centers': flat_chiral,
        'max_ring_oop_angstrom': round(max_oop, 3) if ring_count > 0 else None,
        'checks_passed': checks_passed,
        'checks_total': 6,
        'issues': issues,
    }

def _compute_ligand_strain(pose_mol) -> dict | None:
    """Q1-grade conformational strain (MMFF94s + 0.15 A tethered heavy-atom relaxation + ETKDGv3 global min).

    Uses MMFF94s (static geometry parameterization) with automatic UFF fallback:
      1. Relaxes hydrogens + removes sub-0.15 A heavy-atom bond-length/angle noise using a
         flat-bottom positional constraint (MMFFAddPositionConstraint / UFFAddPositionConstraint)
         so docking/.mol2 coordinate precision artifacts do not inflate strain to >100 kcal/mol.
      2. Computes unconstrained local minimum (E_local_min) and heavy-atom relaxation RMSD.
      3. Generates a fast ETKDGv3 conformer ensemble (up to 16 conformers) minimized in the
         same force field to estimate global conformational strain (Delta E_global) and the
         PoseBusters energy plausibility ratio (E_bound / mean E_ensemble).
    """
    if pose_mol is None or pose_mol.GetNumConformers() == 0:
        return None
    from rdkit import Chem
    from rdkit.Chem import AllChem, rdMolAlign

    try:
        mol = Chem.AddHs(Chem.Mol(pose_mol), addCoords=True)
        heavy_indices = [a.GetIdx() for a in mol.GetAtoms() if a.GetAtomicNum() > 1]

        ff_name = 'MMFF94s'
        props = AllChem.MMFFGetMoleculeProperties(mol, mmffVariant='MMFF94s')
        if props is None:
            ff_name = 'MMFF94'
            props = AllChem.MMFFGetMoleculeProperties(mol, mmffVariant='MMFF94')
        if props is None:
            ff_name = 'UFF'

        def _build_ff(m, conf_id: int = -1):
            if ff_name in ('MMFF94s', 'MMFF94'):
                pr = AllChem.MMFFGetMoleculeProperties(m, mmffVariant=ff_name)
                if pr is not None:
                    try:
                        pr.SetMMFFDielectricModel(2)
                        pr.SetMMFFDielectricConstant(4.0)
                    except Exception:
                        pass
                return AllChem.MMFFGetMoleculeForceField(m, pr, confId=conf_id) if pr is not None else None
            return AllChem.UFFGetMoleculeForceField(m, confId=conf_id)

        # 1) Tethered bound-pose relaxation: hydrogens free, heavy atoms flat-bottom constrained (0.15 A)
        mol_bound = Chem.Mol(mol)
        ff_tether = _build_ff(mol_bound)
        if ff_tether is None and ff_name != 'UFF':
            ff_name = 'UFF'
            ff_tether = _build_ff(mol_bound)
        if ff_tether is None:
            return None

        for idx in heavy_indices:
            if ff_name in ('MMFF94s', 'MMFF94') and hasattr(ff_tether, 'MMFFAddPositionConstraint'):
                ff_tether.MMFFAddPositionConstraint(idx, 0.15, 100.0)
            elif ff_name == 'UFF' and hasattr(ff_tether, 'UFFAddPositionConstraint'):
                ff_tether.UFFAddPositionConstraint(idx, 0.15, 100.0)
            else:
                ff_tether.AddFixedPoint(idx)
        ff_tether.Minimize(maxIts=400)

        # Evaluate E_bound without restraint energy terms
        ff_bound_eval = _build_ff(mol_bound)
        if ff_bound_eval is None:
            return None
        e_bound = float(ff_bound_eval.CalcEnergy())

        # 2) Unconstrained local minimum (E_local_min)
        mol_opt = Chem.Mol(mol_bound)
        ff_opt = _build_ff(mol_opt)
        if ff_opt is None:
            return None
        ff_opt.Minimize(maxIts=500)
        e_min = float(ff_opt.CalcEnergy())
        local_strain = max(0.0, e_bound - e_min)

        # Heavy-atom relaxation RMSD (tethered bound pose vs unconstrained local min)
        relax_rmsd = None
        try:
            m_b_no_h = Chem.RemoveHs(mol_bound)
            m_o_no_h = Chem.RemoveHs(mol_opt)
            if m_b_no_h.GetNumAtoms() > 0 and m_b_no_h.GetNumAtoms() == m_o_no_h.GetNumAtoms():
                relax_rmsd = round(float(rdMolAlign.GetBestRMS(m_b_no_h, m_o_no_h)), 3)
        except Exception:
            relax_rmsd = None

        # 3) ETKDGv3 conformer ensemble for global minimum & PoseBusters energy ratio
        global_min = e_min
        ensemble_energies: list[float] = [e_min]
        try:
            ens_mol = Chem.Mol(mol)
            ens_mol.RemoveAllConformers()
            params = AllChem.ETKDGv3()
            params.randomSeed = 42
            params.numThreads = 1
            cids = list(AllChem.EmbedMultipleConfs(ens_mol, numConfs=16, params=params))
            for cid in cids:
                ff_c = _build_ff(ens_mol, conf_id=cid)
                if ff_c is None:
                    continue
                ff_c.Minimize(maxIts=300)
                ensemble_energies.append(float(ff_c.CalcEnergy()))
            if ensemble_energies:
                global_min = min(ensemble_energies)
        except Exception:
            global_min = e_min

        global_strain = max(0.0, e_bound - global_min)
        mean_ens = sum(ensemble_energies) / len(ensemble_energies) if ensemble_energies else e_min
        pb_ratio = None
        if abs(mean_ens) > 1e-6 and mean_ens > 0:
            pb_ratio = round(e_bound / mean_ens, 2)

        # Report local strain as primary strain_kcal (standard bound-to-nearest-min metric),
        # alongside global_strain_kcal from the ETKDGv3 ensemble
        st = 'pass' if local_strain <= 5.0 else ('warn' if local_strain <= 10.0 else 'fail')
        return {
            'strain_kcal': round(local_strain, 2),
            'global_strain_kcal': round(global_strain, 2),
            'bound_energy_kcal': round(e_bound, 2),
            'min_energy_kcal': round(e_min, 2),
            'global_min_energy_kcal': round(global_min, 2),
            'ensemble_size': len(ensemble_energies),
            'pb_energy_ratio': pb_ratio,
            'relaxation_rmsd_angstrom': relax_rmsd,
            'h_relaxed': True,
            'tether_angstrom': 0.15,
            'status': st,
            'forcefield': ff_name,
        }
    except Exception:
        return None

def _compute_buried_sasa(receptor_pdb: str, pose_mol, cutoff: float = 8.0) -> dict | None:
    """Buried solvent-accessible surface area via RDKit rdFreeSASA inside an 8 A pocket shell."""
    if not receptor_pdb or not receptor_pdb.strip() or pose_mol is None or pose_mol.GetNumConformers() == 0:
        return None
    import numpy as np
    from rdkit import Chem
    from rdkit.Chem import rdFreeSASA

    try:
        lig = Chem.RemoveHs(Chem.Mol(pose_mol))
        n_lig = lig.GetNumAtoms()
        if n_lig == 0 or lig.GetNumConformers() == 0:
            return None
        lconf = lig.GetConformer()
        lcoords = np.array([[lconf.GetAtomPosition(i).x, lconf.GetAtomPosition(i).y, lconf.GetAtomPosition(i).z] for i in range(n_lig)], dtype=float)
        lo, hi = lcoords.min(axis=0) - cutoff, lcoords.max(axis=0) + cutoff

        lig_radii = list(rdFreeSASA.classifyAtoms(lig))
        sasa_free = float(rdFreeSASA.CalcSASA(lig, lig_radii))
        if sasa_free <= 1e-6:
            return None

        pocket_atoms = []
        for line in receptor_pdb.splitlines():
            if not (line.startswith('ATOM  ') or line.startswith('HETATM')):
                continue
            elem = _elem_from_pdb_line(line)
            if elem == 'H':
                continue
            try:
                x, y, z = float(line[30:38]), float(line[38:46]), float(line[46:54])
            except ValueError:
                continue
            if lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] and lo[2] <= z <= hi[2]:
                pocket_atoms.append((x, y, z, _VDW_RADII.get(elem, 1.70)))
        if not pocket_atoms:
            return None

        rw = Chem.RWMol(lig)
        conf = Chem.Conformer(n_lig + len(pocket_atoms))
        for i in range(n_lig):
            conf.SetAtomPosition(i, lconf.GetAtomPosition(i))
        radii_all = list(lig_radii)
        for idx, (x, y, z, rad) in enumerate(pocket_atoms):
            a_idx = rw.AddAtom(Chem.Atom(6))
            conf.SetAtomPosition(a_idx, (x, y, z))
            radii_all.append(float(rad))
        comp = rw.GetMol()
        comp.RemoveAllConformers()
        comp.AddConformer(conf, assignId=True)
        rdFreeSASA.CalcSASA(comp, radii_all)
        sasa_bound = sum(float(comp.GetAtomWithIdx(i).GetProp('SASA')) for i in range(n_lig))
        buried = max(0.0, sasa_free - sasa_bound)
        pct = round(100.0 * buried / sasa_free, 1)
        return {
            'free_sasa_a2': round(sasa_free, 1),
            'bound_sasa_a2': round(sasa_bound, 1),
            'buried_sasa_a2': round(buried, 1),
            'buried_pct': pct,
            'pocket_atoms_used': len(pocket_atoms),
        }
    except Exception:
        return None


_FILTER_CATALOG_CACHE: dict[str, object] = {}


def _get_filter_catalog(kind: str):
    if kind in _FILTER_CATALOG_CACHE:
        return _FILTER_CATALOG_CACHE[kind]
    try:
        from rdkit.Chem.FilterCatalog import FilterCatalog, FilterCatalogParams

        params = FilterCatalogParams()
        params.AddCatalog(getattr(FilterCatalogParams.FilterCatalogs, kind))
        catalog = FilterCatalog(params)
    except Exception:
        catalog = None
    _FILTER_CATALOG_CACHE[kind] = catalog
    return catalog


def _compute_descriptors(ligand_data: str, ligand_ext: str = 'sdf', affinity_kcal: float | None = None) -> dict:
    from rdkit.Chem import Crippen, Descriptors, Lipinski, QED, rdMolDescriptors

    mol = _load_rdkit_mol(ligand_data, ligand_ext)
    if mol is None:
        return {'ok': False, 'error': 'Could not parse ligand structure'}

    mw = round(float(Descriptors.MolWt(mol)), 2)
    clogp = round(float(Descriptors.MolLogP(mol)), 2)
    tpsa = round(float(Descriptors.TPSA(mol)), 2)
    hbd = int(Lipinski.NumHDonors(mol))
    hba = int(Lipinski.NumHAcceptors(mol))
    rot_bonds = int(Lipinski.NumRotatableBonds(mol))
    heavy_atoms = int(mol.GetNumHeavyAtoms())
    total_atoms = int(mol.GetNumAtoms(onlyExplicit=False))
    qed = round(float(QED.qed(mol)), 3)
    formula = str(rdMolDescriptors.CalcMolFormula(mol))
    fsp3 = round(float(rdMolDescriptors.CalcFractionCSP3(mol)), 3)
    mr = round(float(Crippen.MolMR(mol)), 2)
    aromatic_rings = int(rdMolDescriptors.CalcNumAromaticRings(mol))
    ro5_violations = int(mw > 500.0) + int(clogp > 5.0) + int(hbd > 5) + int(hba > 10)

    # Delaney ESOL aqueous solubility (J. Chem. Inf. Comput. Sci. 2004, 44, 1000-1005)
    arom_atoms = sum(1 for a in mol.GetAtoms() if a.GetIsAromatic())
    ap = (arom_atoms / heavy_atoms) if heavy_atoms > 0 else 0.0
    esol_logs = round(0.16 - 0.63 * clogp - 0.0062 * mw + 0.066 * rot_bonds - 0.74 * ap, 2)
    if esol_logs > 0:
        sol_class = 'Highly soluble'
    elif esol_logs > -2:
        sol_class = 'Very soluble'
    elif esol_logs > -4:
        sol_class = 'Soluble'
    elif esol_logs > -6:
        sol_class = 'Moderately soluble'
    elif esol_logs > -10:
        sol_class = 'Poorly soluble'
    else:
        sol_class = 'Insoluble'

    # Daina & Zoete (2016) BOILED-Egg elliptical boundaries in (TPSA, WLOGP) space
    hia_in = (((tpsa - 71.051) / 71.04) ** 2 + ((clogp - 2.292) / 4.37) ** 2) <= 1.0
    bbb_in = (((tpsa - 38.117) / 41.03) ** 2 + ((clogp - 3.177) / 2.78) ** 2) <= 1.0
    gi_absorption = 'High' if hia_in else 'Low'
    bbb_permeant = bool(bbb_in)

    # P-gp efflux heuristic (rule-of-4: MW > 400, N+O >= 8, HBD >= 2)
    no_count = sum(1 for a in mol.GetAtoms() if a.GetAtomicNum() in (7, 8))
    pgp_risk = 'High' if (mw > 400.0 and no_count >= 8 and hbd >= 2) else ('Moderate' if (mw > 450.0 or tpsa > 90.0) else 'Low')

    # Drug-likeness filters & Abbott Bioavailability Score
    veber_pass = bool(tpsa <= 140.0 and rot_bonds <= 10)
    egan_pass = bool(clogp <= 5.88 and tpsa <= 131.6)
    ghose_pass = bool(160.0 <= mw <= 480.0 and -0.4 <= clogp <= 5.6 and 40.0 <= mr <= 130.0 and 20 <= total_atoms <= 70)
    bioavail_score = 0.55 if ro5_violations <= 1 else 0.17

    pains_alerts: list[str] = []
    brenk_alerts: list[str] = []
    try:
        p_cat = _get_filter_catalog('PAINS')
        if p_cat is not None:
            for entry in p_cat.GetMatches(mol):
                desc = str(entry.GetDescription() or '').strip()
                if desc and desc not in pains_alerts:
                    pains_alerts.append(desc)

        b_cat = _get_filter_catalog('BRENK')
        if b_cat is not None:
            for entry in b_cat.GetMatches(mol):
                desc = str(entry.GetDescription() or '').strip()
                if desc and desc not in brenk_alerts:
                    brenk_alerts.append(desc)
    except Exception:
        pass

    return {
        'ok': True,
        'formula': formula,
        'mw': mw,
        'clogp': clogp,
        'tpsa': tpsa,
        'hbd': hbd,
        'hba': hba,
        'rot_bonds': rot_bonds,
        'heavy_atoms': heavy_atoms,
        'fsp3': fsp3,
        'mr': mr,
        'aromatic_rings': aromatic_rings,
        'esol_logs': esol_logs,
        'solubility_class': sol_class,
        'gi_absorption': gi_absorption,
        'bbb_permeant': bbb_permeant,
        'pgp_risk': pgp_risk,
        'veber_pass': veber_pass,
        'egan_pass': egan_pass,
        'ghose_pass': ghose_pass,
        'bioavail_score': bioavail_score,
        'qed': qed,
        'ro5_violations': ro5_violations,
        'pains_count': len(pains_alerts),
        'pains_alerts': pains_alerts,
        'pains_status': 'alert' if pains_alerts else 'clean',
        'brenk_count': len(brenk_alerts),
        'brenk_alerts': brenk_alerts,
        'le': round((-float(affinity_kcal)) / heavy_atoms, 3) if (affinity_kcal is not None and heavy_atoms > 0) else None,
        'lle': round(((-float(affinity_kcal)) / 1.364) - clogp, 2) if affinity_kcal is not None else None,
    }


_VDW_RADII = {
    'C': 1.70, 'N': 1.55, 'O': 1.52, 'S': 1.80, 'P': 1.80,
    'F': 1.47, 'CL': 1.75, 'BR': 1.85, 'I': 1.98, 'B': 1.92,
    'SI': 2.10, 'SE': 1.90, 'FE': 2.00, 'ZN': 1.39, 'MG': 1.73,
    'CA': 2.31, 'MN': 2.00, 'CU': 1.40, 'CO': 2.00, 'NA': 2.27, 'K': 2.75,
}


def _parse_receptor_heavy_atoms(receptor_data: str) -> list[tuple[float, float, float, float]]:
    """Extract heavy-atom (x, y, z, vdw_radius) tuples from PDB/PDBQT text."""
    atoms: list[tuple[float, float, float, float]] = []
    if not receptor_data or not receptor_data.strip():
        return atoms
    for line in receptor_data.splitlines():
        if not (line.startswith('ATOM  ') or line.startswith('HETATM')):
            continue
        if len(line) < 54:
            continue
        try:
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except ValueError:
            continue
        elem = line[76:78].strip().upper() if len(line) >= 78 else ''
        if not elem:
            atom_name = line[12:16].strip().upper()
            elem = ''.join(ch for ch in atom_name if ch.isalpha())[:2]
            if elem and elem[0] in ('C', 'N', 'O', 'S', 'P', 'H', 'F') and elem not in _VDW_RADII:
                elem = elem[0]
        if elem.startswith('H') or elem == 'D':
            continue
        rvdw = _VDW_RADII.get(elem, 1.70)
        atoms.append((x, y, z, rvdw))
    return atoms


def _check_receptor_clashes(pmol, rec_atoms: list[tuple[float, float, float, float]]) -> dict:
    """Flag ligand-receptor heavy-atom steric clashes where d_ij < 0.75 * (R_i + R_j)."""
    if pmol is None or not rec_atoms:
        return {'clash_count': None, 'min_vdw_ratio': None, 'clash_pass': None}
    if pmol.GetNumConformers() == 0:
        return {'clash_count': None, 'min_vdw_ratio': None, 'clash_pass': None}
    conf = pmol.GetConformer()
    lig_atoms = []
    for atom in pmol.GetAtoms():
        if atom.GetAtomicNum() <= 1:
            continue
        pos = conf.GetAtomPosition(atom.GetIdx())
        sym = atom.GetSymbol().upper()
        rvdw = _VDW_RADII.get(sym, 1.70)
        lig_atoms.append((float(pos.x), float(pos.y), float(pos.z), rvdw))
    if not lig_atoms:
        return {'clash_count': None, 'min_vdw_ratio': None, 'clash_pass': None}

    xs = [a[0] for a in lig_atoms]
    ys = [a[1] for a in lig_atoms]
    zs = [a[2] for a in lig_atoms]
    pad = 4.5
    min_x, max_x = min(xs) - pad, max(xs) + pad
    min_y, max_y = min(ys) - pad, max(ys) + pad
    min_z, max_z = min(zs) - pad, max(zs) + pad

    nearby = [
        ra for ra in rec_atoms
        if min_x <= ra[0] <= max_x and min_y <= ra[1] <= max_y and min_z <= ra[2] <= max_z
    ]
    clash_count = 0
    min_ratio = None
    for lx, ly, lz, lr in lig_atoms:
        for rx, ry, rz, rr in nearby:
            dx = lx - rx
            dy = ly - ry
            dz = lz - rz
            d2 = dx * dx + dy * dy + dz * dz
            if d2 > 20.25:
                continue
            dist = d2 ** 0.5
            ratio = dist / (lr + rr)
            if min_ratio is None or ratio < min_ratio:
                min_ratio = ratio
            if ratio < 0.75:
                clash_count += 1
    return {
        'clash_count': clash_count,
        'min_vdw_ratio': round(float(min_ratio), 3) if min_ratio is not None else None,
        'clash_pass': clash_count == 0,
    }


def _check_stereochemistry(pmol, ref_mol) -> dict:
    """Verify tetrahedral (R/S) chirality and E/Z double-bond stereochemistry match reference."""
    if pmol is None or ref_mol is None:
        return {'chirality_preserved': None, 'ref_chiral_centers': 0, 'pose_chiral_centers': 0}
    from rdkit import Chem

    def _stereo_profile(m):
        mc = Chem.Mol(m)
        try:
            if mc.GetNumConformers() > 0:
                Chem.AssignStereochemistryFrom3D(mc, replaceExistingTags=True)
            Chem.AssignStereochemistry(mc, force=True, cleanIt=True)
        except Exception:
            pass
        no_h = Chem.RemoveHs(mc, sanitize=False)
        centers = Chem.FindMolChiralCenters(no_h, includeUnassigned=False)
        iso_smi = Chem.MolToSmiles(no_h, isomericSmiles=True, canonical=True)
        flat_smi = Chem.MolToSmiles(no_h, isomericSmiles=False, canonical=True)
        return centers, iso_smi, flat_smi

    try:
        from rdkit.Chem import AllChem
        ref_work = ref_mol
        pose_centers, pose_iso, pose_flat = _stereo_profile(pmol)
        ref_centers, ref_iso, ref_flat = _stereo_profile(ref_work)
        if ref_flat != pose_flat:
            try:
                tpl = Chem.RemoveHs(Chem.Mol(pmol))
                tgt = Chem.RemoveHs(Chem.Mol(ref_mol), sanitize=False)
                templated = AllChem.AssignBondOrdersFromTemplate(tpl, tgt)
                if templated is not None:
                    ref_work = templated
                    ref_centers, ref_iso, ref_flat = _stereo_profile(ref_work)
            except Exception:
                pass
        if not ref_centers and '/' not in ref_iso and '\\' not in ref_iso:
            preserved = True
        elif ref_flat == pose_flat:
            preserved = (ref_iso == pose_iso)
        else:
            ref_tags = sorted(tag for _, tag in ref_centers)
            pose_tags = sorted(tag for _, tag in pose_centers)
            preserved = (ref_tags == pose_tags)
        return {
            'chirality_preserved': bool(preserved),
            'ref_chiral_centers': len(ref_centers),
            'pose_chiral_centers': len(pose_centers),
        }
    except Exception:
        return {'chirality_preserved': None, 'ref_chiral_centers': 0, 'pose_chiral_centers': 0}


def _find_obabel_exe() -> str | None:
    import shutil
    from pathlib import Path
    cand = Path(sys.executable).resolve().parent / 'obabel'
    if cand.exists():
        return str(cand)
    return shutil.which('obabel')


def _needs_bond_order_perception(mol, ext: str) -> bool:
    """PDB/PDBQT files omit bond orders; RDKit loads them as all-single-bond graphs that still sanitize."""
    if mol is None or ext not in ('pdb', 'pdbqt') or mol.GetNumBonds() == 0:
        return False
    return not any(b.GetIsAromatic() or b.GetBondTypeAsDouble() > 1.0 for b in mol.GetBonds())


def _load_clean_ref_mol(ref_data: str, ref_ext: str):
    """Load reference ligand; if unkekulized (e.g. SYBYL .mol2 or .pdb), normalize bond orders via obabel while preserving 3D coords."""
    import subprocess
    from rdkit import Chem

    ext = str(ref_ext or 'mol2').lower().lstrip('.')
    mol = _load_rdkit_mol(ref_data, ext)
    if mol is not None and not _needs_bond_order_perception(mol, ext):
        try:
            mc = Chem.Mol(mol)
            Chem.SanitizeMol(mc)
            return mc
        except Exception:
            pass
    obabel = _find_obabel_exe()
    ext = str(ref_ext or 'mol2').lower().lstrip('.')
    if obabel and ext in ('mol2', 'pdb', 'pdbqt', 'sdf', 'mol'):
        try:
            res = subprocess.run(
                [obabel, f'-i{ext}', '-osdf'],
                input=ref_data.encode('utf-8'),
                capture_output=True,
                timeout=15,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                ob_mol = Chem.MolFromMolBlock(res.stdout.decode('utf-8', errors='replace'), sanitize=True, removeHs=False)
                if ob_mol is not None and ob_mol.GetNumConformers() > 0:
                    return ob_mol
        except Exception:
            pass
    return mol


def _normalize_ligand_to_smiles(ligand_data: str, ligand_ext: str) -> tuple[str, str]:
    """Extract a clean, kekulizable canonical isomeric SMILES from SDF/MOL2/PDB/PDBQT."""
    import subprocess
    from rdkit import Chem

    name = 'unbiased_ligand'
    ext = str(ligand_ext or 'sdf').lower().lstrip('.')

    # Tier 1: Direct RDKit load + strict sanitization (skip when PDB/PDBQT lacks bond orders)
    mol = _load_rdkit_mol(ligand_data, ext)
    if mol is not None:
        if mol.HasProp('_Name') and mol.GetProp('_Name').strip():
            name = mol.GetProp('_Name').strip()
        if not _needs_bond_order_perception(mol, ext):
            try:
                mc = Chem.Mol(mol)
                Chem.SanitizeMol(mc)
                if mc.GetNumConformers() > 0:
                    Chem.AssignStereochemistryFrom3D(mc, replaceExistingTags=True)
                smi = Chem.MolToSmiles(Chem.RemoveHs(mc), isomericSmiles=True, canonical=True)
                if Chem.MolFromSmiles(smi) is not None:
                    return smi, name
            except Exception:
                pass

    # Tier 2: OpenBabel SYBYL/MOL2/PDB -> Kekule SDF or canonical SMILES
    obabel = _find_obabel_exe()
    if obabel:
        in_fmt = ext if ext in ('sdf', 'mol', 'mol2', 'pdb', 'pdbqt') else 'sdf'
        try:
            res = subprocess.run(
                [obabel, f'-i{in_fmt}', '-osdf'],
                input=ligand_data.encode('utf-8'),
                capture_output=True,
                timeout=15,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                ob_mol = Chem.MolFromMolBlock(res.stdout.decode('utf-8', errors='replace'), sanitize=True, removeHs=False)
                if ob_mol is not None:
                    if ob_mol.GetNumConformers() > 0:
                        Chem.AssignStereochemistryFrom3D(ob_mol, replaceExistingTags=True)
                    smi = Chem.MolToSmiles(Chem.RemoveHs(ob_mol), isomericSmiles=True, canonical=True)
                    if Chem.MolFromSmiles(smi) is not None:
                        return smi, name
        except Exception:
            pass
        try:
            res = subprocess.run(
                [obabel, f'-i{in_fmt}', '-ocan'],
                input=ligand_data.encode('utf-8'),
                capture_output=True,
                timeout=15,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                first_line = res.stdout.decode('utf-8', errors='replace').strip().splitlines()[0]
                smi = first_line.split()[0].strip()
                if smi and Chem.MolFromSmiles(smi) is not None:
                    return smi, name
        except Exception:
            pass

    # Tier 3: RDKit 3D bond-order perception (rdDetermineBonds)
    if mol is not None:
        try:
            from rdkit.Chem import rdDetermineBonds
            rw = Chem.RWMol(mol)
            for b in list(rw.GetBonds()):
                b.SetBondType(Chem.BondType.SINGLE)
                b.SetIsAromatic(False)
            for a in rw.GetAtoms():
                a.SetIsAromatic(False)
            det = rw.GetMol()
            rdDetermineBonds.DetermineBondOrders(det, charge=0)
            Chem.SanitizeMol(det)
            if det.GetNumConformers() > 0:
                Chem.AssignStereochemistryFrom3D(det, replaceExistingTags=True)
            smi = Chem.MolToSmiles(Chem.RemoveHs(det), isomericSmiles=True, canonical=True)
            if Chem.MolFromSmiles(smi) is not None:
                return smi, name
        except Exception:
            pass

    raise ValueError('Could not kekulize or normalize reference ligand to canonical SMILES; try converting it to SDF first.')


def _generate_unbiased_conformer(ligand_data: str, ligand_ext: str = 'sdf', seed: int = 42) -> dict:
    """Strip 3D crystal coordinates via canonical SMILES and embed a fresh ETKDGv3 + MMFF94 conformer."""
    from rdkit import Chem
    from rdkit.Chem import AllChem

    smi, name = _normalize_ligand_to_smiles(ligand_data, ligand_ext)
    fresh = Chem.MolFromSmiles(smi)
    if fresh is None:
        raise ValueError('Could not rebuild molecule from canonical SMILES')
    mol3d = Chem.AddHs(fresh)
    params = AllChem.ETKDGv3()
    params.randomSeed = int(seed)
    rc = AllChem.EmbedMolecule(mol3d, params)
    if rc != 0:
        params.useRandomCoords = True
        rc = AllChem.EmbedMolecule(mol3d, params)
    if rc != 0:
        raise ValueError('ETKDGv3 3D conformer embedding failed')
    ff_used = 'none'
    try:
        if AllChem.MMFFHasAllMoleculeParams(mol3d):
            AllChem.MMFFOptimizeMolecule(mol3d, maxIters=200)
            ff_used = 'mmff94'
        else:
            AllChem.UFFOptimizeMolecule(mol3d, maxIters=200)
            ff_used = 'uff'
    except Exception:
        ff_used = 'none'
    mol3d.SetProp('_Name', str(name)[:120])
    mol3d.SetProp('Canonical_SMILES', smi)
    sdf_text = Chem.MolToMolBlock(mol3d) + '\n$$$$\n'
    return {
        'ok': True,
        'name': str(name)[:120],
        'smiles': smi,
        'seed': int(seed),
        'method': f'etkdgv3_{ff_used}',
        'sdf_data': sdf_text,
    }



_PB_VDW_RADII = {
    'H': 1.20, 'C': 1.70, 'N': 1.55, 'O': 1.52, 'F': 1.47,
    'P': 1.80, 'S': 1.80, 'CL': 1.75, 'BR': 1.85, 'I': 1.98,
    'B': 1.92, 'SI': 2.10, 'SE': 1.90,
    'MG': 1.73, 'ZN': 1.39, 'FE': 1.52, 'CA': 2.31, 'MN': 1.61, 'CU': 1.40,
}


def _compute_volume_overlap(
    receptor_pdb: str,
    pose_mol,
    vdw_scale: float = 0.8,
    grid_spacing: float = 0.5,
    threshold_pct: float = 7.5,
) -> dict | None:
    """PoseBusters protein-ligand steric volume overlap (scaled vdW radii = 0.8x, pass <= 7.5%)."""
    if pose_mol is None or pose_mol.GetNumConformers() == 0 or not receptor_pdb:
        return None
    conf = pose_mol.GetConformer()
    lig_spheres: list[tuple[float, float, float, float]] = []
    for atom in pose_mol.GetAtoms():
        if atom.GetAtomicNum() <= 1:
            continue
        pt = conf.GetAtomPosition(atom.GetIdx())
        sym = atom.GetSymbol().upper()
        r = _PB_VDW_RADII.get(sym, 1.70) * vdw_scale
        lig_spheres.append((float(pt.x), float(pt.y), float(pt.z), r))
    if not lig_spheres:
        return None

    min_x = min(s[0] - s[3] for s in lig_spheres)
    max_x = max(s[0] + s[3] for s in lig_spheres)
    min_y = min(s[1] - s[3] for s in lig_spheres)
    max_y = max(s[1] + s[3] for s in lig_spheres)
    min_z = min(s[2] - s[3] for s in lig_spheres)
    max_z = max(s[2] + s[3] for s in lig_spheres)

    # Collect nearby receptor heavy atoms within bounding box + max scaled vdW radius
    pad = 2.5
    rec_spheres: list[tuple[float, float, float, float]] = []
    for line in receptor_pdb.splitlines():
        if line[:6].strip() not in ('ATOM', 'HETATM') or len(line) < 54:
            continue
        elem = _elem_from_pdb_line(line)
        if elem == 'H':
            continue
        try:
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except ValueError:
            continue
        if (min_x - pad) <= x <= (max_x + pad) and (min_y - pad) <= y <= (max_y + pad) and (min_z - pad) <= z <= (max_z + pad):
            r = _PB_VDW_RADII.get(elem, 1.70) * vdw_scale
            rec_spheres.append((x, y, z, r))

    import numpy as np
    xs = np.arange(min_x, max_x + grid_spacing * 0.5, grid_spacing, dtype=np.float32)
    ys = np.arange(min_y, max_y + grid_spacing * 0.5, grid_spacing, dtype=np.float32)
    zs = np.arange(min_z, max_z + grid_spacing * 0.5, grid_spacing, dtype=np.float32)
    if xs.size == 0 or ys.size == 0 or zs.size == 0:
        return None
    # Keep grid bounded for very large macrocycles/peptides
    total_pts = int(xs.size) * int(ys.size) * int(zs.size)
    if total_pts > 400_000:
        scale_up = (total_pts / 350_000.0) ** (1.0 / 3.0)
        step = grid_spacing * scale_up
        xs = np.arange(min_x, max_x + step * 0.5, step, dtype=np.float32)
        ys = np.arange(min_y, max_y + step * 0.5, step, dtype=np.float32)
        zs = np.arange(min_z, max_z + step * 0.5, step, dtype=np.float32)

    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing='ij')
    pts = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], axis=1)

    lig_mask = np.zeros(pts.shape[0], dtype=bool)
    for (lx, ly, lz, lr) in lig_spheres:
        d2 = (pts[:, 0] - lx) ** 2 + (pts[:, 1] - ly) ** 2 + (pts[:, 2] - lz) ** 2
        lig_mask |= (d2 <= (lr * lr))

    lig_voxels = int(lig_mask.sum())
    if lig_voxels == 0:
        return None

    if not rec_spheres:
        overlap_pct = 0.0
    else:
        lig_pts = pts[lig_mask]
        ov_mask = np.zeros(lig_pts.shape[0], dtype=bool)
        for (rx, ry, rz, rr) in rec_spheres:
            d2 = (lig_pts[:, 0] - rx) ** 2 + (lig_pts[:, 1] - ry) ** 2 + (lig_pts[:, 2] - rz) ** 2
            ov_mask |= (d2 <= (rr * rr))
        overlap_pct = 100.0 * float(ov_mask.sum()) / float(lig_voxels)

    passed = overlap_pct <= threshold_pct
    return {
        'overlap_pct': round(overlap_pct, 2),
        'threshold_pct': threshold_pct,
        'vdw_scale': vdw_scale,
        'passed': passed,
        'status': 'pass' if passed else 'fail',
    }


def _compute_stereochemistry_preservation(pose_mol, ref_mol) -> dict | None:
    """PoseBusters CIP (R/S) tetrahedral & (E/Z) double-bond stereochemistry preservation."""
    if pose_mol is None or ref_mol is None:
        return None
    from rdkit import Chem

    try:
        p_mol = Chem.RemoveHs(Chem.Mol(pose_mol))
        r_mol = Chem.RemoveHs(Chem.Mol(ref_mol))
        if p_mol.GetNumConformers() > 0:
            Chem.AssignStereochemistryFrom3D(p_mol)
        else:
            Chem.AssignStereochemistry(p_mol, cleanIt=True, force=True)
        if r_mol.GetNumConformers() > 0:
            Chem.AssignStereochemistryFrom3D(r_mol)
        else:
            Chem.AssignStereochemistry(r_mol, cleanIt=True, force=True)
    except Exception:
        return None

    # Require identical heavy-atom graph for meaningful stereo comparison
    if p_mol.GetNumAtoms() != r_mol.GetNumAtoms():
        return {
            'comparable': False,
            'status': 'na',
            'passed': True,
            'chiral_centers_total': 0,
            'chiral_inverted': 0,
            'double_bonds_total': 0,
            'double_bond_flipped': 0,
            'issues': [],
        }

    # Map ref atom index -> pose atom index (ignoring stereo during topology match)
    p_flat = Chem.Mol(p_mol)
    r_flat = Chem.Mol(r_mol)
    Chem.RemoveStereochemistry(p_flat)
    Chem.RemoveStereochemistry(r_flat)
    match = p_flat.GetSubstructMatch(r_flat)
    if not match or len(match) != r_mol.GetNumAtoms():
        return {
            'comparable': False,
            'status': 'na',
            'passed': True,
            'chiral_centers_total': 0,
            'chiral_inverted': 0,
            'double_bonds_total': 0,
            'double_bond_flipped': 0,
            'issues': [],
        }

    r_chiral = dict(Chem.FindMolChiralCenters(r_mol, includeUnassigned=True, useLegacyImplementation=False))
    p_chiral = dict(Chem.FindMolChiralCenters(p_mol, includeUnassigned=True, useLegacyImplementation=False))

    chiral_total = 0
    chiral_inverted = 0
    issues: list[str] = []
    for r_idx, r_cip in r_chiral.items():
        if r_cip not in ('R', 'S'):
            continue
        chiral_total += 1
        p_idx = match[r_idx]
        p_cip = p_chiral.get(p_idx)
        if p_cip != r_cip:
            chiral_inverted += 1
            issues.append(f'Chiral center atom {p_idx + 1} changed ({r_cip} -> {p_cip or "unassigned"})')

    # Double-bond (E/Z) preservation
    ez_tags = {Chem.BondStereo.STEREOE, Chem.BondStereo.STEREOZ, Chem.BondStereo.STEREOCIS, Chem.BondStereo.STEREOTRANS}
    db_total = 0
    db_flipped = 0
    for rb in r_mol.GetBonds():
        if rb.GetBondType() != Chem.BondType.DOUBLE:
            continue
        rs = rb.GetStereo()
        if rs not in ez_tags:
            continue
        db_total += 1
        pa = match[rb.GetBeginAtomIdx()]
        pb_idx = match[rb.GetEndAtomIdx()]
        pb = p_mol.GetBondBetweenAtoms(pa, pb_idx)
        ps = pb.GetStereo() if pb is not None else Chem.BondStereo.STEREONONE
        if ps != rs:
            db_flipped += 1
            issues.append(f'Double bond ({pa + 1}-{pb_idx + 1}) stereo changed ({str(rs)} -> {str(ps)})')

    passed = (chiral_inverted == 0 and db_flipped == 0)
    return {
        'comparable': True,
        'status': 'pass' if passed else 'fail',
        'passed': passed,
        'chiral_centers_total': chiral_total,
        'chiral_inverted': chiral_inverted,
        'double_bonds_total': db_total,
        'double_bond_flipped': db_flipped,
        'issues': issues,
    }



def _slice_pdb_text_for_mols(pdb_text: str, mols: list, radius: float = 10.0) -> str:
    """Fast raw-PDB pocket slice to residues within `radius` A of any heavy atom in `mols`."""
    if not pdb_text or not mols:
        return pdb_text
    lig_pts = []
    for m in mols:
        if m is None or not m.GetNumConformers():
            continue
        conf = m.GetConformer()
        for a in m.GetAtoms():
            if a.GetAtomicNum() > 1:
                pt = conf.GetAtomPosition(a.GetIdx())
                lig_pts.append((float(pt.x), float(pt.y), float(pt.z)))
    if not lig_pts:
        return pdb_text

    res_map = {}
    atom_lines = 0
    for line in pdb_text.splitlines():
        rec = line[:6]
        if rec == 'ATOM  ' or rec == 'HETATM':
            atom_lines += 1
            if len(line) < 54:
                continue
            try:
                x = float(line[30:38])
                y = float(line[38:46])
                z = float(line[46:54])
            except ValueError:
                continue
            key = (line[21:22], line[22:26], line[26:27])
            entry = res_map.get(key)
            if entry is None:
                entry = ([], [])
                res_map[key] = entry
            entry[0].append(line)
            entry[1].append((x, y, z))

    if atom_lines < 600 or not res_map:
        return pdb_text

    min_x = min(q[0] for q in lig_pts) - radius
    max_x = max(q[0] for q in lig_pts) + radius
    min_y = min(q[1] for q in lig_pts) - radius
    max_y = max(q[1] for q in lig_pts) + radius
    min_z = min(q[2] for q in lig_pts) - radius
    max_z = max(q[2] for q in lig_pts) + radius
    r2 = radius * radius

    kept = []
    for lines, coords in res_map.values():
        hit = False
        for x, y, z in coords:
            if x < min_x or x > max_x or y < min_y or y > max_y or z < min_z or z > max_z:
                continue
            for lx, ly, lz in lig_pts:
                dx = x - lx
                dy = y - ly
                dz = z - lz
                if dx * dx + dy * dy + dz * dz <= r2:
                    hit = True
                    break
            if hit:
                break
        if hit:
            kept.extend(lines)

    if not kept:
        return pdb_text
    kept.append('END')
    return '\n'.join(kept) + '\n'


def _main_once() -> int:
    payload = json.loads(sys.stdin.read())
    mode = payload.get('mode')
    if mode == 'unbiased_conformer':
        lig_data = str(payload.get('ligand_data') or '')
        lig_ext = str(payload.get('ligand_ext') or 'sdf')
        seed = int(payload.get('seed') or 42)
        if not lig_data.strip():
            raise ValueError('ligand_data is required')
        print(json.dumps(_generate_unbiased_conformer(lig_data, lig_ext, seed=seed)))
        return 0
    if mode == 'redock_bench':
        ref_data = str(payload.get('reference_data') or '')
        ref_ext = str(payload.get('reference_ext') or 'mol2')
        ref_mol = _load_clean_ref_mol(ref_data, ref_ext) if ref_data.strip() else None
        if ref_mol is None:
            raise ValueError('Could not parse reference crystal ligand')
        poses = payload.get('poses')
        if not isinstance(poses, list) or not poses:
            raise ValueError('poses must be a non-empty list')
        cutoff = float(payload.get('cutoff_angstrom') or 2.0)
        cutoff = max(1.0, min(5.0, cutoff))
        rec_data = str(payload.get('receptor_data') or '')
        rec_atoms = _parse_receptor_heavy_atoms(rec_data) if rec_data.strip() else []
        records = []
        valid = []
        for idx, item in enumerate(poses[:500]):
            if not isinstance(item, dict):
                continue
            pid = str(item.get('id') or f'pose_{idx + 1}').strip()[:120]
            label = str(item.get('label') or pid).strip()[:120]
            pdata = str(item.get('data') or '')
            pext = str(item.get('ext') or 'sdf')
            score = item.get('score')
            rmsd_val = None
            method = 'missing'
            clash_info = {'clash_count': None, 'min_vdw_ratio': None, 'clash_pass': None}
            stereo_info = {'chirality_preserved': None, 'ref_chiral_centers': 0, 'pose_chiral_centers': 0}
            geom_info = None
            strain_info = None
            sasa_info = None
            ifp_info = None
            if pdata.strip():
                try:
                    pmol = _load_rdkit_mol(pdata, pext)
                    res = _compute_rmsd(pmol, ref_mol) if pmol is not None else {'rmsd_angstrom': None, 'method': 'parse_error'}
                    method = str(res.get('method') or 'symmetry_heavy_atom')
                    if isinstance(res.get('rmsd_angstrom'), (int, float)):
                        rmsd_val = round(float(res['rmsd_angstrom']), 3)
                    if pmol is not None:
                        clash_info = _check_receptor_clashes(pmol, rec_atoms)
                        stereo_info = _check_stereochemistry(pmol, ref_mol)
                        if idx == 0:
                            geom_info = _compute_pose_geometry(pmol)
                            strain_info = _compute_ligand_strain(pmol)
                            sasa_info = _compute_buried_sasa(rec_data, pmol)
                            ifp_info = _compute_ifp_recovery(rec_data, pmol, ref_mol) if rec_data.strip() else None
                except Exception:
                    method = 'error'
            physics_pass = (clash_info['clash_pass'] is not False) and (stereo_info['chirality_preserved'] is not False)
            if rmsd_val is None:
                tier_verdict = 'no_data'
            elif rmsd_val <= 2.0 and physics_pass:
                tier_verdict = 'strict_pass'
            elif rmsd_val <= 2.5 and physics_pass:
                tier_verdict = 'accepted_pass'
            elif rmsd_val <= cutoff and not physics_pass:
                tier_verdict = 'physics_fail'
            else:
                tier_verdict = 'fail'
            rec = {
                'id': pid,
                'label': label,
                'rank': idx + 1,
                'score': float(score) if isinstance(score, (int, float)) else None,
                'rmsd_angstrom': rmsd_val,
                'pass_2a': bool(rmsd_val is not None and rmsd_val <= 2.0),
                'pass_25a': bool(rmsd_val is not None and rmsd_val <= 2.5),
                'pass_3a': bool(rmsd_val is not None and rmsd_val <= 3.0),
                'pass_cutoff': bool(rmsd_val is not None and rmsd_val <= cutoff and physics_pass),
                'clash_count': clash_info['clash_count'],
                'min_vdw_ratio': clash_info['min_vdw_ratio'],
                'clash_pass': clash_info['clash_pass'],
                'chirality_preserved': stereo_info['chirality_preserved'],
                'physics_pass': physics_pass,
                'tier_verdict': tier_verdict,
                'method': method,
                'geometry': geom_info,
                'strain_kcal': strain_info['strain_kcal'] if isinstance(strain_info, dict) else None,
                'buried_sasa_a2': sasa_info['buried_sasa_a2'] if isinstance(sasa_info, dict) else None,
                'buried_pct': sasa_info['buried_pct'] if isinstance(sasa_info, dict) else None,
                'plif_recovery_pct': ifp_info.get('recovery_pct') if isinstance(ifp_info, dict) else None,
                'plif_tanimoto': ifp_info.get('tanimoto') if isinstance(ifp_info, dict) else None,
            }
            records.append(rec)
            if rmsd_val is not None:
                valid.append(rec)
        top1 = records[0] if records else None
        best = min(valid, key=lambda r: r['rmsd_angstrom']) if valid else None
        top1_rmsd = top1['rmsd_angstrom'] if top1 else None
        best_rmsd = best['rmsd_angstrom'] if best else None
        n_valid = len(valid)
        sr_2a = round(100.0 * sum(1 for r in valid if r['pass_2a']) / n_valid, 1) if n_valid else None
        sr_25a = round(100.0 * sum(1 for r in valid if r['pass_25a']) / n_valid, 1) if n_valid else None
        sr_3a = round(100.0 * sum(1 for r in valid if r['pass_3a']) / n_valid, 1) if n_valid else None
        if top1_rmsd is None or best_rmsd is None:
            diagnosis = 'no_data'
            recommendation = 'Verify docked pose coordinates and reference ligand atom connectivity.'
        elif top1_rmsd <= cutoff and top1['physics_pass']:
            diagnosis = 'success'
            tier_lbl = 'strict <= 2.0 A' if top1_rmsd <= 2.0 else f'accepted <= {cutoff:.1f} A'
            recommendation = f'Top-1 pose reproduces crystal binding mode ({tier_lbl}) with clean physics.'
        elif top1_rmsd <= cutoff and not top1['physics_pass']:
            diagnosis = 'physics_fail'
            reasons = []
            if top1['clash_pass'] is False:
                reasons.append(f"{top1['clash_count']} steric clash(es)")
            if top1['chirality_preserved'] is False:
                reasons.append('stereochemistry inversion')
            recommendation = f"Top-1 RMSD is {top1_rmsd:.2f} A but failed physical plausibility ({', '.join(reasons)}); inspect pose."
        elif best_rmsd <= cutoff:
            diagnosis = 'scoring_gap'
            recommendation = f"Sampling succeeded ({best['label']} at {best_rmsd:.2f} A), but scoring/CNN ranker missed Top-1; re-score or inspect pose stack."
        else:
            diagnosis = 'sampling_gap'
            recommendation = f"Sampling gap (best {best['label']} is {best_rmsd:.2f} A); increase exhaustiveness, autobox padding, or conformer sampling."
        print(json.dumps({
            'bench_name': str(payload.get('bench_name') or 'Cognate Re-Docking Bench')[:120],
            'summary': {
                'total_poses': len(records),
                'evaluated_poses': n_valid,
                'cutoff_angstrom': round(cutoff, 2),
                'top1_rmsd': top1_rmsd,
                'best_rmsd': best_rmsd,
                'best_pose_id': best['id'] if best else None,
                'best_pose_label': best['label'] if best else None,
                'success_rate_2a_pct': sr_2a,
                'success_rate_25a_pct': sr_25a,
                'success_rate_3a_pct': sr_3a,
                'top1_physics_pass': top1['physics_pass'] if top1 else None,
                'top1_tier_verdict': top1['tier_verdict'] if top1 else 'no_data',
                'clash_checked': bool(rec_atoms),
                'diagnosis': diagnosis,
                'recommendation': recommendation,
            },
            'poses': records,
        }))
        return 0
    if mode == 'rmsd_batch':
        ref_data = str(payload.get('reference_data') or '')
        ref_ext = str(payload.get('reference_ext') or 'mol2')
        ref_mol = _load_clean_ref_mol(ref_data, ref_ext) if ref_data.strip() else None
        if ref_mol is None:
            raise ValueError('Could not parse reference ligand structure')
        poses = payload.get('poses')
        if not isinstance(poses, list):
            print(json.dumps({'results': {}, 'summary': {'total_evaluated': 0, 'diagnosis': 'no_data'}}))
            return 0
        results = {}
        ordered_rmsds = []
        for item in poses[:500]:
            if not isinstance(item, dict):
                continue
            pid = str(item.get('id') or '').strip()
            pdata = str(item.get('data') or '')
            pext = str(item.get('ext') or 'sdf')
            if not pid or not pdata.strip():
                continue
            try:
                pmol = _load_rdkit_mol(pdata, pext)
                res = _compute_rmsd(pmol, ref_mol) if pmol is not None else {'rmsd_angstrom': None, 'method': 'parse_error'}
            except Exception:
                res = {'rmsd_angstrom': None, 'method': 'error'}
            results[pid] = res
            val = res.get('rmsd_angstrom')
            if isinstance(val, (int, float)):
                ordered_rmsds.append((pid, float(val)))
        if ordered_rmsds:
            top1_rmsd = ordered_rmsds[0][1]
            best_pid, best_rmsd = min(ordered_rmsds, key=lambda x: x[1])
            pass_2a = sum(1 for _, v in ordered_rmsds if v <= 2.0)
            if top1_rmsd <= 2.0:
                diag = 'success'
            elif best_rmsd <= 2.0:
                diag = 'scoring_gap'
            else:
                diag = 'sampling_gap'
            summary = {
                'total_evaluated': len(ordered_rmsds),
                'top1_rmsd': round(top1_rmsd, 2),
                'best_rmsd': round(best_rmsd, 2),
                'best_pose_id': best_pid,
                'pass_2a_count': pass_2a,
                'diagnosis': diag,
            }
        else:
            summary = {
                'total_evaluated': 0,
                'top1_rmsd': None,
                'best_rmsd': None,
                'best_pose_id': None,
                'pass_2a_count': 0,
                'diagnosis': 'no_data',
            }
        print(json.dumps({'results': results, 'summary': summary}))
        return 0
    if mode == 'descriptors':
        ligands = payload.get('ligands')
        if not isinstance(ligands, list):
            print(json.dumps({'results': {}}))
            return 0
        results = {}
        for item in ligands[:500]:
            if not isinstance(item, dict):
                continue
            lid = str(item.get('id') or '').strip()
            data = str(item.get('data') or '')
            ext = str(item.get('ext') or 'sdf')
            if not lid or not data.strip():
                continue
            try:
                _aff_raw = item.get('affinity_kcal') if item.get('affinity_kcal') is not None else item.get('affinity', item.get('energy'))
                try:
                    _aff_val = float(_aff_raw) if _aff_raw is not None and str(_aff_raw).strip() != '' else None
                except (TypeError, ValueError):
                    _aff_val = None
                results[lid] = _compute_descriptors(data, ext, affinity_kcal=_aff_val)
            except Exception as exc:
                results[lid] = {'ok': False, 'error': str(exc)}
        print(json.dumps({'results': results}))
        return 0
    if mode == 'inputs':
        out = {}
        rec = payload.get('receptor_pdb')
        if isinstance(rec, str) and rec.strip():
            out['receptor'] = _check_receptor_pdb(rec)
        lig = payload.get('ligand_data')
        if isinstance(lig, str) and lig.strip():
            out['ligand'] = _check_ligand(lig, payload.get('ligand_ext', 'sdf'))
        print(json.dumps(out))
        return 0
    if mode == 'pose':
        rec = str(payload.get('receptor_pdb') or '')
        pose_mol = _load_rdkit_mol(str(payload.get('pose_data') or ''), payload.get('pose_ext', 'sdf'))
        ref_data = payload.get('reference_data')
        ref_mol = _load_clean_ref_mol(str(ref_data), payload.get('reference_ext', 'mol2')) if isinstance(ref_data, str) and ref_data.strip() else None
        inp_data = payload.get('input_ligand_data')
        inp_mol = _load_clean_ref_mol(str(inp_data), payload.get('input_ligand_ext', 'sdf')) if isinstance(inp_data, str) and inp_data.strip() else None
        if rec.strip() and pose_mol is not None:
            rec = _slice_pdb_text_for_mols(rec, [m for m in (pose_mol, ref_mol) if m is not None], radius=10.0)
        def _safe(fn, default=None):
            try:
                return fn()
            except Exception:
                return default
        geom = _safe(lambda: _compute_pose_geometry(pose_mol))
        vol_ov = _safe(lambda: _compute_volume_overlap(rec, pose_mol))
        stereo_ref = inp_mol if inp_mol is not None else ref_mol
        stereo = _safe(lambda: _compute_stereochemistry_preservation(pose_mol, stereo_ref)) if stereo_ref is not None else None

        # Roll volume_overlap and stereochemistry into PoseBusters parity totals (6 -> up to 8 checks)
        if isinstance(geom, dict):
            extra_total = 0
            extra_passed = 0
            extra_issues = list(geom.get('issues') or [])
            hard_fail = geom.get('status') == 'fail'
            if isinstance(vol_ov, dict):
                extra_total += 1
                if vol_ov.get('passed'):
                    extra_passed += 1
                else:
                    hard_fail = True
                    extra_issues.append(f"Protein-ligand vdW volume overlap {vol_ov.get('overlap_pct')}% (> {vol_ov.get('threshold_pct')}%)")
                geom['volume_overlap_pct'] = vol_ov.get('overlap_pct')
            if isinstance(stereo, dict) and stereo.get('comparable'):
                extra_total += 1
                if stereo.get('passed'):
                    extra_passed += 1
                else:
                    hard_fail = True
                    extra_issues.extend(stereo.get('issues') or ['Stereochemistry inversion detected'])
                geom['stereochemistry_preserved'] = bool(stereo.get('passed'))
            if extra_total > 0:
                geom['checks_passed'] = int(geom.get('checks_passed', 0)) + extra_passed
                geom['checks_total'] = int(geom.get('checks_total', 6)) + extra_total
                geom['issues'] = extra_issues
                if hard_fail:
                    geom['status'] = 'fail'
                elif geom['checks_passed'] == geom['checks_total']:
                    geom['status'] = 'pass'
                else:
                    geom['status'] = 'warn'

        out = {
            'clashes': _safe(lambda: _compute_clashes(rec, pose_mol), {'clash_count': 0, 'min_distance': None, 'worst_pair': None, 'status': 'warn'}),
            'rmsd': _safe(lambda: _compute_rmsd(pose_mol, ref_mol)) if ref_mol is not None else None,
            'ifp_recovery': _safe(lambda: _compute_ifp_recovery(rec, pose_mol, ref_mol)) if ref_mol is not None else None,
            'geometry': geom,
            'volume_overlap': vol_ov,
            'stereochemistry': stereo,
            'strain': _safe(lambda: _compute_ligand_strain(pose_mol)),
            'buried_sasa': _safe(lambda: _compute_buried_sasa(rec, pose_mol)),
        }
        print(json.dumps(out))
        return 0
    if mode == 'contacts':
        out = _compute_key_contacts(
            str(payload.get('receptor_pdb') or ''),
            list(payload.get('residues') or []),
            list(payload.get('poses') or []),
            float(payload.get('hb_cutoff') or 3.5),
        )
        print(json.dumps(out))
        return 0
    raise ValueError(f'Unknown QC mode: {mode}')




_AROM_RES_RINGS = {
    'PHE': [('CG', 'CD1', 'CD2', 'CE1', 'CE2', 'CZ')],
    'TYR': [('CG', 'CD1', 'CD2', 'CE1', 'CE2', 'CZ')],
    'TRP': [('CG', 'CD1', 'NE1', 'CE2', 'CD2'), ('CD2', 'CE2', 'CE3', 'CZ3', 'CH2', 'CZ2')],
    'HIS': [('CG', 'ND1', 'CD2', 'CE1', 'NE2')],
}
_REC_ACIDIC = {'ASP': {'OD1', 'OD2'}, 'GLU': {'OE1', 'OE2'}}
_REC_BASIC = {'LYS': {'NZ'}, 'ARG': {'NE', 'NH1', 'NH2'}}
_REC_DONOR = {
    'ASN': {'ND2'}, 'GLN': {'NE2'}, 'LYS': {'NZ'}, 'ARG': {'NE', 'NH1', 'NH2'},
    'TRP': {'NE1'}, 'SER': {'OG'}, 'THR': {'OG1'}, 'TYR': {'OH'}, 'HIS': {'ND1', 'NE2'}, 'CYS': {'SG'},
}
_REC_ACCEPTOR = {
    'ASP': {'OD1', 'OD2'}, 'GLU': {'OE1', 'OE2'}, 'ASN': {'OD1'}, 'GLN': {'OE1'},
    'SER': {'OG'}, 'THR': {'OG1'}, 'TYR': {'OH'}, 'HIS': {'ND1', 'NE2'}, 'MET': {'SD'}, 'CYS': {'SG'},
}
_TYPE_PRIORITY = {'HB': 0, 'SB': 1, 'Pi': 2, 'CatPi': 3, 'Hyd': 4}


def _vec_dist(a, b):
    dx = a[0] - b[0]; dy = a[1] - b[1]; dz = a[2] - b[2]
    return (dx * dx + dy * dy + dz * dz) ** 0.5


def _vec_centroid(pts):
    n = float(len(pts))
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)


def _vec_normal(pts):
    if len(pts) < 3:
        return None
    ax, ay, az = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1], pts[1][2] - pts[0][2]
    bx, by, bz = pts[2][0] - pts[0][0], pts[2][1] - pts[0][1], pts[2][2] - pts[0][2]
    nx = ay * bz - az * by
    ny = az * bx - ax * bz
    nz = ax * by - ay * bx
    norm = (nx * nx + ny * ny + nz * nz) ** 0.5
    if norm < 1e-6:
        return None
    return (nx / norm, ny / norm, nz / norm)


def _plane_angle_deg(n1, n2):
    import math
    if n1 is None or n2 is None:
        return None
    dot = abs(n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2])
    dot = max(0.0, min(1.0, dot))
    return math.degrees(math.acos(dot))


def _parse_residue_specs(raw_specs: list[str]) -> list[dict]:
    import re
    specs = []
    seen = set()
    for raw in raw_specs:
        tok = str(raw or '').strip()
        if not tok:
            continue
        m = re.match(r'^(?:([A-Za-z0-9])\s*[:/]\s*)?([A-Za-z]{3})?\s*[:\-]?\s*(-?\d+)([A-Za-z])?$', tok)
        if not m:
            continue
        chain = (m.group(1) or '').upper()
        resname = (m.group(2) or '').upper()
        resseq = int(m.group(3))
        if not chain and m.group(4):
            chain = m.group(4).upper()
        label = (f'{chain}:' if chain else '') + (resname if resname else '') + str(resseq)
        key = (chain, resname, resseq)
        if key not in seen:
            seen.add(key)
            specs.append({'chain': chain, 'resname': resname, 'resseq': resseq, 'label': label})
    return specs


def _parse_receptor_residues(pdb_text: str, specs: list[dict]) -> list[dict]:
    spec_resseqs = {s['resseq'] for s in specs}
    groups: dict[tuple[str, str, int], dict] = {}
    for line in (pdb_text or '').splitlines():
        if not (line.startswith('ATOM  ') or line.startswith('HETATM')):
            continue
        if len(line) < 54:
            continue
        try:
            resseq = int(line[22:26].strip())
        except ValueError:
            continue
        if resseq not in spec_resseqs:
            continue
        chain = line[21].strip().upper()
        resname = line[17:20].strip().upper()
        atom_name = line[12:16].strip().upper()
        elem = line[76:78].strip().upper() if len(line) >= 78 else ''
        if not elem:
            alpha = ''.join(ch for ch in atom_name if ch.isalpha())
            elem = alpha[:1] if alpha else 'C'
        if elem in ('H', 'D'):
            continue
        try:
            xyz = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
        except ValueError:
            continue
        altloc = line[16].strip()
        if altloc not in ('', 'A', '1'):
            continue
        key = (chain, resname, resseq)
        if key not in groups:
            groups[key] = {'chain': chain, 'resname': resname, 'resseq': resseq, 'atoms': [], 'by_name': {}}
        rec = {'name': atom_name, 'elem': elem, 'xyz': xyz}
        groups[key]['atoms'].append(rec)
        groups[key]['by_name'][atom_name] = rec

    out = []
    for sp in specs:
        matched = [
            g for g in groups.values()
            if g['resseq'] == sp['resseq']
            and (not sp['chain'] or g['chain'] == sp['chain'])
            and (not sp['resname'] or g['resname'] == sp['resname'])
        ]
        for g in matched:
            rings = []
            for r_names in _AROM_RES_RINGS.get(g['resname'], []):
                pts = [g['by_name'][nm]['xyz'] for nm in r_names if nm in g['by_name']]
                if len(pts) >= 5:
                    rings.append({'centroid': _vec_centroid(pts), 'normal': _vec_normal(pts)})
            g['rings'] = rings
            g['spec_label'] = sp['label']
            g['display_label'] = (f"{g['chain']}:" if g['chain'] else '') + f"{g['resname']}{g['resseq']}"
            out.append(g)
    return out


def _extract_ligand_features(data: str, ext: str):
    """Return dict with heavy atoms (chemistry flags) and aromatic rings."""
    atoms = []
    rings = []
    chemistry_known = False
    mol = None
    ext_l = (ext or 'sdf').lower().lstrip('.')

    try:
        from rdkit import Chem
        if ext_l in ('sdf', 'mol'):
            mol = Chem.MolFromMolBlock(data, sanitize=False, removeHs=False)
        elif ext_l == 'mol2':
            mol = Chem.MolFromMol2Block(data, sanitize=False, removeHs=False)
        elif ext_l == 'pdb':
            mol = Chem.MolFromPDBBlock(data, sanitize=False, removeHs=False)
        if mol is not None and mol.GetNumConformers() > 0:
            try:
                Chem.SanitizeMol(mol, catchErrors=True)
            except Exception:
                pass
            try:
                Chem.FastFindRings(mol)
            except Exception:
                pass
            conf = mol.GetConformer(0)
            chemistry_known = True
            for a in mol.GetAtoms():
                sym = a.GetSymbol().upper()
                if sym in ('H', 'D'):
                    continue
                pos = conf.GetAtomPosition(a.GetIdx())
                xyz = (float(pos.x), float(pos.y), float(pos.z))
                fc = int(a.GetFormalCharge())
                try:
                    n_h = int(a.GetTotalNumHs())
                except Exception:
                    n_h = 0
                nbrs = a.GetNeighbors()
                is_carbonyl_nbr = any(
                    nb.GetSymbol() == 'C' and any(
                        b.GetBondTypeAsDouble() >= 1.5 and b.GetOtherAtom(nb).GetSymbol() == 'O'
                        for b in nb.GetBonds()
                    )
                    for nb in nbrs
                )
                is_so_po_nbr = any(
                    nb.GetSymbol() in ('S', 'P') and any(
                        b.GetBondTypeAsDouble() >= 1.5 and b.GetOtherAtom(nb).GetSymbol() == 'O'
                        for b in nb.GetBonds()
                    )
                    for nb in nbrs
                )
                is_donor = sym in ('N', 'O', 'S') and n_h > 0
                is_acceptor = (
                    (sym == 'O')
                    or (sym == 'F')
                    or (sym == 'N' and not is_carbonyl_nbr and not is_so_po_nbr and not (a.GetIsAromatic() and n_h > 0))
                )
                is_acidic = (fc < 0) or (
                    sym == 'O' and any(
                        nb.GetSymbol() in ('C', 'S', 'P') and sum(
                            1 for x in nb.GetNeighbors() if x.GetSymbol() == 'O'
                        ) >= 2 and any(
                            b.GetBondTypeAsDouble() >= 1.5 and b.GetOtherAtom(nb).GetSymbol() == 'O'
                            for b in nb.GetBonds()
                        )
                        for nb in nbrs
                    )
                )
                is_basic = (fc > 0) or (
                    sym == 'N' and not a.GetIsAromatic() and not is_carbonyl_nbr and not is_so_po_nbr and not any(
                        b.GetBondTypeAsDouble() >= 2.5 for b in a.GetBonds()
                    )
                )
                atoms.append({
                    'elem': sym, 'xyz': xyz,
                    'is_polar': sym in ('N', 'O', 'F', 'S'),
                    'is_donor': is_donor, 'is_acceptor': is_acceptor,
                    'is_acidic': is_acidic, 'is_basic': is_basic,
                    'is_hyd': sym in ('C', 'F', 'CL', 'BR', 'I', 'S'),
                })
            try:
                for ring in Chem.GetSymmSSSR(mol):
                    idxs = list(ring)
                    if len(idxs) in (5, 6) and all(mol.GetAtomWithIdx(i).GetIsAromatic() for i in idxs):
                        pts = [(float(conf.GetAtomPosition(i).x), float(conf.GetAtomPosition(i).y), float(conf.GetAtomPosition(i).z)) for i in idxs]
                        rings.append({'centroid': _vec_centroid(pts), 'normal': _vec_normal(pts)})
            except Exception:
                pass
            if atoms:
                return {'ok': True, 'atoms': atoms, 'rings': rings, 'chemistry_known': chemistry_known}
    except Exception:
        pass

    # Fallback coordinate parser for PDBQT / PDB / MOL2 when RDKit parsing fails
    if ext_l in ('pdbqt', 'pdb'):
        for line in (data or '').splitlines():
            if not (line.startswith('ATOM  ') or line.startswith('HETATM')) or len(line) < 54:
                continue
            try:
                xyz = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
            except ValueError:
                continue
            ad_type = line[77:79].strip().upper() if len(line) >= 79 else ''
            if ad_type in ('HD', 'H', 'HS'):
                continue
            name_alpha = ''.join(ch for ch in line[12:16].strip().upper() if ch.isalpha())
            raw_el = (ad_type or name_alpha[:2] or 'C').upper()
            if raw_el in ('OA', 'OS', 'OC'):
                sym = 'O'
            elif raw_el in ('NA', 'NS', 'N'):
                sym = 'N'
            elif raw_el in ('SA', 'S'):
                sym = 'S'
            elif raw_el in ('A', 'C'):
                sym = 'C'
            elif raw_el in ('CL', 'BR', 'F', 'I', 'P'):
                sym = raw_el
            else:
                sym = raw_el[0]
            if sym in ('H', 'D'):
                continue
            is_polar = sym in ('N', 'O', 'F', 'S')
            atoms.append({
                'elem': sym, 'xyz': xyz,
                'is_polar': is_polar, 'is_donor': is_polar, 'is_acceptor': is_polar,
                'is_acidic': False, 'is_basic': False,
                'is_hyd': sym in ('C', 'F', 'CL', 'BR', 'I', 'S'),
            })
    elif ext_l == 'mol2':
        in_atom = False
        for line in (data or '').splitlines():
            s = line.strip()
            if s.startswith('@<TRIPOS>ATOM'):
                in_atom = True; continue
            if s.startswith('@<TRIPOS>'):
                in_atom = False; continue
            if not in_atom or not s:
                continue
            parts = s.split()
            if len(parts) < 6:
                continue
            try:
                xyz = (float(parts[2]), float(parts[3]), float(parts[4]))
            except ValueError:
                continue
            sym = parts[5].split('.')[0].upper()
            if sym in ('H', 'D'):
                continue
            is_polar = sym in ('N', 'O', 'F', 'S')
            atoms.append({
                'elem': sym, 'xyz': xyz,
                'is_polar': is_polar, 'is_donor': is_polar, 'is_acceptor': is_polar,
                'is_acidic': False, 'is_basic': False,
                'is_hyd': sym in ('C', 'F', 'CL', 'BR', 'I', 'S'),
            })

    if not atoms:
        return {'ok': False, 'error': 'Could not parse ligand coordinates'}
    return {'ok': True, 'atoms': atoms, 'rings': rings, 'chemistry_known': False}


def _compute_key_contacts(receptor_pdb: str, residue_specs_raw: list[str], poses: list[dict], hb_cutoff: float = 3.5) -> dict:
    specs = _parse_residue_specs(residue_specs_raw)
    if not specs:
        return {'ok': False, 'error': 'No valid residue identifiers provided (e.g. MET793, THR790, A:ASP855)'}
    hb_cut = max(2.8, min(4.5, float(hb_cutoff)))
    sb_cut = 4.0
    pi_cut = 5.5
    hyd_cut = 4.0

    rec_residues = _parse_receptor_residues(receptor_pdb, specs)
    found_labels = sorted({g['display_label'] for g in rec_residues})
    results = {}

    for p_item in poses:
        pid = str(p_item.get('id') or '')
        data = str(p_item.get('data') or '')
        ext = str(p_item.get('ext') or 'sdf')
        if not pid or not data:
            continue
        lig = _extract_ligand_features(data, ext)
        if not lig.get('ok'):
            results[pid] = {'ok': False, 'error': lig.get('error', 'Parse failed'), 'contacts': {}, 'hit_count': 0, 'summary': ''}
            continue

        by_spec = {}
        l_atoms = lig['atoms']
        l_rings = lig['rings']
        chem_ok = lig['chemistry_known']

        for g in rec_residues:
            rn = g['resname']
            slbl = g['spec_label']
            found_types: dict[str, dict] = {}

            def _record(kind, dist, detail=''):
                cur = found_types.get(kind)
                if cur is None or dist < cur['dist']:
                    found_types[kind] = {'type': kind, 'dist': round(dist, 2), 'detail': detail}

            for ra in g['atoms']:
                an = ra['name']
                relem = ra['elem']
                rxyz = ra['xyz']
                r_is_don = (an == 'N') or (an in _REC_DONOR.get(rn, set()))
                r_is_acc = (an == 'O') or (an in _REC_ACCEPTOR.get(rn, set()))
                r_is_acid = an in _REC_ACIDIC.get(rn, set())
                r_is_base = an in _REC_BASIC.get(rn, set())
                r_is_hyd = relem in ('C', 'S')

                for la in l_atoms:
                    d = _vec_dist(rxyz, la['xyz'])
                    if d > hyd_cut:
                        continue
                    if d <= hb_cut and la['is_polar'] and (r_is_don or r_is_acc):
                        if not chem_ok or (la['is_donor'] and r_is_acc) or (la['is_acceptor'] and r_is_don):
                            _record('HB', d, f"{an}-{la['elem']}")
                    if d <= sb_cut and chem_ok:
                        if (r_is_acid and la['is_basic']) or (r_is_base and la['is_acidic']):
                            _record('SB', d, f"{an}-{la['elem']}")
                    if d <= hyd_cut and r_is_hyd and la['is_hyd']:
                        _record('Hyd', d, f"{an}-{la['elem']}")

            # Pi-Pi stacking
            if g['rings'] and l_rings:
                for rr in g['rings']:
                    for lr in l_rings:
                        d = _vec_dist(rr['centroid'], lr['centroid'])
                        if d <= pi_cut:
                            ang = _plane_angle_deg(rr['normal'], lr['normal'])
                            ang_txt = f'{ang:.0f}deg' if ang is not None else ''
                            _record('Pi', d, ang_txt)

            # Cation-Pi
            if l_rings and rn in _REC_BASIC:
                for an in _REC_BASIC[rn]:
                    if an not in g['by_name']:
                        continue
                    rxyz = g['by_name'][an]['xyz']
                    for lr in l_rings:
                        d = _vec_dist(rxyz, lr['centroid'])
                        if d <= pi_cut:
                            _record('CatPi', d, an)
            if g['rings'] and chem_ok:
                for rr in g['rings']:
                    for la in l_atoms:
                        if la['is_basic']:
                            d = _vec_dist(rr['centroid'], la['xyz'])
                            if d <= pi_cut:
                                _record('CatPi', d, la['elem'])

            if found_types:
                ordered = sorted(found_types.values(), key=lambda x: (_TYPE_PRIORITY.get(x['type'], 9), x['dist']))
                # Keep best specific type (HB/SB/Pi/CatPi) over plain Hyd in summary label
                cur_prev = by_spec.get(slbl)
                best = ordered[0]
                if cur_prev is None or (_TYPE_PRIORITY.get(best['type'], 9), best['dist']) < (_TYPE_PRIORITY.get(cur_prev['best']['type'], 9), cur_prev['best']['dist']):
                    by_spec[slbl] = {
                        'residue': g['display_label'],
                        'best': best,
                        'types': ordered,
                    }

        summary_parts = []
        for sp in specs:
            slbl = sp['label']
            if slbl in by_spec:
                info = by_spec[slbl]
                summary_parts.append(f"{slbl}({info['best']['type']})")
        results[pid] = {
            'ok': True,
            'contacts': by_spec,
            'hit_count': len(by_spec),
            'total_specs': len(specs),
            'summary': ', '.join(summary_parts) if summary_parts else '—',
            'chemistry_known': chem_ok,
        }

    return {
        'ok': True,
        'specs': [s['label'] for s in specs],
        'matched_receptor_residues': found_labels,
        'hb_cutoff': hb_cut,
        'results': results,
    }




def _run_daemon() -> int:
    import io
    try:
        from rdkit import Chem, RDLogger  # noqa: F401
        RDLogger.DisableLog('rdApp.*')
    except Exception:
        pass
    real_in = sys.stdin
    real_out = sys.stdout
    for line in real_in:
        line = line.strip()
        if not line:
            continue
        buf = io.StringIO()
        sys.stdin = io.StringIO(line)
        sys.stdout = buf
        try:
            rc = _main_once()
            raw = buf.getvalue().strip()
            if rc != 0:
                resp = {'ok': False, 'error': raw or f'QC worker exited with code {rc}'}
            else:
                resp = {'ok': True, 'data': json.loads(raw)}
        except Exception as exc:
            resp = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}
        finally:
            sys.stdin = real_in
            sys.stdout = real_out
        real_out.write(json.dumps(resp, separators=(',', ':')) + '\n')
        real_out.flush()
    return 0


def main() -> int:
    if '--daemon' in sys.argv:
        return _run_daemon()
    return _main_once()


if __name__ == '__main__':
    raise SystemExit(main())
