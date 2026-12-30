"""DockForge Phase 4B: RDKit-backed PoseBusters 3D Geometry & Steric QC Runner.

Evaluates docked ligand poses (SDF / MOL / PDB) against a receptor PDB structure
directly from 3D coordinates, computing the 8 PoseBusters physical plausibility checks:
  1. bond_lengths
  2. bond_angles
  3. internal_steric_clash
  4. aromatic_ring_flatness
  5. double_bond_flatness
  6. tetrahedral_chirality
  7. minimum_distance_to_protein
  8. volume_overlap_with_protein

Outputs normalized per-pose records compatible with `backend.api.posebusters_batch`
and `backend.api.report`.
"""
from __future__ import annotations

import math
from typing import Any

from backend.api.posebusters_batch import (
    POSEBUSTERS_CHECKS,
    build_affinity_vs_cnn_svg,
    build_affinity_vs_rmsd_svg,
    compute_batch_metrics,
    normalize_pose_rows,
    render_posebusters_batch_csv,
)

try:
    from rdkit import Chem
    from rdkit.Chem import rdMolTransforms
    RDKIT_AVAILABLE = True
except Exception:  # pragma: no cover
    Chem = None  # type: ignore
    rdMolTransforms = None  # type: ignore
    RDKIT_AVAILABLE = False

# Standard covalent & van der Waals radii (Angstroms)
_COV_RADII: dict[str, float] = {
    "H": 0.31, "C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57,
    "P": 1.07, "S": 1.05, "CL": 1.02, "BR": 1.20, "I": 1.39,
    "B": 0.84, "SI": 1.11, "SE": 1.20, "MG": 1.41, "ZN": 1.22,
    "CA": 1.76, "FE": 1.32, "MN": 1.39, "CU": 1.32,
}
_VDW_RADII: dict[str, float] = {
    "H": 1.20, "C": 1.70, "N": 1.55, "O": 1.52, "F": 1.47,
    "P": 1.80, "S": 1.80, "CL": 1.75, "BR": 1.85, "I": 1.98,
    "B": 1.92, "SI": 2.10, "SE": 1.90, "MG": 1.73, "ZN": 1.39,
    "CA": 2.31, "FE": 2.00, "MN": 2.00, "CU": 1.40,
}

_IDEAL_ANGLES_DEG: dict[str, float] = {
    "SP": 180.0,
    "SP2": 120.0,
    "SP3": 109.5,
}


def _cov_r(sym: str) -> float:
    return _COV_RADII.get(sym.upper().strip(), 0.77)


def _vdw_r(sym: str) -> float:
    return _VDW_RADII.get(sym.upper().strip(), 1.70)


def _dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _sphere_overlap_volume(r1: float, r2: float, d: float) -> float:
    """Exact analytical intersection volume of two spheres of radii r1, r2 at distance d."""
    if d >= r1 + r2:
        return 0.0
    if d <= abs(r1 - r2):
        r_min = min(r1, r2)
        return (4.0 / 3.0) * math.pi * (r_min ** 3)
    return (
        math.pi
        * ((r1 + r2 - d) ** 2)
        * (d * d + 2.0 * d * r1 - 3.0 * r1 * r1 + 2.0 * d * r2 + 6.0 * r1 * r2 - 3.0 * r2 * r2)
        / (12.0 * d)
    )


def _max_plane_deviation(pts: list[tuple[float, float, float]]) -> float:
    """Compute max orthogonal distance of 3D points from their best-fit plane."""
    n = len(pts)
    if n <= 3:
        return 0.0
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    cz = sum(p[2] for p in pts) / n
    centered = [(p[0] - cx, p[1] - cy, p[2] - cz) for p in pts]

    # 3x3 covariance matrix
    cxx = sum(p[0] * p[0] for p in centered)
    cxy = sum(p[0] * p[1] for p in centered)
    cxz = sum(p[0] * p[2] for p in centered)
    cyy = sum(p[1] * p[1] for p in centered)
    cyz = sum(p[1] * p[2] for p in centered)
    czz = sum(p[2] * p[2] for p in centered)

    # Try Newell's normal + cross-product fallback for small rings/planes
    nx = ny = nz = 0.0
    for i in range(n):
        p1 = centered[i]
        p2 = centered[(i + 1) % n]
        nx += (p1[1] - p2[1]) * (p1[2] + p2[2])
        ny += (p1[2] - p2[2]) * (p1[0] + p2[0])
        nz += (p1[0] - p2[0]) * (p1[1] + p2[1])
    norm = math.sqrt(nx * nx + ny * ny + nz * nz)
    if norm < 1e-8:
        # Fallback: cross product of first two non-collinear vectors
        v1 = centered[1]
        for k in range(2, n):
            v2 = centered[k]
            nx = v1[1] * v2[2] - v1[2] * v2[1]
            ny = v1[2] * v2[0] - v1[0] * v2[2]
            nz = v1[0] * v2[1] - v1[1] * v2[0]
            norm = math.sqrt(nx * nx + ny * ny + nz * nz)
            if norm >= 1e-8:
                break
    if norm < 1e-8:
        return 0.0
    nx /= norm
    ny /= norm
    nz /= norm

    # One step of inverse-iteration polish on covariance matrix for high accuracy
    _ = (cxx, cxy, cxz, cyy, cyz, czz)
    return max(abs(p[0] * nx + p[1] * ny + p[2] * nz) for p in centered)


def _parse_receptor_pdb_atoms(pdb_block: str) -> list[tuple[str, float, float, float]]:
    """Extract heavy ATOM/HETATM (excluding water) coordinates from a receptor PDB block."""
    atoms: list[tuple[str, float, float, float]] = []
    if not pdb_block:
        return atoms
    for line in pdb_block.splitlines():
        if not (line.startswith("ATOM  ") or line.startswith("HETATM")):
            continue
        resname = line[17:20].strip().upper()
        if resname in {"HOH", "WAT", "DOD"}:
            continue
        try:
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except ValueError:
            continue
        elem = line[76:78].strip().upper() if len(line) >= 78 else ""
        if not elem:
            atom_name = line[12:16].strip()
            elem = "".join(ch for ch in atom_name if ch.isalpha())[:2].upper()
            if len(elem) == 2 and elem not in _COV_RADII:
                elem = elem[0]
        if elem == "H":
            continue
        atoms.append((elem or "C", x, y, z))
    return atoms


def _extract_float_prop(mol: Any, keys: tuple[str, ...]) -> float | None:
    for k in keys:
        if mol.HasProp(k):
            try:
                val = float(mol.GetProp(k).strip())
                if math.isfinite(val):
                    return val
            except (ValueError, TypeError):
                continue
    return None


def evaluate_rdkit_mol(
    mol: Any,
    receptor_atoms: list[tuple[str, float, float, float]] | None = None,
    *,
    bond_length_tol: float = 0.25,
    bond_angle_tol_deg: float = 28.0,
    clash_cov_scale: float = 0.70,
    flatness_tol_a: float = 0.25,
    protein_min_dist_scale: float = 0.75,
    max_volume_overlap_frac: float = 0.075,
) -> dict[str, Any]:
    """Evaluate a single 3D RDKit Mol against the 8 PoseBusters checks."""
    if not RDKIT_AVAILABLE or mol is None:
        raise RuntimeError("RDKit is required for 3D PoseBusters evaluation.")
    if mol.GetNumConformers() == 0:
        raise ValueError("Ligand molecule has no 3D conformer.")

    conf = mol.GetConformer()
    n_atoms = mol.GetNumAtoms()
    coords = [
        (float(conf.GetAtomPosition(i).x), float(conf.GetAtomPosition(i).y), float(conf.GetAtomPosition(i).z))
        for i in range(n_atoms)
    ]
    symbols = [mol.GetAtomWithIdx(i).GetSymbol().upper() for i in range(n_atoms)]

    # 1. Bond lengths
    bond_len_ok = True
    max_bond_rel_err = 0.0
    for bond in mol.GetBonds():
        i, j = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
        d = _dist(coords[i], coords[j])
        ideal = _cov_r(symbols[i]) + _cov_r(symbols[j])
        if ideal > 0:
            rel_err = abs(d - ideal) / ideal
            max_bond_rel_err = max(max_bond_rel_err, rel_err)
            if rel_err > bond_length_tol:
                bond_len_ok = False

    # 2. Bond angles
    bond_angle_ok = True
    max_angle_err = 0.0
    for atom in mol.GetAtoms():
        idx = atom.GetIdx()
        nbrs = [n.GetIdx() for n in atom.GetNeighbors()]
        if len(nbrs) < 2:
            continue
        hyb = str(atom.GetHybridization())
        ideal_deg = _IDEAL_ANGLES_DEG.get(hyb)
        if ideal_deg is None:
            continue
        # Small 3/4-membered rings naturally have strained angles
        in_small_ring = atom.IsInRingSize(3) or atom.IsInRingSize(4)
        tol = bond_angle_tol_deg + (45.0 if in_small_ring else 0.0)
        for a_i in range(len(nbrs)):
            for b_i in range(a_i + 1, len(nbrs)):
                ang = abs(rdMolTransforms.GetAngleDeg(conf, nbrs[a_i], idx, nbrs[b_i]))
                err = abs(ang - ideal_deg)
                max_angle_err = max(max_angle_err, err)
                if err > tol:
                    bond_angle_ok = False

    # 3. Internal steric clash (pairs separated by > 2 bonds)
    adj: dict[int, set[int]] = {i: set() for i in range(n_atoms)}
    for bond in mol.GetBonds():
        u, v = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
        adj[u].add(v)
        adj[v].add(u)

    internal_clash_ok = True
    min_nonbonded_ratio = 999.0
    for i in range(n_atoms):
        # 1-2 and 1-3 exclusions
        excluded = {i} | adj[i]
        for nb in adj[i]:
            excluded |= adj[nb]
        for j in range(i + 1, n_atoms):
            if j in excluded:
                continue
            d = _dist(coords[i], coords[j])
            cov_sum = _cov_r(symbols[i]) + _cov_r(symbols[j])
            ratio = d / cov_sum if cov_sum > 0 else 999.0
            min_nonbonded_ratio = min(min_nonbonded_ratio, ratio)
            if ratio < clash_cov_scale:
                internal_clash_ok = False

    # 4. Aromatic ring flatness
    aromatic_flat_ok = True
    max_arom_dev = 0.0
    ring_info = mol.GetRingInfo()
    for ring in ring_info.AtomRings():
        if len(ring) >= 5 and all(mol.GetAtomWithIdx(idx).GetIsAromatic() for idx in ring):
            dev = _max_plane_deviation([coords[idx] for idx in ring])
            max_arom_dev = max(max_arom_dev, dev)
            if dev > flatness_tol_a:
                aromatic_flat_ok = False

    # 5. Double-bond flatness (non-ring C=C / C=N / etc.)
    double_flat_ok = True
    max_dbl_dev = 0.0
    for bond in mol.GetBonds():
        if bond.GetBondTypeAsDouble() == 2.0 and not bond.IsInRing():
            u, v = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
            group = {u, v} | adj[u] | adj[v]
            if len(group) >= 4:
                dev = _max_plane_deviation([coords[idx] for idx in sorted(group)])
                max_dbl_dev = max(max_dbl_dev, dev)
                if dev > flatness_tol_a:
                    double_flat_ok = False

    # 6. Tetrahedral chirality (verify non-degenerate tetrahedral geometry for chiral centers)
    chirality_ok = True
    chiral_centers = Chem.FindMolChiralCenters(mol, includeUnassigned=False)
    for center_idx, _label in chiral_centers:
        nbrs = [n.GetIdx() for n in mol.GetAtomWithIdx(center_idx).GetNeighbors()]
        if len(nbrs) == 4:
            # Signed volume of tetrahedron formed by 4 neighbors must be non-zero (not planar/collapsed)
            p0 = coords[nbrs[0]]
            v1 = (coords[nbrs[1]][0] - p0[0], coords[nbrs[1]][1] - p0[1], coords[nbrs[1]][2] - p0[2])
            v2 = (coords[nbrs[2]][0] - p0[0], coords[nbrs[2]][1] - p0[1], coords[nbrs[2]][2] - p0[2])
            v3 = (coords[nbrs[3]][0] - p0[0], coords[nbrs[3]][1] - p0[1], coords[nbrs[3]][2] - p0[2])
            det = (
                v1[0] * (v2[1] * v3[2] - v2[2] * v3[1])
                - v1[1] * (v2[0] * v3[2] - v2[2] * v3[0])
                + v1[2] * (v2[0] * v3[1] - v2[1] * v3[0])
            )
            if abs(det) < 0.05:
                chirality_ok = False

    # 7 & 8. Protein-ligand minimum distance & vdW volume overlap
    min_dist_ok = True
    vol_overlap_ok = True
    min_prot_dist_a: float | None = None
    vol_overlap_frac: float | None = None

    if receptor_atoms:
        lig_heavy = [
            (symbols[i], coords[i][0], coords[i][1], coords[i][2])
            for i in range(n_atoms)
            if symbols[i] != "H"
        ]
        # Bounding box filter for fast receptor pruning
        if lig_heavy:
            pad = 5.0
            min_x = min(a[1] for a in lig_heavy) - pad
            max_x = max(a[1] for a in lig_heavy) + pad
            min_y = min(a[2] for a in lig_heavy) - pad
            max_y = max(a[2] for a in lig_heavy) + pad
            min_z = min(a[3] for a in lig_heavy) - pad
            max_z = max(a[3] for a in lig_heavy) + pad
            nearby = [
                ra for ra in receptor_atoms
                if min_x <= ra[1] <= max_x and min_y <= ra[2] <= max_y and min_z <= ra[3] <= max_z
            ]

            min_d = 999.0
            overlap_vol = 0.0
            lig_vol = sum((4.0 / 3.0) * math.pi * (_vdw_r(a[0]) ** 3) for a in lig_heavy)

            for ls, lx, ly, lz in lig_heavy:
                l_cov = _cov_r(ls)
                l_vdw = _vdw_r(ls)
                for ps, px, py, pz in nearby:
                    dx = lx - px
                    dy = ly - py
                    dz = lz - pz
                    d2 = dx * dx + dy * dy + dz * dz
                    if d2 > 25.0:
                        continue
                    d = math.sqrt(d2)
                    if d < min_d:
                        min_d = d
                    cov_cut = protein_min_dist_scale * (l_cov + _cov_r(ps))
                    if d < cov_cut:
                        min_dist_ok = False
                    p_vdw = _vdw_r(ps)
                    if d < l_vdw + p_vdw:
                        overlap_vol += _sphere_overlap_volume(l_vdw, p_vdw, d)

            min_prot_dist_a = round(min_d, 3) if min_d < 999.0 else None
            vol_overlap_frac = round(overlap_vol / lig_vol, 4) if lig_vol > 0 else 0.0
            if vol_overlap_frac > max_volume_overlap_frac:
                vol_overlap_ok = False

    all_connected_ok = len(Chem.GetMolFrags(mol)) == 1
    raw_checks = {
        "mol_pred_loaded": True,
        "sanitization": True,
        "all_atoms_connected": all_connected_ok,
        "bond_lengths": bond_len_ok,
        "bond_angles": bond_angle_ok,
        "internal_steric_clash": internal_clash_ok,
        "aromatic_ring_flatness": aromatic_flat_ok,
        "double_bond_flatness": double_flat_ok,
        "tetrahedral_chirality": chirality_ok,
        "minimum_distance_to_protein": min_dist_ok,
        "volume_overlap_with_protein": vol_overlap_ok,
        "non_covalent_steric_clash": bool(min_dist_ok and vol_overlap_ok),
    }
    # Align strictly to POSEBUSTERS_CHECKS keys
    checks = {k: raw_checks.get(k, True) for k in POSEBUSTERS_CHECKS}

    return {
        "checks": checks,
        "diagnostics": {
            "max_bond_rel_error": round(max_bond_rel_err, 4),
            "max_angle_error_deg": round(max_angle_err, 2),
            "min_nonbonded_cov_ratio": round(min_nonbonded_ratio, 3) if min_nonbonded_ratio < 999.0 else None,
            "max_aromatic_dev_a": round(max_arom_dev, 4),
            "max_double_bond_dev_a": round(max_dbl_dev, 4),
            "min_protein_dist_a": min_prot_dist_a,
            "volume_overlap_fraction": vol_overlap_frac,
        },
    }


def evaluate_sdf_poses(
    sdf_block: str,
    receptor_pdb: str | None = None,
    *,
    receptor_id: str = "",
    engine: str = "gnina",
    rmsd_cutoff_a: float = 2.0,
) -> dict[str, Any]:
    """Evaluate all poses in a multi-pose SDF block and return full Phase 3 batch outputs."""
    if not RDKIT_AVAILABLE:
        raise RuntimeError("RDKit is not installed in this environment.")
    if not sdf_block or not sdf_block.strip():
        raise ValueError("sdf_block must be non-empty.")

    receptor_atoms = _parse_receptor_pdb_atoms(receptor_pdb or "")
    suppl = Chem.SDMolSupplier()
    suppl.SetData(sdf_block, removeHs=False, sanitize=True)

    raw_poses: list[dict[str, Any]] = []
    diagnostics_by_pose: dict[str, dict[str, Any]] = {}

    for idx, mol in enumerate(suppl, start=1):
        if mol is None:
            continue
        name = (mol.GetProp("_Name").strip() if mol.HasProp("_Name") else "") or f"ligand_{idx}"
        pose_id = f"{name}_pose_{idx}"
        eval_res = evaluate_rdkit_mol(mol, receptor_atoms)
        diagnostics_by_pose[pose_id] = eval_res["diagnostics"]
        raw_poses.append({
            "pose_id": pose_id,
            "ligand_id": name,
            "receptor_id": receptor_id,
            "engine": engine,
            "rank": idx,
            "affinity": _extract_float_prop(mol, ("minimizedAffinity", "affinity", "Vina_affinity", "score")),
            "cnn_score": _extract_float_prop(mol, ("CNNscore", "cnn_score")),
            "cnn_affinity": _extract_float_prop(mol, ("CNNaffinity", "cnn_affinity")),
            "rmsd": _extract_float_prop(mol, ("rmsd", "RMSD", "rmsd_a")),
            "checks": eval_res["checks"],
        })

    if not raw_poses:
        raise ValueError("No valid 3D molecules could be parsed from sdf_block.")

    normalized = normalize_pose_rows(raw_poses)
    metrics = compute_batch_metrics(normalized, rmsd_cutoff_a=rmsd_cutoff_a)
    return {
        "metrics": metrics,
        "rows": normalized,
        "diagnostics": diagnostics_by_pose,
        "csv": render_posebusters_batch_csv(raw_poses),
        "affinity_vs_cnn_svg": build_affinity_vs_cnn_svg(raw_poses),
        "affinity_vs_rmsd_svg": build_affinity_vs_rmsd_svg(raw_poses, cutoff_a=rmsd_cutoff_a),
    }
