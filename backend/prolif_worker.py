"""Standalone isolated ProLIF worker executed via GNINA_STUDIO_PROLIF_PYTHON -E -B.

This module is never imported by the gnina-studio FastAPI process; it runs only
inside the owner-configured ProLIF Python interpreter in a sanitized subprocess.
"""
from __future__ import annotations
import sys as _df_sys
from pathlib import Path as _df_Path
_df_dir = str(_df_Path(__file__).resolve().parent)
if _df_dir not in _df_sys.path:
    _df_sys.path.insert(0, _df_dir)
from residue_ids import format_canonical_residue

import argparse
from collections import OrderedDict
import gzip
from html import escape
import json
import math
from pathlib import Path
import sys
import warnings

warnings.filterwarnings('ignore')

INTERACTION_COLORS = {
    'HBDonor': '#1565c0',
    'HBAcceptor': '#00838f',
    'Hydrophobic': '#2e7d32',
    'PiStacking': '#6a1b9a',
    'PiCation': '#ad1457',
    'CationPi': '#ad1457',
    'Anionic': '#c62828',
    'Cationic': '#ef6c00',
    'Halogen': '#00695c',
    'MetalAcceptor': '#455a64',
    'MetalDonor': '#455a64',
    'VdWContact': '#b45309',
}

INTERACTION_ABBR = {
    'HBDonor': 'HBD', 'HBAcceptor': 'HBA', 'Hydrophobic': 'Hyd',
    'PiStacking': 'π-π', 'PiCation': 'π-Cat', 'CationPi': 'π-Cat',
    'Anionic': 'Anion', 'Cationic': 'Cat', 'Halogen': 'Hal',
    'MetalAcceptor': 'Metal', 'MetalDonor': 'Metal', 'VdWContact': 'VdW',
}

CENTROID_TYPES = frozenset({'PiStacking', 'PiCation', 'CationPi'})

# In-memory raw PDB residue index keyed by content hash (survives temp dirs)
_REC_PDB_CACHE: OrderedDict[bytes, tuple[list[tuple[list[str], list[tuple[float, float, float]]]], int, str]] = OrderedDict()
_REC_PDB_CACHE_MAX = 4


def _read_pdb_index(path: Path):
    """Parse raw PDB text once per content hash into per-residue lines + coords (no RDKit yet)."""
    import hashlib

    raw_bytes = gzip.open(path, 'rb').read() if path.name.lower().endswith('.gz') else path.read_bytes()
    digest = hashlib.blake2b(raw_bytes, digest_size=16).digest()
    cached = _REC_PDB_CACHE.get(digest)
    if cached is not None:
        _REC_PDB_CACHE.move_to_end(digest)
        return cached

    text = raw_bytes.decode('utf-8', errors='replace')
    res_map: dict[tuple[str, str, str], tuple[list[str], list[tuple[float, float, float]]]] = {}
    atom_line_count = 0
    for line in text.splitlines():
        rec = line[:6]
        if rec == 'ATOM  ' or rec == 'HETATM':
            atom_line_count += 1
            if len(line) < 54:
                continue
            try:
                x = float(line[30:38])
                y = float(line[38:46])
                z = float(line[46:54])
            except ValueError:
                continue
            chain = line[21:22]
            resseq = line[22:26]
            icode = line[26:27]
            key = (chain, resseq, icode)
            entry = res_map.get(key)
            if entry is None:
                entry = ([], [])
                res_map[key] = entry
            entry[0].append(line)
            entry[1].append((x, y, z))

    val = (list(res_map.values()), atom_line_count, text)
    _REC_PDB_CACHE[digest] = val
    if len(_REC_PDB_CACHE) > _REC_PDB_CACHE_MAX:
        _REC_PDB_CACHE.popitem(last=False)
    return val


def _slice_pdb_text_for_ligands(path: Path, lig_mols: list, radius: float = 8.5) -> str:
    """Slice raw PDB text to pocket residues within `radius` Å of ligand heavy atoms in ~10 ms."""
    residues, atom_line_count, full_text = _read_pdb_index(path)
    # Keep tiny/synthetic PDBs (e.g. unit tests) untouched
    if atom_line_count < 600 or not residues:
        return full_text

    lig_pts: list[tuple[float, float, float]] = []
    for m in lig_mols:
        if not m.GetNumConformers():
            continue
        conf = m.GetConformer()
        for a in m.GetAtoms():
            if a.GetAtomicNum() > 1:
                pt = conf.GetAtomPosition(a.GetIdx())
                lig_pts.append((float(pt.x), float(pt.y), float(pt.z)))
    if not lig_pts:
        return full_text

    min_x = min(q[0] for q in lig_pts) - radius
    max_x = max(q[0] for q in lig_pts) + radius
    min_y = min(q[1] for q in lig_pts) - radius
    max_y = max(q[1] for q in lig_pts) + radius
    min_z = min(q[2] for q in lig_pts) - radius
    max_z = max(q[2] for q in lig_pts) + radius
    r2 = radius * radius

    kept_lines: list[str] = []
    for lines, coords in residues:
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
            kept_lines.extend(lines)

    if not kept_lines:
        return full_text
    kept_lines.append('END')
    return '\n'.join(kept_lines) + '\n'


def _parse_receptor_pdb_block(raw: str):
    from rdkit import Chem

    mol = Chem.MolFromPDBBlock(raw, removeHs=False, sanitize=True)
    if mol is None:
        mol = Chem.MolFromPDBBlock(raw, removeHs=False, sanitize=False)
        if mol is None:
            raise ValueError('Could not parse receptor PDB structure')
        Chem.SanitizeMol(
            mol,
            sanitizeOps=Chem.SanitizeFlags.SANITIZE_ALL ^ Chem.SanitizeFlags.SANITIZE_PROPERTIES,
        )
    h_count = sum(1 for a in mol.GetAtoms() if a.GetAtomicNum() == 1)
    heavy_count = mol.GetNumAtoms() - h_count
    if heavy_count > 0 and h_count < max(10, int(heavy_count * 0.25)):
        mol = Chem.AddHs(mol, addCoords=True, addResidueInfo=True)

    resnums = [
        atom.GetPDBResidueInfo().GetResidueNumber()
        for atom in mol.GetAtoms()
        if atom.GetPDBResidueInfo() is not None
    ]
    offset = (1 - min(resnums)) if resnums and min(resnums) < 0 else 0
    if offset:
        for atom in mol.GetAtoms():
            info = atom.GetPDBResidueInfo()
            if info is not None:
                info.SetResidueNumber(info.GetResidueNumber() + offset)
    return mol, offset



def _load_receptor(path: Path):
    raw = gzip.open(path, 'rb').read().decode('utf-8', errors='replace') if path.name.lower().endswith('.gz') else path.read_text(encoding='utf-8', errors='replace')
    return _parse_receptor_pdb_block(raw)


def _load_ligands(path: Path, pose_index: int | None = None):
    from rdkit import Chem

    lower = path.name.lower()
    raw = gzip.open(path, 'rb').read() if lower.endswith('.gz') else path.read_bytes()
    base = lower[:-3] if lower.endswith('.gz') else lower

    mols = []
    if base.endswith('.sdf') or base.endswith('.mol'):
        suppl = Chem.SDMolSupplier()
        suppl.SetData(raw, removeHs=False)
        for idx, m in enumerate(suppl, start=1):
            if m is None:
                continue
            name = m.GetProp('_Name').strip() if m.HasProp('_Name') and m.GetProp('_Name').strip() else f'Pose_{idx}'
            mols.append((idx, name, m))
    elif base.endswith('.mol2'):
        text = raw.decode('utf-8', errors='replace')
        marker = '@<TRIPOS>MOLECULE'
        parts = text.split(marker)
        blocks = [marker + part for part in parts[1:] if part.strip()]
        for idx, blk in enumerate(blocks, start=1):
            m = Chem.MolFromMol2Block(blk, sanitize=True, removeHs=False)
            if m is None:
                m = Chem.MolFromMol2Block(blk, sanitize=False, removeHs=False)
                if m is not None:
                    try:
                        m.UpdatePropertyCache(strict=False)
                        Chem.SanitizeMol(
                            m,
                            sanitizeOps=Chem.SanitizeFlags.SANITIZE_ALL
                            ^ Chem.SanitizeFlags.SANITIZE_PROPERTIES
                            ^ Chem.SanitizeFlags.SANITIZE_KEKULIZE,
                        )
                    except Exception:
                        pass
            if m is None:
                continue
            name = m.GetProp('_Name').strip() if m.HasProp('_Name') and m.GetProp('_Name').strip() else f'Pose_{idx}'
            mols.append((idx, name, m))
    elif base.endswith('.pdb'):
        m = Chem.MolFromPDBBlock(raw.decode('utf-8', errors='replace'), removeHs=False)
        if m is not None:
            mols.append((1, path.stem, m))
    else:
        raise ValueError(f'Unsupported ligand format for ProLIF: {path.name}')

    if not mols:
        raise ValueError(f'No valid ligand poses could be parsed from {path.name}')
    if pose_index is not None:
        mols = [item for item in mols if item[0] == pose_index]
        if not mols:
            raise ValueError(f'Requested pose_index {pose_index} not found')
    return mols


def _pt_seg_dist2(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-6:
        return (px - x1) ** 2 + (py - y1) ** 2
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    proj_x, proj_y = x1 + t * dx, y1 + t * dy
    return (px - proj_x) ** 2 + (py - proj_y) ** 2


def _segs_intersect(a1, a2, b1, b2) -> bool:
    def ccw(p, q, r):
        return (r[1] - p[1]) * (q[0] - p[0]) > (q[1] - p[1]) * (r[0] - p[0])
    return (ccw(a1, b1, b2) != ccw(a2, b1, b2)) and (ccw(a1, a2, b1) != ccw(a1, a2, b2))


INTERACTION_BG = {
    'HBDonor': '#dbeafe',
    'HBAcceptor': '#cffafe',
    'Hydrophobic': '#dcfce7',
    'PiStacking': '#f3e8ff',
    'PiCation': '#fce7f3',
    'CationPi': '#fce7f3',
    'Anionic': '#fee2e2',
    'Cationic': '#ffedd5',
    'Halogen': '#ccfbf1',
    'MetalAcceptor': '#f1f5f9',
    'MetalDonor': '#f1f5f9',
    'VdWContact': '#fef3c7',
}

INTERACTION_PRIORITY = {
    'HBDonor': 0,
    'HBAcceptor': 1,
    'Anionic': 2,
    'Cationic': 3,
    'MetalAcceptor': 4,
    'MetalDonor': 5,
    'Halogen': 6,
    'PiStacking': 7,
    'PiCation': 8,
    'CationPi': 9,
    'Hydrophobic': 10,
    'VdWContact': 11,
}


def _parse_res_parts(res_label: str) -> tuple[str, str, str]:
    parts = str(res_label).split(':')
    if len(parts) == 3:
        chain, name, num = parts
        return name, num, chain
    return str(res_label), '', ''


def _build_2d_diagram(mol_h, interactions: list[dict], pose_num: int, pose_name: str, prolif_version: str, cutoff_angstrom: float | None = None) -> dict:
    """Compute a Discovery-Studio-style 2D RDKit ligand + circular residue disc diagram with on-line distances."""
    import re
    from rdkit import Chem
    from rdkit.Chem import rdDepictor
    from rdkit.Chem.Draw import rdMolDraw2D

    mol_copy = Chem.Mol(mol_h)
    try:
        Chem.AssignStereochemistryFrom3D(mol_copy)
    except Exception:
        pass
    h_to_heavy = {}
    for atom in mol_copy.GetAtoms():
        idx = atom.GetIdx()
        atom.SetIntProp('_orig_idx', idx)
        if atom.GetAtomicNum() == 1:
            nbr = next((n.GetIdx() for n in atom.GetNeighbors() if n.GetAtomicNum() > 1), None)
            if nbr is not None:
                h_to_heavy[idx] = nbr

    mol2d = Chem.RemoveHs(mol_copy)
    if mol2d.GetNumAtoms() == 0:
        mol2d = mol_copy
    orig_to_2d = {a.GetIntProp('_orig_idx'): a.GetIdx() for a in mol2d.GetAtoms() if a.HasProp('_orig_idx')}

    mol2d.RemoveAllConformers()
    if hasattr(rdDepictor, 'SetPreferCoordGen'):
        rdDepictor.SetPreferCoordGen(True)
    rdDepictor.Compute2DCoords(mol2d)
    try:
        rdMolDraw2D.PrepareMolForDrawing(mol2d, wedgeBonds=True, kekulize=True)
    except Exception:
        rdMolDraw2D.PrepareMolForDrawing(mol2d, wedgeBonds=True, kekulize=False)

    W, H = 900.0, 680.0
    lig_w, lig_h = 430, 290
    ox, oy = (W - lig_w) / 2.0, (H - lig_h) / 2.0
    cx, cy = ox + lig_w / 2.0, oy + lig_h / 2.0

    drawer = rdMolDraw2D.MolDraw2DSVG(lig_w, lig_h)
    opts = drawer.drawOptions()
    opts.clearBackground = False
    opts.padding = 0.08
    opts.bondLineWidth = 2.0
    if hasattr(opts, 'minFontSize'):
        opts.minFontSize = 13
    drawer.DrawMolecule(mol2d)
    drawer.FinishDrawing()
    raw_lig = drawer.GetDrawingText()
    m_inner = re.search(r'<svg[^>]*>(.*)</svg>', raw_lig, flags=re.DOTALL)
    lig_inner = re.sub(r'<!--.*?-->', '', m_inner.group(1), flags=re.DOTALL).strip() if m_inner else ''

    atom_xy: dict[int, tuple[float, float]] = {}
    for idx in range(mol2d.GetNumAtoms()):
        pt = drawer.GetDrawCoords(idx)
        atom_xy[idx] = (round(ox + pt.x, 2), round(oy + pt.y, 2))

    atom_pts = list(atom_xy.values())
    if atom_pts:
        lcx = sum(q[0] for q in atom_pts) / len(atom_pts)
        lcy = sum(q[1] for q in atom_pts) / len(atom_pts)
    else:
        lcx, lcy = cx, cy
    bond_segs = [
        (b.GetBeginAtomIdx(), b.GetEndAtomIdx(), atom_xy[b.GetBeginAtomIdx()], atom_xy[b.GetEndAtomIdx()])
        for b in mol2d.GetBonds()
        if b.GetBeginAtomIdx() in atom_xy and b.GetEndAtomIdx() in atom_xy
    ]

    # Group interactions by residue; suppress redundant VdWContact when a residue already has a specific contact
    by_res: dict[str, dict[str, dict]] = {}
    res_num_map: dict[str, int] = {}
    for item in interactions:
        res = item['residue']
        res_num_map[res] = item.get('residue_number', 0)
        tmap = by_res.setdefault(res, {})
        itype = item['type']
        prev = tmap.get(itype)
        if prev is None:
            tmap[itype] = {'best': item, 'count': 1}
        else:
            prev['count'] += 1
            if (item['distance_angstrom'] or 99.0) < (prev['best']['distance_angstrom'] or 99.0):
                prev['best'] = item

    for res, tmap in by_res.items():
        if 'VdWContact' in tmap and len(tmap) > 1:
            del tmap['VdWContact']

    sorted_residues = sorted(
        by_res.keys(),
        key=lambda r: (
            min(INTERACTION_PRIORITY.get(t, 9) for t in by_res[r]),
            res_num_map.get(r, 0),
            r,
        ),
    )[:26]

    DISC_R = 23.5

    def _min_dist_to_atoms(px: float, py: float) -> float:
        if not atom_pts:
            return 999.0
        return math.sqrt(min((px - ax) ** 2 + (py - ay) ** 2 for ax, ay in atom_pts))

    def _line_penalty(anchor_idx: int | None, ax: float, ay: float, bx: float, by: float) -> float:
        pen = 0.0
        for idx2, (px, py) in atom_xy.items():
            if idx2 == anchor_idx:
                continue
            d2 = _pt_seg_dist2(px, py, ax, ay, bx, by)
            if d2 < 289.0:
                pen += (289.0 - d2) * 0.22 + 24.0
        p1, p2 = (ax, ay), (bx, by)
        for bi, bj, s1, s2 in bond_segs:
            if bi == anchor_idx or bj == anchor_idx:
                continue
            if _segs_intersect(p1, p2, s1, s2):
                pen += 65.0
        return pen

    items = []
    for res in sorted_residues:
        tmap = by_res[res]
        ordered_types = sorted(tmap.keys(), key=lambda t: (INTERACTION_PRIORITY.get(t, 9), t))
        rows = []
        for itype in ordered_types:
            entry = tmap[itype]
            best = entry['best']
            cnt = entry['count']
            cand_2d: list[int] = []
            for a in best.get('ligand_atoms', []):
                i2d = orig_to_2d.get(a)
                if i2d is None:
                    i2d = orig_to_2d.get(h_to_heavy.get(a))
                if i2d is not None and i2d in atom_xy and i2d not in cand_2d:
                    cand_2d.append(i2d)

            if itype in CENTROID_TYPES and len(cand_2d) >= 3:
                ax = round(sum(atom_xy[i][0] for i in cand_2d) / len(cand_2d), 2)
                ay = round(sum(atom_xy[i][1] for i in cand_2d) / len(cand_2d), 2)
                anchor_idx = None
                is_centroid = True
            elif cand_2d:
                anchor_idx = max(cand_2d, key=lambda i: (atom_xy[i][0] - lcx) ** 2 + (atom_xy[i][1] - lcy) ** 2)
                ax, ay = atom_xy[anchor_idx]
                is_centroid = False
            else:
                anchor_idx = None
                ax, ay = round(lcx, 2), round(lcy, 2)
                is_centroid = False

            dist_val = best['distance_angstrom']
            dist_str = f'{dist_val:.2f} Å' if dist_val is not None else ''
            tag = INTERACTION_ABBR.get(itype, itype[:4])
            rows.append({
                'type': itype,
                'distance_angstrom': dist_val,
                'dist_str': dist_str,
                'count': cnt,
                'tag': tag,
                'color': INTERACTION_COLORS.get(itype, '#546e7a'),
                'anchor': [ax, ay],
                'anchor_idx': anchor_idx,
                'is_centroid': is_centroid,
            })

        primary = rows[0]
        c_ax = round(sum(r['anchor'][0] for r in rows) / len(rows), 2)
        c_ay = round(sum(r['anchor'][1] for r in rows) / len(rows), 2)
        base_theta = math.atan2(c_ay - lcy, c_ax - lcx)

        # Place disc tightly around the contact atom (82-128 px out) with zero ligand overlap
        best_pos = (c_ax + 96.0 * math.cos(base_theta), c_ay + 96.0 * math.sin(base_theta))
        best_score = float('inf')
        radii_try = (82.0, 98.0, 118.0, 140.0) if primary['type'] == 'VdWContact' else (92.0, 110.0, 128.0, 150.0)
        for rad in radii_try:
            for step in range(36):
                cand = base_theta + (step - 18) * (2.0 * math.pi / 36.0)
                bx = c_ax + rad * math.cos(cand)
                by = c_ay + rad * math.sin(cand)
                clearance = _min_dist_to_atoms(bx, by)
                if clearance < DISC_R + 30.0:
                    continue
                ang_diff = abs(((cand - base_theta + math.pi) % (2.0 * math.pi)) - math.pi)
                lpen = sum(_line_penalty(r['anchor_idx'], r['anchor'][0], r['anchor'][1], bx, by) for r in rows) / len(rows)
                score = lpen + ang_diff * 22.0 + (rad - 82.0) * 0.45
                if score < best_score:
                    best_score = score
                    best_pos = (bx, by)

        rname, rnum, rchain = _parse_res_parts(res)
        summary_label = f"{res} · " + ', '.join(
            f"{r['tag']} {r['dist_str']}".strip() for r in rows
        )
        items.append({
            'residue': res,
            'rname': rname,
            'rnum': rnum,
            'rchain': rchain,
            'type': primary['type'],
            'types': ordered_types,
            'distance_angstrom': primary['distance_angstrom'],
            'label': summary_label,
            'rows': rows,
            'color': primary['color'],
            'bg': INTERACTION_BG.get(primary['type'], '#f8fafc'),
            'anchor': [c_ax, c_ay],
            'bx': best_pos[0],
            'by': best_pos[1],
            'r': DISC_R,
        })

    n = len(items)

    # 2-opt uncrossing pass
    for _ in range(5):
        swapped = False
        for i in range(n):
            for j in range(i + 1, n):
                a1 = tuple(items[i]['anchor'])
                b1 = (items[i]['bx'], items[i]['by'])
                a2 = tuple(items[j]['anchor'])
                b2 = (items[j]['bx'], items[j]['by'])
                if _segs_intersect(a1, b1, a2, b2) and not _segs_intersect(a1, b2, a2, b1):
                    cur_len = math.hypot(b1[0] - a1[0], b1[1] - a1[1]) + math.hypot(b2[0] - a2[0], b2[1] - a2[1])
                    new_len = math.hypot(b2[0] - a1[0], b2[1] - a1[1]) + math.hypot(b1[0] - a2[0], b1[1] - a2[1])
                    if new_len <= cur_len * 1.28:
                        items[i]['bx'], items[j]['bx'] = items[j]['bx'], items[i]['bx']
                        items[i]['by'], items[j]['by'] = items[j]['by'], items[i]['by']
                        swapped = True
        if not swapped:
            break

    # Relax disc-disc collisions & keep discs comfortably clear of every ligand atom
    min_disc_dist = DISC_R * 2.0 + 14.0
    min_atom_dist = DISC_R + 34.0
    for _ in range(28):
        for i in range(n):
            for j in range(i + 1, n):
                dx = items[j]['bx'] - items[i]['bx']
                dy = items[j]['by'] - items[i]['by']
                d = math.hypot(dx, dy) or 0.01
                if d < min_disc_dist:
                    push = (min_disc_dist - d) * 0.52
                    ux, uy = dx / d, dy / d
                    items[i]['bx'] -= ux * push
                    items[i]['by'] -= uy * push
                    items[j]['bx'] += ux * push
                    items[j]['by'] += uy * push
        # Disc-to-other-line clearance: keep leader lines from passing behind another residue disc
        min_line_clear = DISC_R + 14.0
        for i in range(n):
            px, py = items[i]['bx'], items[i]['by']
            for j in range(n):
                if i == j:
                    continue
                ax, ay = items[j]['anchor']
                bx, by = items[j]['bx'], items[j]['by']
                sdx, sdy = bx - ax, by - ay
                l2 = sdx * sdx + sdy * sdy
                if l2 < 1e-4:
                    continue
                t = ((px - ax) * sdx + (py - ay) * sdy) / l2
                if 0.06 < t < 0.94:
                    qx, qy = ax + t * sdx, ay + t * sdy
                    odx, ody = px - qx, py - qy
                    od = math.hypot(odx, ody)
                    if od < min_line_clear:
                        if od < 1e-3:
                            ln = math.sqrt(l2)
                            ux, uy = -sdy / ln, sdx / ln
                        else:
                            ux, uy = odx / od, ody / od
                        push = (min_line_clear - od) * 0.55
                        items[i]['bx'] += ux * push
                        items[i]['by'] += uy * push
                        items[j]['bx'] -= ux * push * 0.45
                        items[j]['by'] -= uy * push * 0.45
        for c in items:
            for ax, ay in atom_pts:
                dx = c['bx'] - ax
                dy = c['by'] - ay
                d = math.hypot(dx, dy) or 0.01
                if d < min_atom_dist:
                    push = (min_atom_dist - d) * 0.65
                    c['bx'] += (dx / d) * push
                    c['by'] += (dy / d) * push

    callouts = []
    for c in items:
        callouts.append({
            'residue': c['residue'],
            'rname': c['rname'],
            'rnum': c['rnum'],
            'rchain': c['rchain'],
            'type': c['type'],
            'types': c['types'],
            'distance_angstrom': c['distance_angstrom'],
            'label': c['label'],
            'rows': c['rows'],
            'anchor': c['anchor'],
            'badge': [round(c['bx'], 1), round(c['by'], 1)],
            'bw': round(DISC_R * 2.0, 1),
            'bh': round(DISC_R * 2.0, 1),
            'r': DISC_R,
            'color': c['color'],
            'bg': c['bg'],
        })

    # Tight balanced auto-fit viewBox so the ligand & pocket fill the viewport cleanly
    xs = [p[0] for p in atom_pts] if atom_pts else [cx]
    ys = [p[1] for p in atom_pts] if atom_pts else [cy]
    min_x = min(xs) - 32.0
    max_x = max(xs) + 32.0
    min_y = min(ys) - 32.0
    max_y = max(ys) + 32.0
    for c in callouts:
        bx, by = c['badge']
        pad = DISC_R + 12.0
        min_x = min(min_x, bx - pad)
        max_x = max(max_x, bx + pad)
        min_y = min(min_y, by - pad)
        max_y = max(max_y, by + pad)

    vx = min_x - 18.0
    vy = min_y - 66.0
    vw = max(480.0, (max_x + 18.0) - vx)
    vh = max(380.0, (max_y + 52.0) - vy)
    actual_w = (max_x + 16.0) - vx
    if vw > actual_w:
        vx -= (vw - actual_w) / 2.0

    cut_txt = f' · Cutoff ≤ {cutoff_angstrom:.1f} Å' if cutoff_angstrom is not None else ''
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx:.1f} {vy:.1f} {vw:.1f} {vh:.1f}" width="{int(round(vw))}" height="{int(round(vh))}" role="img" aria-label="ProLIF 2D interaction diagram">',
        '<defs>'
        '<filter id="prolif-pill-shadow" x="-18%" y="-18%" width="136%" height="145%"><feDropShadow dx="0" dy="1.5" stdDeviation="1.8" flood-color="#0f172a" flood-opacity="0.10"/></filter>'
        '<marker id="prolif-arr-hbd" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 1.5 L9 5 L0 8.5 z" fill="#1565c0"/></marker>'
        '<marker id="prolif-arr-hba" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 1.5 L9 5 L0 8.5 z" fill="#00838f"/></marker>'
        '</defs>',
        f'<rect class="prolif-bg" x="{vx:.1f}" y="{vy:.1f}" width="{vw:.1f}" height="{vh:.1f}" fill="#ffffff"/>',
        f'<text x="{vx + 18:.1f}" y="{vy + 23:.1f}" font-family="system-ui,sans-serif" font-size="14.5" font-weight="700" fill="#1b2430">{escape(pose_name)} · Pose {pose_num}</text>',
        f'<text x="{vx + 18:.1f}" y="{vy + 39:.1f}" font-family="system-ui,sans-serif" font-size="11" fill="#52606d">ProLIF {escape(prolif_version)} · {len(interactions)} interaction(s) · {len(callouts)} residue(s){escape(cut_txt)}</text>',
        '<g class="prolif-highlights">',
    ]

    seen_halos = set()
    for c in callouts:
        for r in c['rows']:
            ax, ay = r['anchor']
            hkey = (ax, ay, r['color'])
            if hkey in seen_halos:
                continue
            seen_halos.add(hkey)
            rad = '5.5' if r['is_centroid'] else '9.0'
            svg.append(f'<circle cx="{ax}" cy="{ay}" r="{rad}" fill="{r["color"]}" fill-opacity="0.18"/>')
    svg.append('</g><g class="prolif-lines">')

    dist_labels_svg = []
    for idx, c in enumerate(callouts):
        bx, by = c['badge']
        m_rows = len(c['rows'])
        for r_i, r in enumerate(c['rows']):
            ax, ay = r['anchor']
            dx, dy = bx - ax, by - ay
            dist_px = math.hypot(dx, dy) or 1.0
            ux, uy = dx / dist_px, dy / dist_px
            px_u, py_u = -uy, ux

            # Slight perpendicular fan only when two specific lines share the same disc
            fan = (r_i - (m_rows - 1) / 2.0) * 6.5 if m_rows > 1 else 0.0
            start_pad = 4.5 if r['is_centroid'] else 11.0
            end_pad = DISC_R + 3.0
            if dist_px > start_pad + end_pad + 8.0:
                lx1 = round(ax + ux * start_pad, 2)
                ly1 = round(ay + uy * start_pad, 2)
                lx2 = round(bx - ux * end_pad + px_u * fan, 2)
                ly2 = round(by - uy * end_pad + py_u * fan, 2)
            else:
                lx1, ly1, lx2, ly2 = ax, ay, bx, by

            itype = r['type']
            marker_attr = ''
            if itype == 'HBDonor':
                sw, dash, op = '2.0', '5,3', '0.95'
                marker_attr = ' marker-end="url(#prolif-arr-hbd)"'
            elif itype == 'HBAcceptor':
                sw, dash, op = '2.0', '5,3', '0.95'
                marker_attr = ' marker-start="url(#prolif-arr-hba)"'
            elif itype in CENTROID_TYPES:
                sw, dash, op = '1.8', '5,3', '0.90'
            elif itype == 'Hydrophobic':
                sw, dash, op = '1.5', '3,3', '0.82'
            elif itype == 'VdWContact':
                sw, dash, op = '1.25', '2,3.5', '0.68'
            else:
                sw, dash, op = '1.7', '4,3', '0.88'

            line_id = f'l-{idx}-{r_i}'
            svg.append(
                f'<line class="prolif-line" data-idx="{idx}" data-line-id="{line_id}" data-type="{escape(itype)}" '
                f'data-residue="{escape(c["residue"])}" data-r="{end_pad:.1f}" data-fan="{fan:.1f}" '
                f'x1="{lx1}" y1="{ly1}" x2="{lx2}" y2="{ly2}" stroke="{r["color"]}" '
                f'stroke-width="{sw}" stroke-dasharray="{dash}" opacity="{op}"{marker_attr}/>'
            )

            # Collect on-line distance badge candidate for collision-free placement
            if itype != 'VdWContact' and r['dist_str']:
                t_mid = 0.50 if m_rows == 1 else (0.40 if r_i == 0 else 0.60)
                dtxt = f"{r['tag']} {r['dist_str']}" if m_rows > 1 else r['dist_str']
                dw = round(len(dtxt) * 5.2 + 10.0, 1)
                dist_labels_svg.append({
                    'idx': idx, 'line_id': line_id, 'itype': itype, 'color': r['color'],
                    'dtxt': dtxt, 'dw': dw, 'dh': 15.0,
                    'lx1': lx1, 'ly1': ly1, 'lx2': lx2, 'ly2': ly2,
                    't': t_mid,
                    'mx': lx1 + (lx2 - lx1) * t_mid,
                    'my': ly1 + (ly2 - ly1) * t_mid,
                })

    # Collision-free placement for distance pills (avoids stacked pills, discs, and ligand atoms)
    placed_pills: list[dict] = []
    for dp in dist_labels_svg:
        ldx, ldy = dp['lx2'] - dp['lx1'], dp['ly2'] - dp['ly1']
        llen = math.hypot(ldx, ldy) or 1.0
        nx, ny = -ldy / llen, ldx / llen
        t_cands = [dp['t'], 0.36, 0.64, 0.28, 0.72, 0.50]
        off_cands = [0.0, 11.0, -11.0, 19.0, -19.0]
        best_cand = (dp['mx'], dp['my'], dp['t'])
        best_pen = float('inf')
        for tc in t_cands:
            for off in off_cands:
                cx_p = dp['lx1'] + ldx * tc + nx * off
                cy_p = dp['ly1'] + ldy * tc + ny * off
                pen = abs(tc - dp['t']) * 18.0 + abs(off) * 1.4
                for op_item in placed_pills:
                    ox_ov = (dp['dw'] + op_item['dw']) * 0.5 + 4.0 - abs(cx_p - op_item['mx'])
                    oy_ov = (dp['dh'] + op_item['dh']) * 0.5 + 3.0 - abs(cy_p - op_item['my'])
                    if ox_ov > 0 and oy_ov > 0:
                        pen += 450.0 + ox_ov * oy_ov
                for c_disc in callouts:
                    dbx, dby = c_disc['badge']
                    dd = math.hypot(cx_p - dbx, cy_p - dby)
                    need = DISC_R + max(dp['dw'] * 0.35, 10.0)
                    if dd < need:
                        pen += (need - dd) * 28.0 + 180.0
                for aax, aay in atom_pts:
                    da = math.hypot(cx_p - aax, cy_p - aay)
                    if da < 16.0:
                        pen += (16.0 - da) * 14.0
                if pen < best_pen:
                    best_pen = pen
                    best_cand = (cx_p, cy_p, tc)
        dp['mx'], dp['my'], dp['t'] = best_cand
        placed_pills.append(dp)

    # Short AABB repulsion pass across all distance pills
    for _ in range(12):
        for i in range(len(placed_pills)):
            for j in range(i + 1, len(placed_pills)):
                a, b = placed_pills[i], placed_pills[j]
                ox_ov = (a['dw'] + b['dw']) * 0.5 + 3.5 - abs(a['mx'] - b['mx'])
                oy_ov = (a['dh'] + b['dh']) * 0.5 + 2.5 - abs(a['my'] - b['my'])
                if ox_ov > 0 and oy_ov > 0:
                    if oy_ov <= ox_ov:
                        sgn = -1.0 if a['my'] <= b['my'] else 1.0
                        a['my'] += sgn * oy_ov * 0.52
                        b['my'] -= sgn * oy_ov * 0.52
                    else:
                        sgn = -1.0 if a['mx'] <= b['mx'] else 1.0
                        a['mx'] += sgn * ox_ov * 0.52
                        b['mx'] -= sgn * ox_ov * 0.52

    dist_labels_rendered = [
        f'<g class="prolif-dist-lbl" data-idx="{dp["idx"]}" data-line-id="{dp["line_id"]}" data-type="{escape(dp["itype"])}" data-t="{dp["t"]:.2f}" transform="translate({dp["mx"]:.1f},{dp["my"]:.1f})">'
        f'<rect x="{-dp["dw"]/2:.1f}" y="-7.5" width="{dp["dw"]:.1f}" height="15" rx="7.5" fill="#ffffff" fill-opacity="0.94" stroke="{dp["color"]}" stroke-width="0.9"/>'
        f'<text x="0" y="3.2" text-anchor="middle" font-family="system-ui,sans-serif" font-size="9.0" font-weight="700" fill="{dp["color"]}">{escape(dp["dtxt"])}</text>'
        f'</g>'
        for dp in placed_pills
    ]

    svg.append('</g>')
    svg.append(f'<g class="prolif-ligand" transform="translate({ox:.1f},{oy:.1f})">{lig_inner}</g>')
    svg.append(f'<g class="prolif-dist-labels">{"".join(dist_labels_rendered)}</g>')
    svg.append('<g class="prolif-contacts">')
    for idx, c in enumerate(callouts):
        ax, ay = c['anchor']
        bx, by = c['badge']
        dist_attr = f"{c['distance_angstrom']:.2f}" if c['distance_angstrom'] is not None else ''
        types_csv = ','.join(c['types'])

        anchors_svg = []
        seen_anc = set()
        for r in c['rows']:
            rax, ray = r['anchor']
            akey = (rax, ray, r['is_centroid'])
            if akey in seen_anc:
                continue
            seen_anc.add(akey)
            if r['is_centroid']:
                anchors_svg.append(f'<circle class="prolif-anchor" cx="{rax}" cy="{ray}" r="3.4" fill="{r["color"]}" stroke="#ffffff" stroke-width="1.2"/>')
            else:
                anchors_svg.append(f'<circle class="prolif-anchor" cx="{rax}" cy="{ray}" r="8.2" fill="none" stroke="{r["color"]}" stroke-width="1.3" stroke-opacity="0.65"/>')

        # Secondary interaction ring indicator when a residue has 2+ specific interactions (e.g. PHE 726: pi-pi + Hyd)
        ring_extra = ''
        if len(c['rows']) > 1:
            sec_col = c['rows'][1]['color']
            ring_extra = f'<circle cx="0" cy="0" r="{DISC_R - 3.2:.1f}" fill="none" stroke="{sec_col}" stroke-width="1.3" stroke-dasharray="3,2.5" opacity="0.85"/>'

        sub_txt = f"{c['rchain']}:{c['rnum']}" if c['rchain'] else c['rnum']
        svg.append(
            f'<g class="prolif-contact" data-idx="{idx}" data-type="{escape(c["type"])}" '
            f'data-types="{escape(types_csv)}" data-residue="{escape(c["residue"])}" data-distance="{dist_attr}" '
            f'data-ax="{ax}" data-ay="{ay}" data-bx="{bx}" data-by="{by}" data-bw="{c["bw"]}" data-bh="{c["bh"]}">'
            f'{"".join(anchors_svg)}'
            f'<g class="prolif-badge" transform="translate({bx},{by})">'
            f'<circle cx="0" cy="0" r="{DISC_R:.1f}" fill="{c["bg"]}" stroke="{c["color"]}" stroke-width="1.8" filter="url(#prolif-pill-shadow)"/>'
            f'{ring_extra}'
            f'<text x="0" y="-2.5" text-anchor="middle" font-family="system-ui,sans-serif" font-size="11" font-weight="800" fill="#0f172a">{escape(c["rname"])}</text>'
            f'<text x="0" y="9.5" text-anchor="middle" font-family="system-ui,sans-serif" font-size="9.5" font-weight="600" fill="{c["color"]}">{escape(sub_txt)}</text>'
            f'</g></g>'
        )
    svg.append('</g>')

    used_types = sorted({t for c in callouts for t in c['types']})
    svg.append('<g class="prolif-legend">')
    lx, ly = vx + 18.0, vy + vh - 14.0
    for itype in used_types:
        item_w = len(itype) * 6.8 + 26.0
        if lx + item_w > vx + vw - 14.0:
            lx = vx + 18.0
            ly += 15.0
        col = INTERACTION_COLORS.get(itype, '#546e7a')
        svg.append(
            f'<g data-legend-type="{escape(itype)}">'
            f'<circle cx="{lx + 5:.1f}" cy="{ly - 4:.1f}" r="4.2" fill="{col}"/>'
            f'<text x="{lx + 14:.1f}" y="{ly:.1f}" font-family="system-ui,sans-serif" font-size="10.5" fill="#334e68">{escape(itype)}</text>'
            f'</g>'
        )
        lx += item_w
    svg.append('</g></svg>')

    return {
        'width': int(round(vw)),
        'height': int(round(vh)),
        'callout_count': len(callouts),
        'callouts': callouts,
        'svg': ''.join(svg),
    }


def _inline_vis_network(html: str) -> str:
    import re
    vis_js = Path(__file__).resolve().parent.parent / 'vendor' / 'vis-network' / 'vis-network.min.js'
    if not vis_js.is_file():
        return html
    js = re.sub(r'</script>', r'<\/script>', vis_js.read_text(encoding='utf-8', errors='replace'), flags=re.IGNORECASE)
    return re.sub(
        r'<script\b[^>]*\bsrc=[\x22\x27]https?://[^\x22\x27]*vis-network[^\x22\x27]*[\x22\x27][^>]*>\s*</script>',
        lambda _m: f'<script>{js}</script>',
        html,
        flags=re.IGNORECASE,
    )


def _build_lignetwork_html(fp, mol_h, frame_idx):
    try:
        from prolif.plotting.network import LigNetwork
        net = LigNetwork.from_fingerprint(
            fp, mol_h, kind='frame', frame=frame_idx, display_all=False
        )
        try:
            html = net._get_html(width='100%', height='100%')
        except TypeError:
            html = net._get_html()
        if isinstance(html, str) and html.strip():
            return _inline_vis_network(html), None
        return None, 'LigNetwork returned empty HTML'
    except Exception as exc:
        return None, f'{type(exc).__name__}: {exc}'


def _analyze_request(
    receptor: str,
    ligands: str,
    pose_index: int | None = None,
    no_diagrams: bool = False,
    max_poses: int | None = None,
    cutoff_angstrom: float | None = None,
) -> dict:
    import rdkit
    from rdkit import Chem, RDLogger
    import prolif as plf

    RDLogger.DisableLog('rdApp.*')

    raw_ligs = _load_ligands(Path(ligands), pose_index=pose_index)
    if pose_index is None and max_poses is not None and max_poses > 0:
        raw_ligs = raw_ligs[:max_poses]

    plf_ligs = []
    meta = []
    lig_mols_h = []
    for pose_num, name, mol in raw_ligs:
        mol_h = Chem.AddHs(mol, addCoords=True)
        lig_mols_h.append(mol_h)
        plf_ligs.append(plf.Molecule.from_rdkit(mol_h))
        meta.append((pose_num, name, mol_h))

    # Slice raw PDB text to pocket residues BEFORE RDKit parsing/AddHs (cuts 120s -> ~0.2s)
    slice_radius = max(7.5, (float(cutoff_angstrom) + 2.5) if cutoff_angstrom is not None else 7.5)
    pocket_pdb = _slice_pdb_text_for_ligands(Path(receptor), lig_mols_h, radius=slice_radius)
    pocket_rd, offset = _parse_receptor_pdb_block(pocket_pdb)
    prot = plf.Molecule.from_rdkit(pocket_rd)

    fp = plf.Fingerprint()
    fp.run_from_iterable(plf_ligs, prot, progress=False)

    prolif_ver = getattr(plf, '__version__', 'unknown')
    poses_out = []
    by_type = {}
    by_residue = {}

    for frame_idx, ifp in fp.ifp.items():
        pose_num, pose_name, mol_h = meta[frame_idx]
        interactions = []
        for (_lig_res, prot_res), itypes in ifp.items():
            orig_num = int(prot_res.number) - offset
            chain = prot_res.chain or ''
            res_label = format_canonical_residue(chain, str(prot_res.name), orig_num)
            for itype, entries in itypes.items():
                for entry in entries:
                    dist = round(float(entry['distance']), 3) if 'distance' in entry else None
                    if cutoff_angstrom is not None and dist is not None:
                        eff_cut = float(cutoff_angstrom) + (1.5 if str(itype) in CENTROID_TYPES else 0.0)
                        if dist > eff_cut:
                            continue
                    angle_val = None
                    for _ak in ('angle', 'DHA_angle', 'DHa_angle', 'plane_angle', 'normal_to_centroid_angle'):
                        if _ak in entry and isinstance(entry[_ak], (int, float)):
                            angle_val = round(float(entry[_ak]), 1)
                            break
                    indices = entry.get('parent_indices') or entry.get('indices') or {}
                    lig_atoms = [int(i) for i in indices.get('ligand', ())]
                    prot_atoms = [int(i) for i in indices.get('protein', ())]
                    interactions.append({
                        'residue': res_label,
                        'canonical_residue': res_label,
                        'residue_name': str(prot_res.name),
                        'residue_number': orig_num,
                        'chain': chain,
                        'type': str(itype),
                        'distance_angstrom': dist,
                        'angle_deg': angle_val,
                        'ligand_atoms': lig_atoms,
                        'protein_atoms': prot_atoms,
                    })
                    by_type[itype] = by_type.get(itype, 0) + 1
                    by_residue[res_label] = by_residue.get(res_label, 0) + 1

        interactions.sort(key=lambda x: (x['residue_number'], x['type'], x['distance_angstrom'] or 0.0))
        if no_diagrams:
            diagram_2d = None
        else:
            diagram_2d = _build_2d_diagram(
                mol_h, interactions, pose_num, pose_name, prolif_ver, cutoff_angstrom=cutoff_angstrom
            )
            lignet_html, lignet_err = _build_lignetwork_html(fp, mol_h, frame_idx)
            if lignet_html:
                diagram_2d['lignetwork_html'] = lignet_html
            elif lignet_err:
                diagram_2d['lignetwork_error'] = lignet_err
        poses_out.append({
            'pose': pose_num,
            'name': pose_name,
            'interaction_count': len(interactions),
            'unique_residue_count': len({x['residue'] for x in interactions}),
            'interactions': interactions,
            'diagram_2d': diagram_2d,
        })

    return {
        'prolif_version': prolif_ver,
        'rdkit_version': getattr(rdkit, '__version__', 'unknown'),
        'python_version': sys.version.split()[0],
        'distances_unit': 'Angstrom',
        'cutoff_angstrom': cutoff_angstrom,
        'residue_offset_applied': offset,
        'pose_count': len(poses_out),
        'poses': poses_out,
        'summary': {
            'by_type': dict(sorted(by_type.items(), key=lambda kv: (-kv[1], kv[0]))),
            'by_residue': dict(sorted(by_residue.items(), key=lambda kv: (-kv[1], kv[0]))),
        },
    }


def _run_daemon() -> int:
    from rdkit import RDLogger
    import prolif as plf  # noqa: F401
    RDLogger.DisableLog('rdApp.*')
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            data = _analyze_request(
                receptor=str(req['receptor']),
                ligands=str(req['ligands']),
                pose_index=req.get('pose_index'),
                no_diagrams=bool(req.get('no_diagrams', False)),
                max_poses=req.get('max_poses'),
                cutoff_angstrom=req.get('cutoff_angstrom'),
            )
            resp = {'ok': True, 'data': data}
        except Exception as exc:
            resp = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}
        sys.stdout.write(json.dumps(resp, separators=(',', ':')) + '\n')
        sys.stdout.flush()
    return 0


def main():
    if '--daemon' in sys.argv:
        raise SystemExit(_run_daemon())
    parser = argparse.ArgumentParser(description='Isolated ProLIF interaction analyzer')
    parser.add_argument('--receptor', required=True)
    parser.add_argument('--ligands', required=True)
    parser.add_argument('--pose-index', type=int, default=None)
    parser.add_argument('--no-diagrams', action='store_true')
    parser.add_argument('--max-poses', type=int, default=None)
    parser.add_argument('--cutoff', type=float, default=None)
    args = parser.parse_args()

    result = _analyze_request(
        receptor=args.receptor,
        ligands=args.ligands,
        pose_index=args.pose_index,
        no_diagrams=args.no_diagrams,
        max_poses=args.max_poses,
        cutoff_angstrom=args.cutoff,
    )
    sys.stdout.write(json.dumps(result, separators=(',', ':')))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        sys.stderr.write(f'{type(exc).__name__}: {exc}\n')
        sys.exit(1)
