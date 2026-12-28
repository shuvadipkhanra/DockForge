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
    'VdWContact': '#78909c',
}


INTERACTION_ABBR = {
    'HBDonor': 'HBD', 'HBAcceptor': 'HBA', 'Hydrophobic': 'Hyd',
    'PiStacking': 'π-π', 'PiCation': 'π-Cat', 'CationPi': 'π-Cat',
    'Anionic': 'Anion', 'Cationic': 'Cat', 'Halogen': 'Hal',
    'MetalAcceptor': 'Metal', 'MetalDonor': 'Metal', 'VdWContact': 'VdW',
}

def _load_receptor(path: Path):
    from rdkit import Chem

    raw = gzip.open(path, 'rb').read().decode('utf-8', errors='replace') if path.name.lower().endswith('.gz') else path.read_text(encoding='utf-8', errors='replace')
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


def _build_2d_diagram(mol_h, interactions: list[dict], pose_num: int, pose_name: str, prolif_version: str) -> dict:
    """Compute a publication-grade 2D RDKit ligand + ProLIF contact diagram (800x600 SVG)."""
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

    # Strip 3D docked conformer and compute flat publication-grade 2D coordinates
    mol2d.RemoveAllConformers()
    if hasattr(rdDepictor, 'SetPreferCoordGen'):
        rdDepictor.SetPreferCoordGen(True)
    rdDepictor.Compute2DCoords(mol2d)
    try:
        rdMolDraw2D.PrepareMolForDrawing(mol2d, wedgeBonds=True, kekulize=True)
    except Exception:
        rdMolDraw2D.PrepareMolForDrawing(mol2d, wedgeBonds=True, kekulize=False)

    W, H = 800.0, 600.0
    lig_w, lig_h = 390, 270
    ox, oy = (W - lig_w) / 2.0, 150.0
    cx, cy = ox + lig_w / 2.0, oy + lig_h / 2.0

    drawer = rdMolDraw2D.MolDraw2DSVG(lig_w, lig_h)
    opts = drawer.drawOptions()
    opts.clearBackground = False
    opts.padding = 0.08
    drawer.DrawMolecule(mol2d)
    drawer.FinishDrawing()
    raw_lig = drawer.GetDrawingText()
    m_inner = re.search(r'<svg[^>]*>(.*)</svg>', raw_lig, flags=re.DOTALL)
    lig_inner = re.sub(r'<!--.*?-->', '', m_inner.group(1), flags=re.DOTALL).strip() if m_inner else ''

    atom_xy = {}
    for idx in range(mol2d.GetNumAtoms()):
        pt = drawer.GetDrawCoords(idx)
        atom_xy[idx] = (round(ox + pt.x, 2), round(oy + pt.y, 2))

    # Keep shortest distance per (residue, type), prioritizing non-VdW contacts
    grouped = {}
    for item in interactions:
        key = (item['residue'], item['type'])
        prev = grouped.get(key)
        if prev is None or (item['distance_angstrom'] or 99.0) < (prev['distance_angstrom'] or 99.0):
            grouped[key] = item
    unique_contacts = sorted(
        grouped.values(),
        key=lambda x: (x['type'] == 'VdWContact', x['residue_number'], x['type']),
    )[:32]

    # Anchor each contact to its heavy atom and sort by polar angle to reduce line crossings
    items = []
    for item in unique_contacts:
        anchor_idx = None
        for a in item.get('ligand_atoms', []):
            anchor_idx = orig_to_2d.get(a)
            if anchor_idx is None:
                anchor_idx = orig_to_2d.get(h_to_heavy.get(a))
            if anchor_idx is not None:
                break
        ax, ay = atom_xy.get(anchor_idx, (cx, cy))
        theta = math.atan2(ay - cy, ax - cx)
        dist_str = f"{item['distance_angstrom']:.2f} Å" if item['distance_angstrom'] is not None else ''
        tag = INTERACTION_ABBR.get(item['type'], item['type'][:4])
        label = f"{item['residue']} · {tag} {dist_str}" if dist_str else f"{item['residue']} · {tag}"
        bw = round(max(92.0, len(label) * 6.6 + 20.0), 1)
        items.append({
            'residue': item['residue'],
            'type': item['type'],
            'distance_angstrom': item['distance_angstrom'],
            'label': label,
            'color': INTERACTION_COLORS.get(item['type'], '#546e7a'),
            'anchor': [ax, ay],
            'theta': theta,
            'bw': bw,
        })
    items.sort(key=lambda c: c['theta'])

    # Enforce minimum angular separation around the perimeter
    n = len(items)
    if n > 1:
        angles = [c['theta'] for c in items]
        min_gap = min(0.28, (2.0 * math.pi) / max(n, 1) * 0.85)
        for _ in range(12):
            for i in range(n):
                j = (i + 1) % n
                diff = angles[j] - angles[i]
                if j == 0:
                    diff += 2.0 * math.pi
                if diff < min_gap:
                    push = (min_gap - diff) * 0.5
                    angles[i] -= push
                    angles[j] += push
        for c, ang in zip(items, angles):
            c['theta'] = ang

    # Place badges on outer ellipse and relax vertical collisions
    rx, ry = 315.0, 198.0
    for c in items:
        bx = cx + rx * math.cos(c['theta'])
        by = cy + ry * math.sin(c['theta'])
        c['bx'] = max(c['bw'] / 2.0 + 12.0, min(W - c['bw'] / 2.0 - 12.0, bx))
        c['by'] = max(78.0, min(H - 68.0, by))

    for _ in range(10):
        for i in range(n):
            for j in range(i + 1, n):
                ci, cj = items[i], items[j]
                dx = abs(ci['bx'] - cj['bx'])
                dy = cj['by'] - ci['by']
                min_x = (ci['bw'] + cj['bw']) / 2.0 + 6.0
                min_y = 30.0
                if dx < min_x and abs(dy) < min_y:
                    shift = (min_y - abs(dy)) * 0.52
                    sgn = 1.0 if dy >= 0 else -1.0
                    ci['by'] = max(78.0, min(H - 68.0, ci['by'] - sgn * shift))
                    cj['by'] = max(78.0, min(H - 68.0, cj['by'] + sgn * shift))

    callouts = []
    for c in items:
        callouts.append({
            'residue': c['residue'],
            'type': c['type'],
            'distance_angstrom': c['distance_angstrom'],
            'label': c['label'],
            'anchor': c['anchor'],
            'badge': [round(c['bx'], 1), round(c['by'], 1)],
            'bw': c['bw'],
            'color': c['color'],
        })

    # Build clean standalone SVG with semantic groups for interactivity
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(W)} {int(H)}" width="{int(W)}" height="{int(H)}" role="img" aria-label="ProLIF 2D interaction diagram">',
        f'<rect class="prolif-bg" x="0" y="0" width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
        f'<text x="24" y="30" font-family="system-ui,sans-serif" font-size="16" font-weight="700" fill="#1b2430">{escape(pose_name)} · Pose {pose_num}</text>',
        f'<text x="24" y="49" font-family="system-ui,sans-serif" font-size="12" fill="#52606d">ProLIF {escape(prolif_version)} · {len(interactions)} interaction(s) · Distances in Å</text>',
        '<g class="prolif-lines">',
    ]
    for idx, c in enumerate(callouts):
        ax, ay = c['anchor']
        bx, by = c['badge']
        svg.append(
            f'<line class="prolif-line" data-idx="{idx}" data-type="{escape(c["type"])}" '
            f'x1="{ax}" y1="{ay}" x2="{bx}" y2="{by}" stroke="{c["color"]}" stroke-width="1.6" stroke-dasharray="5,4" opacity="0.82"/>'
        )
    svg.append('</g>')
    svg.append(f'<g class="prolif-ligand" transform="translate({ox:.1f},{oy:.1f})">{lig_inner}</g>')
    svg.append('<g class="prolif-contacts">')
    for idx, c in enumerate(callouts):
        ax, ay = c['anchor']
        bx, by = c['badge']
        bw = c['bw']
        dist_attr = f"{c['distance_angstrom']:.2f}" if c['distance_angstrom'] is not None else ''
        svg.append(
            f'<g class="prolif-contact" data-idx="{idx}" data-type="{escape(c["type"])}" '
            f'data-residue="{escape(c["residue"])}" data-distance="{dist_attr}" '
            f'data-ax="{ax}" data-ay="{ay}" data-bx="{bx}" data-by="{by}" data-bw="{bw}">'
            f'<circle class="prolif-anchor" cx="{ax}" cy="{ay}" r="3.4" fill="{c["color"]}" stroke="#ffffff" stroke-width="1.2"/>'
            f'<g class="prolif-badge" transform="translate({bx},{by})">'
            f'<rect x="{-bw/2:.1f}" y="-13" width="{bw:.1f}" height="26" rx="13" fill="#ffffff" stroke="{c["color"]}" stroke-width="1.8"/>'
            f'<text x="0" y="4" text-anchor="middle" font-family="system-ui,sans-serif" font-size="11.5" font-weight="600" fill="{c["color"]}">{escape(c["label"])}</text>'
            f'</g></g>'
        )
    svg.append('</g>')

    # Multi-row auto-wrapping legend
    used_types = sorted({c['type'] for c in callouts})
    svg.append('<g class="prolif-legend">')
    lx, ly = 24.0, H - 34.0
    for itype in used_types:
        item_w = len(itype) * 6.8 + 28.0
        if lx + item_w > W - 20.0:
            lx = 24.0
            ly += 18.0
        col = INTERACTION_COLORS.get(itype, '#546e7a')
        svg.append(
            f'<g data-legend-type="{escape(itype)}">'
            f'<circle cx="{lx + 5:.1f}" cy="{ly - 4:.1f}" r="4.5" fill="{col}"/>'
            f'<text x="{lx + 14:.1f}" y="{ly:.1f}" font-family="system-ui,sans-serif" font-size="11" fill="#334e68">{escape(itype)}</text>'
            f'</g>'
        )
        lx += item_w
    svg.append('</g></svg>')

    return {
        'width': int(W),
        'height': int(H),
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


def main():
    parser = argparse.ArgumentParser(description='Isolated ProLIF interaction analyzer')
    parser.add_argument('--receptor', required=True)
    parser.add_argument('--ligands', required=True)
    parser.add_argument('--pose-index', type=int, default=None)
    parser.add_argument('--no-diagrams', action='store_true')
    parser.add_argument('--max-poses', type=int, default=None)
    args = parser.parse_args()

    from rdkit import Chem, RDLogger
    import prolif as plf

    RDLogger.DisableLog('rdApp.*')

    rec_rd, offset = _load_receptor(Path(args.receptor))
    prot = plf.Molecule.from_rdkit(rec_rd)

    raw_ligs = _load_ligands(Path(args.ligands), pose_index=args.pose_index)
    if args.pose_index is None and args.max_poses is not None and args.max_poses > 0:
        raw_ligs = raw_ligs[:args.max_poses]
    plf_ligs = []
    meta = []
    for pose_num, name, mol in raw_ligs:
        mol_h = Chem.AddHs(mol, addCoords=True)
        plf_ligs.append(plf.Molecule.from_rdkit(mol_h))
        meta.append((pose_num, name, mol_h))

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
                    angle_val = None
                    for _ak in ('angle', 'DHA_angle', 'DHa_angle', 'plane_angle', 'normal_to_centroid_angle'):
                        if _ak in entry and isinstance(entry[_ak], (int, float)):
                            angle_val = round(float(entry[_ak]), 1); break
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
        if args.no_diagrams:
            diagram_2d = None
        else:
            diagram_2d = _build_2d_diagram(mol_h, interactions, pose_num, pose_name, prolif_ver)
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

    import rdkit
    result = {
        'prolif_version': prolif_ver,
        'rdkit_version': getattr(rdkit, '__version__', 'unknown'),
        'python_version': sys.version.split()[0],
        'distances_unit': 'Angstrom',
        'residue_offset_applied': offset,
        'pose_count': len(poses_out),
        'poses': poses_out,
        'summary': {
            'by_type': dict(sorted(by_type.items(), key=lambda kv: (-kv[1], kv[0]))),
            'by_residue': dict(sorted(by_residue.items(), key=lambda kv: (-kv[1], kv[0]))),
        },
    }
    sys.stdout.write(json.dumps(result, separators=(',', ':')))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        sys.stderr.write(f'{type(exc).__name__}: {exc}\n')
        sys.exit(1)
