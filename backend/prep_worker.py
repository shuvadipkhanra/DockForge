"""Isolated Protein & Ligand Preparation worker (runs inside dockforge-sci)."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

METALS_AND_COFACTORS = frozenset({
    'MG', 'MN', 'ZN', 'FE', 'FE2', 'CA', 'CU', 'CU1', 'CO', 'NI', 'NA', 'K',
    'HEM', 'HEC', 'HEA', 'FAD', 'FMN', 'NAD', 'NAI', 'NAP', 'NDP', 'ATP', 'ADP',
    'AMP', 'GTP', 'GDP', 'GMP', 'SAM', 'SAH', 'PLP', 'TPP', 'COA', 'ACO', 'B12',
    'SF4', 'FES', 'F3S', 'MO', 'W', 'V',
})
WATER_RESNAMES = frozenset({'HOH', 'WAT', 'DOD', 'H2O', 'TIP', 'TIP3', 'SOL'})




def _parse_propka_pka_file(pka_text: str, ref_coords: list[tuple[float, float, float]] | None, pdb_text: str) -> list[dict]:
    """Parse PROPKA .pka summary section into structured per-residue pKa records."""
    rows: list[dict] = []
    in_summary = False
    for line in pka_text.splitlines():
        s = line.strip()
        if s.startswith('SUMMARY OF THIS PREDICTION'):
            in_summary = True
            continue
        if in_summary:
            if s.startswith('---'):
                if rows:
                    break
                continue
            if not s or s.startswith('Group'):
                continue
            parts = s.split()
            if len(parts) < 5:
                continue
            resname = parts[0].upper()
            if resname not in ('ASP', 'GLU', 'HIS', 'CYS', 'TYR', 'LYS', 'ARG', 'N+', 'C-'):
                continue
            try:
                resseq = parts[1]
                chain = parts[2]
                pka_val = float(parts[3].rstrip('*'))
                model_pka = float(parts[4].rstrip('*'))
            except ValueError:
                continue
            rows.append({
                'residue': f'{resname} {chain}:{resseq}',
                'resname': resname,
                'chain': chain,
                'resseq': resseq,
                'pka': round(pka_val, 2),
                'model_pka': round(model_pka, 2),
                'delta_pka': round(pka_val - model_pka, 2),
                'in_pocket': None,
            })

    # Annotate in_pocket (<= 8 A from reference ligand) and assigned protonation state from prepared PDB
    res_coords: dict[tuple[str, str], list[tuple[float, float, float]]] = {}
    res_h_names: dict[tuple[str, str], set[str]] = {}
    for ln in pdb_text.splitlines():
        if ln[:6].strip() != 'ATOM' or len(ln) < 54:
            continue
        ch = (ln[21:22].strip() or 'A')
        rseq = ln[22:26].strip()
        aname = ln[12:16].strip().upper()
        elem = ln[76:78].strip().upper() if len(ln) >= 78 else ''
        if elem == 'H' or aname.startswith('H'):
            res_h_names.setdefault((ch, rseq), set()).add(aname)
        elif ref_coords:
            try:
                res_coords.setdefault((ch, rseq), []).append((float(ln[30:38]), float(ln[38:46]), float(ln[46:54])))
            except ValueError:
                pass

    for r in rows:
        key = (r['chain'], r['resseq'])
        if ref_coords and key in res_coords:
            dmin = min(_min_dist_to_coords(pt, ref_coords) for pt in res_coords[key])
            r['in_pocket'] = bool(dmin <= 8.0)
            r['min_dist'] = round(dmin, 2)
        hs = res_h_names.get(key, set())
        rn = r['resname']
        if rn == 'HIS':
            has_d = 'HD1' in hs
            has_e = 'HE2' in hs
            r['assigned_state'] = 'HIP (+1)' if (has_d and has_e) else ('HID (0)' if has_d else ('HIE (0)' if has_e else 'HIS'))
        elif rn == 'ASP':
            r['assigned_state'] = 'ASH (0)' if ('HD1' in hs or 'HD2' in hs) else 'ASP (-1)'
        elif rn == 'GLU':
            r['assigned_state'] = 'GLH (0)' if ('HE1' in hs or 'HE2' in hs) else 'GLU (-1)'
        elif rn == 'LYS':
            hz = sum(1 for h in hs if h.startswith('HZ'))
            r['assigned_state'] = 'LYS (+1)' if hz >= 3 else 'LYN (0)'
        elif rn == 'CYS':
            r['assigned_state'] = 'CYS (0)' if ('HG' in hs) else 'CYM (-1)'
        elif rn == 'TYR':
            r['assigned_state'] = 'TYR (0)' if ('HH' in hs) else 'TYM (-1)'
        elif rn == 'ARG':
            r['assigned_state'] = 'ARG (+1)'
        else:
            r['assigned_state'] = rn
    return rows


def _summarize_ionizable_states(pdb_text: str) -> dict:
    """Count protonation states of HIS/ASP/GLU/LYS directly from prepared PDB hydrogens."""
    res_map: dict[tuple[str, str, str], set[str]] = {}
    for ln in pdb_text.splitlines():
        if ln[:6].strip() != 'ATOM' or len(ln) < 26:
            continue
        rn = ln[17:20].strip().upper()
        if rn not in ('HIS', 'HID', 'HIE', 'HIP', 'ASP', 'ASH', 'GLU', 'GLH', 'LYS', 'LYN'):
            continue
        ch = ln[21:22].strip() or 'A'
        rseq = ln[22:26].strip()
        aname = ln[12:16].strip().upper()
        elem = ln[76:78].strip().upper() if len(ln) >= 78 else ''
        s = res_map.setdefault((ch, rseq, rn), set())
        if elem == 'H' or aname.startswith('H'):
            s.add(aname)
    counts = {'HIP': 0, 'HID': 0, 'HIE': 0, 'ASP_deprot': 0, 'ASP_prot': 0, 'GLU_deprot': 0, 'GLU_prot': 0, 'LYS_prot': 0, 'LYS_neut': 0}
    for (_, _, rn), hs in res_map.items():
        if rn in ('HIS', 'HID', 'HIE', 'HIP'):
            if 'HD1' in hs and 'HE2' in hs:
                counts['HIP'] += 1
            elif 'HD1' in hs:
                counts['HID'] += 1
            elif 'HE2' in hs:
                counts['HIE'] += 1
        elif rn in ('ASP', 'ASH'):
            if 'HD1' in hs or 'HD2' in hs:
                counts['ASP_prot'] += 1
            else:
                counts['ASP_deprot'] += 1
        elif rn in ('GLU', 'GLH'):
            if 'HE1' in hs or 'HE2' in hs:
                counts['GLU_prot'] += 1
            else:
                counts['GLU_deprot'] += 1
        elif rn in ('LYS', 'LYN'):
            if sum(1 for h in hs if h.startswith('HZ')) >= 3:
                counts['LYS_prot'] += 1
            else:
                counts['LYS_neut'] += 1
    return counts


def _check_capabilities() -> dict:
    caps = {}
    for mod in ('pdbfixer', 'pdb2pqr', 'propka', 'rdkit'):
        try:
            __import__(mod)
            caps[mod] = True
        except Exception:
            caps[mod] = False
    caps['obabel'] = bool(shutil.which('obabel'))
    return caps


def _extract_reference_coords(ref_text: str, ref_ext: str) -> list[tuple[float, float, float]]:
    if not ref_text or not ref_text.strip():
        return []
    try:
        from rdkit import Chem
        ext = (ref_ext or 'mol2').lower().lstrip('.')
        mol = None
        if ext == 'mol2':
            mol = Chem.MolFromMol2Block(ref_text, sanitize=False, removeHs=True)
        elif ext in ('sdf', 'mol'):
            mol = Chem.MolFromMolBlock(ref_text, sanitize=False, removeHs=True)
        elif ext == 'pdb':
            mol = Chem.MolFromPDBBlock(ref_text, sanitize=False, removeHs=True)
        if mol is not None and mol.GetNumConformers() > 0:
            conf = mol.GetConformer()
            return [
                (float(conf.GetAtomPosition(i).x), float(conf.GetAtomPosition(i).y), float(conf.GetAtomPosition(i).z))
                for i in range(mol.GetNumAtoms())
            ]
    except Exception:
        pass
    return []


def _min_dist_to_coords(pt: tuple[float, float, float], coords: list[tuple[float, float, float]]) -> float:
    x, y, z = pt
    best = float('inf')
    for cx, cy, cz in coords:
        d2 = (x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2
        if d2 < best:
            best = d2
    return math.sqrt(best) if best < float('inf') else float('inf')


def _preclean_pdb(
    pdb_text: str,
    *,
    remove_water: bool = True,
    keep_binding_site_waters: bool = False,
    water_cutoff: float = 5.0,
    remove_heterogens: bool = True,
    keep_metals_cofactors: bool = True,
    keep_hetatm_ids: list[str] | None = None,
    ref_coords: list[tuple[float, float, float]] | None = None,
) -> tuple[str, list[str], dict]:
    """Resolve altlocs, strip waters/buffer heterogens, and separate preserved cofactors/waters."""
    raw_lines = pdb_text.splitlines()
    # First pass: resolve altlocs per (record, chain, resseq, icode, atom_name) by highest occupancy
    best_altloc: dict[tuple, tuple[float, str]] = {}
    for line in raw_lines:
        rec = line[:6].strip()
        if rec not in ('ATOM', 'HETATM') or len(line) < 54:
            continue
        alt = line[16]
        if alt == ' ':
            continue
        key = (rec, line[21], line[22:27], line[12:16])
        try:
            occ = float(line[54:60])
        except ValueError:
            occ = 0.0
        prev = best_altloc.get(key)
        if prev is None or occ > prev[0] or (occ == prev[0] and alt < prev[1]):
            best_altloc[key] = (occ, alt)

    # Identify water residues within cutoff of reference ligand
    kept_water_keys: set[tuple[str, str]] = set()
    if keep_binding_site_waters and ref_coords:
        for line in raw_lines:
            if line[:6].strip() != 'HETATM' or len(line) < 54:
                continue
            resn = line[17:20].strip().upper()
            if resn not in WATER_RESNAMES:
                continue
            try:
                pt = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
            except ValueError:
                continue
            if _min_dist_to_coords(pt, ref_coords) <= water_cutoff:
                kept_water_keys.add((line[21], line[22:27]))

    protein_lines: list[str] = []
    preserved_het_lines: list[str] = []
    stats = {
        'altlocs_resolved': 0,
        'waters_removed': 0,
        'waters_kept': 0,
        'buffer_hetatms_removed': 0,
        'cofactors_kept': 0,
    }
    seen_waters_removed: set[tuple[str, str]] = set()
    seen_waters_kept: set[tuple[str, str]] = set()
    seen_het_removed: set[tuple[str, str, str]] = set()
    seen_cof_kept: set[tuple[str, str, str]] = set()
    explicit_keep_set: set[str] | None = (
        {str(x).strip().upper() for x in keep_hetatm_ids if str(x).strip()}
        if keep_hetatm_ids is not None else None
    )

    for line in raw_lines:
        rec = line[:6].strip()
        if rec in ('ATOM', 'HETATM') and len(line) >= 54:
            alt = line[16]
            if alt != ' ':
                key = (rec, line[21], line[22:27], line[12:16])
                chosen = best_altloc.get(key, (0.0, alt))[1]
                if alt != chosen:
                    stats['altlocs_resolved'] += 1
                    continue
                line = line[:16] + ' ' + line[17:]
            resn = line[17:20].strip().upper()
            chain = line[21]
            resseq = line[22:27]
            if rec == 'HETATM':
                if explicit_keep_set is not None:
                    c_norm = chain.strip() or 'A'
                    canon_id = f'{c_norm}:{resn}:{resseq.strip()}'.upper()
                    if canon_id in explicit_keep_set:
                        if resn in WATER_RESNAMES:
                            seen_waters_kept.add((chain, resseq))
                        else:
                            seen_cof_kept.add((resn, chain, resseq))
                        preserved_het_lines.append(line)
                    else:
                        if resn in WATER_RESNAMES:
                            seen_waters_removed.add((chain, resseq))
                        else:
                            seen_het_removed.add((resn, chain, resseq))
                    continue
                if resn in WATER_RESNAMES:
                    wkey = (chain, resseq)
                    if remove_water and wkey not in kept_water_keys:
                        seen_waters_removed.add(wkey)
                        continue
                    seen_waters_kept.add(wkey)
                    preserved_het_lines.append(line)
                    continue
                if remove_heterogens:
                    if keep_metals_cofactors and resn in METALS_AND_COFACTORS:
                        seen_cof_kept.add((resn, chain, resseq))
                        preserved_het_lines.append(line)
                    else:
                        seen_het_removed.add((resn, chain, resseq))
                    continue
                preserved_het_lines.append(line)
                continue
            protein_lines.append(line)
        elif rec in ('TER',):
            protein_lines.append(line)

    stats['waters_removed'] = len(seen_waters_removed)
    stats['waters_kept'] = len(seen_waters_kept)
    stats['buffer_hetatms_removed'] = len(seen_het_removed)
    stats['cofactors_kept'] = len(seen_cof_kept)
    cleaned_protein = '\n'.join(protein_lines) + '\nEND\n'
    return cleaned_protein, preserved_het_lines, stats


def _count_pdb_atoms(pdb_text: str) -> tuple[int, int]:
    heavy = 0
    hydrogens = 0
    for line in pdb_text.splitlines():
        if line[:6].strip() not in ('ATOM', 'HETATM'):
            continue
        elem = line[76:78].strip().upper() if len(line) >= 78 else ''
        if not elem:
            name = line[12:16].strip()
            elem = ''.join(ch for ch in name if ch.isalpha())[:1].upper()
        if elem == 'H':
            hydrogens += 1
        else:
            heavy += 1
    return heavy, hydrogens


def _merge_preserved_hetatms(pdb_text: str, preserved_het_lines: list[str]) -> str:
    if not preserved_het_lines:
        return pdb_text
    out_lines = [l for l in pdb_text.splitlines() if l.strip() != 'END']
    if out_lines and not out_lines[-1].startswith('TER'):
        out_lines.append('TER')
    out_lines.extend(preserved_het_lines)
    out_lines.append('END')
    return '\n'.join(out_lines) + '\n'


def prepare_receptor(payload: dict) -> dict:
    pdb_text = str(payload.get('receptor_pdb') or '')
    if not pdb_text.strip():
        raise ValueError('receptor_pdb is required')
    ph = max(1.0, min(13.0, float(payload.get('ph', 7.4))))
    remove_water = bool(payload.get('remove_water', True))
    keep_binding_site_waters = bool(payload.get('keep_binding_site_waters', False))
    water_cutoff = max(1.0, min(12.0, float(payload.get('water_cutoff', 5.0))))
    remove_heterogens = bool(payload.get('remove_heterogens', True))
    keep_metals_cofactors = bool(payload.get('keep_metals_cofactors', True))
    keep_hetatm_ids = payload.get('keep_hetatm_ids') if isinstance(payload.get('keep_hetatm_ids'), list) else None
    fix_missing_atoms = bool(payload.get('fix_missing_atoms', True))
    add_hydrogens = bool(payload.get('add_hydrogens', True))

    ref_coords = _extract_reference_coords(
        str(payload.get('reference_data') or ''),
        str(payload.get('reference_ext') or 'mol2'),
    )
    heavy_before, h_before = _count_pdb_atoms(pdb_text)

    cleaned_pdb, preserved_hets, stats = _preclean_pdb(
        pdb_text,
        remove_water=remove_water,
        keep_binding_site_waters=keep_binding_site_waters,
        water_cutoff=water_cutoff,
        remove_heterogens=remove_heterogens,
        keep_metals_cofactors=keep_metals_cofactors,
        keep_hetatm_ids=keep_hetatm_ids,
        ref_coords=ref_coords,
    )
    steps: list[str] = ['preclean_altlocs_waters_hetatms']
    warnings: list[str] = []
    repaired_atoms = 0
    nonstandard_replaced = 0
    current_pdb = cleaned_pdb

    # Step 2: Repair missing side-chain/heavy atoms via PDBFixer (without hallucinating missing loops)
    if fix_missing_atoms:
        try:
            import io
            from pdbfixer import PDBFixer
            from openmm.app import PDBFile

            fixer = PDBFixer(pdbfile=io.StringIO(current_pdb))
            fixer.findNonstandardResidues()
            nonstandard_replaced = len(fixer.nonstandardResidues)
            if nonstandard_replaced:
                fixer.replaceNonstandardResidues()
            fixer.missingResidues = {}
            fixer.findMissingAtoms()
            repaired_atoms = sum(len(v) for v in fixer.missingAtoms.values()) + sum(
                len(v) for v in fixer.missingTerminals.values()
            )
            fixer.addMissingAtoms()
            buf = io.StringIO()
            PDBFile.writeFile(fixer.topology, fixer.positions, buf, keepIds=True)
            current_pdb = buf.getvalue()
            steps.append('pdbfixer_missing_atoms')
        except Exception as exc:
            warnings.append(f'PDBFixer skipped: {str(exc)[:160]}')

    # Step 3: pH-aware protonation (PDB2PQR + PROPKA -> fallback PDBFixer -> fallback OpenBabel)
    protonation_method = 'none'
    propka_residues: list[dict] = []
    if add_hydrogens:
        protonated = False
        # 3a) PDB2PQR + PROPKA
        with tempfile.TemporaryDirectory(prefix='df_prep_rec_') as td:
            in_pdb = Path(td) / 'in.pdb'
            out_pqr = Path(td) / 'out.pqr'
            out_pdb = Path(td) / 'out.pdb'
            in_pdb.write_text(current_pdb, encoding='utf-8')
            try:
                res = subprocess.run(
                    [
                        sys.executable, '-m', 'pdb2pqr',
                        '--ff=AMBER',
                        '--titration-state-method=propka',
                        f'--with-ph={ph:.2f}',
                        '--keep-chain',
                        '--drop-water',
                        '--pdb-output', str(out_pdb),
                        str(in_pdb),
                        str(out_pqr),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                    shell=False,
                )
                if res.returncode == 0 and out_pdb.exists() and out_pdb.stat().st_size > 100:
                    cand = out_pdb.read_text(encoding='utf-8', errors='replace')
                    _, h_cand = _count_pdb_atoms(cand)
                    if h_cand > 0:
                        current_pdb = cand
                        protonation_method = f'pdb2pqr_propka_ph{ph:.1f}'
                        steps.append(protonation_method)
                        protonated = True
                        for pka_cand in sorted(Path(td).glob('*.pka')):
                            try:
                                propka_residues = _parse_propka_pka_file(
                                    pka_cand.read_text(encoding='utf-8', errors='replace'),
                                    ref_coords,
                                    current_pdb,
                                )
                                break
                            except Exception:
                                pass
            except Exception as exc:
                warnings.append(f'PDB2PQR/PROPKA fallback triggered: {str(exc)[:140]}')

        # 3b) Fallback: PDBFixer.addMissingHydrogens(pH)
        if not protonated:
            try:
                import io
                from pdbfixer import PDBFixer
                from openmm.app import PDBFile

                fixer = PDBFixer(pdbfile=io.StringIO(current_pdb))
                fixer.addMissingHydrogens(ph)
                buf = io.StringIO()
                PDBFile.writeFile(fixer.topology, fixer.positions, buf, keepIds=True)
                cand = buf.getvalue()
                _, h_cand = _count_pdb_atoms(cand)
                if h_cand > 0:
                    current_pdb = cand
                    protonation_method = f'pdbfixer_ph{ph:.1f}'
                    steps.append(protonation_method)
                    protonated = True
            except Exception as exc:
                warnings.append(f'PDBFixer protonation skipped: {str(exc)[:140]}')

        # 3c) Fallback: OpenBabel -p <ph>
        if not protonated and shutil.which('obabel'):
            try:
                res = subprocess.run(
                    ['obabel', '-ipdb', '-opdb', '-p', f'{ph:.2f}'],
                    input=current_pdb,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                    shell=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    current_pdb = res.stdout
                    protonation_method = f'obabel_ph{ph:.1f}'
                    steps.append(protonation_method)
                    protonated = True
            except Exception as exc:
                warnings.append(f'OpenBabel protonation skipped: {str(exc)[:140]}')

        if not protonated:
            warnings.append('Could not add hydrogens with any available protonation backend.')

    final_pdb = _merge_preserved_hetatms(current_pdb, preserved_hets)
    heavy_after, h_after = _count_pdb_atoms(final_pdb)
    stats.update({
        'ph': ph,
        'repaired_atoms': repaired_atoms,
        'nonstandard_replaced': nonstandard_replaced,
        'heavy_atoms_before': heavy_before,
        'heavy_atoms_after': heavy_after,
        'hydrogens_before': h_before,
        'hydrogens_after': h_after,
        'protonation_method': protonation_method,
        'ionizable_summary': _summarize_ionizable_states(final_pdb),
        'propka_residues': propka_residues[:120],
    })
    return {
        'prepared_pdb': final_pdb,
        'stats': stats,
        'steps': steps,
        'warnings': warnings,
    }



def _extract_pdb_ligand_resname(pdb_text: str) -> str | None:
    """Extract the primary 3-letter HETATM/ATOM residue code from a single-ligand PDB block."""
    skip = {'HOH', 'WAT', 'DOD', 'UNL', 'UNK', 'LIG', 'MOL', 'DRG', 'INH', 'ACE', 'NME'}
    counts: dict[str, int] = {}
    for line in pdb_text.splitlines():
        if line.startswith(('HETATM', 'ATOM  ')) and len(line) >= 20:
            res = line[17:20].strip().upper()
            if res and res not in skip:
                counts[res] = counts.get(res, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda kv: kv[1])[0]


def _fetch_rcsb_ccd_smiles(resname: str) -> str | None:
    """Fetch & locally cache official RCSB CCD canonical SMILES for a 3-letter PDB ligand code."""
    import json as _json
    import urllib.request
    cache_dir = Path.home() / '.cache' / 'dockforge'
    cache_file = cache_dir / 'ccd_smiles.json'
    cache: dict[str, str] = {}
    try:
        if cache_file.exists():
            cache = _json.loads(cache_file.read_text(encoding='utf-8'))
            if resname in cache and cache[resname]:
                return cache[resname]
    except Exception:
        cache = {}

    url = f'https://data.rcsb.org/rest/v1/core/chemcomp/{resname}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'DockForge/1.3'})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = _json.loads(resp.read().decode('utf-8', errors='replace'))
        desc = data.get('rcsb_chem_comp_descriptor') or {}
        smi = desc.get('smilesstereo') or desc.get('smiles') or ''
        if not smi:
            for item in (data.get('pdbx_chem_comp_descriptor') or []):
                if isinstance(item, dict) and item.get('type') in ('SMILES_CANONICAL', 'SMILES') and item.get('descriptor'):
                    smi = str(item['descriptor']).strip()
                    break
        if smi:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache[resname] = smi
                cache_file.write_text(_json.dumps(cache, indent=2), encoding='utf-8')
            except Exception:
                pass
            return smi
    except Exception:
        return None
    return None


def _template_pdb_from_rcsb_ccd(pdb_text: str):
    """Tier-0 Maestro-style bond-order perception using official RCSB CCD SMILES template."""
    from rdkit import Chem
    from rdkit.Chem import AllChem
    resname = _extract_pdb_ligand_resname(pdb_text)
    if not resname:
        return None
    smi = _fetch_rcsb_ccd_smiles(resname)
    if not smi:
        return None
    tpl = Chem.MolFromSmiles(smi)
    if tpl is None:
        return None
    pdb_mol = Chem.MolFromPDBBlock(pdb_text, sanitize=False, removeHs=True)
    if pdb_mol is None:
        return None
    try:
        tpl_noh = Chem.RemoveHs(tpl)
        templated = AllChem.AssignBondOrdersFromTemplate(tpl_noh, pdb_mol)
        if templated is not None:
            Chem.SanitizeMol(templated)
            if templated.GetNumConformers() > 0:
                Chem.AssignStereochemistryFrom3D(templated, replaceExistingTags=True)
            templated.SetProp('_Name', resname)
            templated.SetProp('_DockForge_BondOrderSource', f'rcsb_ccd:{resname}')
            return templated
    except Exception:
        return None
    return None


def _load_ligands(text: str, ext: str):
    from rdkit import Chem

    e = (ext or 'sdf').lower().lstrip('.')
    mols = []
    if e in ('sdf', 'mol'):
        suppl = Chem.SDMolSupplier()
        suppl.SetData(text, sanitize=True, removeHs=False)
        for m in suppl:
            if m is not None:
                mols.append(m)
        if not mols:
            m = Chem.MolFromMolBlock(text, sanitize=False, removeHs=False)
            if m is not None:
                try:
                    Chem.SanitizeMol(m)
                except Exception:
                    m.UpdatePropertyCache(strict=False)
                mols.append(m)
    elif e == 'pdb':
        # Tier 0: Exact crystallographic bond orders from RCSB CCD template (Maestro-style)
        ccd_mol = _template_pdb_from_rcsb_ccd(text)
        if ccd_mol is not None:
            mols.append(ccd_mol)
        # Tier 1: OpenBabel 3D bond-order perception (fallback for custom/offline ligands)
        obabel_bin = shutil.which('obabel') if not mols else None
        if obabel_bin:
            try:
                res = subprocess.run(
                    [obabel_bin, '-ipdb', '-osdf'],
                    input=text,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                    shell=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    suppl = Chem.SDMolSupplier()
                    suppl.SetData(res.stdout, sanitize=True, removeHs=False)
                    for om in suppl:
                        if om is not None:
                            mols.append(om)
            except Exception:
                pass
        if not mols:
            # Fallback: RDKit 3D bond-order perception (rdDetermineBonds)
            m_raw = Chem.MolFromPDBBlock(text, sanitize=False, removeHs=False)
            if m_raw is not None:
                try:
                    from rdkit.Chem import rdDetermineBonds
                    det = Chem.Mol(m_raw)
                    rdDetermineBonds.DetermineBondOrders(det, charge=0)
                    Chem.SanitizeMol(det)
                    mols.append(det)
                except Exception:
                    try:
                        Chem.SanitizeMol(m_raw)
                    except Exception:
                        m_raw.UpdatePropertyCache(strict=False)
                    mols.append(m_raw)
    elif e == 'mol2':
        m = Chem.MolFromMol2Block(text, sanitize=True, removeHs=False)
        if m is not None:
            mols.append(m)
        else:
            obabel_bin = shutil.which('obabel')
            if obabel_bin:
                try:
                    res = subprocess.run(
                        [obabel_bin, '-imol2', '-osdf'],
                        input=text,
                        capture_output=True,
                        text=True,
                        timeout=30,
                        check=False,
                        shell=False,
                    )
                    if res.returncode == 0 and res.stdout.strip():
                        suppl = Chem.SDMolSupplier()
                        suppl.SetData(res.stdout, sanitize=True, removeHs=False)
                        for om in suppl:
                            if om is not None:
                                mols.append(om)
                except Exception:
                    pass
            if not mols:
                m = Chem.MolFromMol2Block(text, sanitize=False, removeHs=False)
                if m is not None:
                    m.UpdatePropertyCache(strict=False)
                    mols.append(m)
    elif e in ('smi', 'smiles', 'txt'):
        for idx, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if not s or s.startswith('#'):
                continue
            parts = s.split()
            m = Chem.MolFromSmiles(parts[0])
            if m is not None:
                m.SetProp('_Name', parts[1] if len(parts) > 1 else f'ligand_{idx}')
                mols.append(m)
    return mols


def _is_3d(mol) -> bool:
    if mol.GetNumConformers() == 0:
        return False
    conf = mol.GetConformer()
    zs = [abs(conf.GetAtomPosition(i).z) for i in range(mol.GetNumAtoms())]
    return any(z > 1e-4 for z in zs)



def _has_planar_unsaturated_ring_bug(mol) -> bool:
    """Return True if a 3D molecule has all-single bonds despite containing a flat 5/6-membered ring."""
    from rdkit import Chem
    if mol is None or mol.GetNumConformers() == 0:
        return False
    has_multi = any(b.GetBondType() != Chem.BondType.SINGLE for b in mol.GetBonds())
    if has_multi:
        return False
    ri = mol.GetRingInfo()
    conf = mol.GetConformer()
    for ring in ri.AtomRings():
        if len(ring) not in (5, 6):
            continue
        pts = [conf.GetAtomPosition(i) for i in ring]
        cx = sum(pt.x for pt in pts) / len(pts)
        cy = sum(pt.y for pt in pts) / len(pts)
        cz = sum(pt.z for pt in pts) / len(pts)
        # Compute plane normal via first two edges from centroid
        v1 = (pts[0].x - cx, pts[0].y - cy, pts[0].z - cz)
        v2 = (pts[1].x - cx, pts[1].y - cy, pts[1].z - cz)
        nx = v1[1] * v2[2] - v1[2] * v2[1]
        ny = v1[2] * v2[0] - v1[0] * v2[2]
        nz = v1[0] * v2[1] - v1[1] * v2[0]
        nlen = (nx * nx + ny * ny + nz * nz) ** 0.5
        if nlen < 1e-6:
            continue
        nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
        max_dev = max(abs((pt.x - cx) * nx + (pt.y - cy) * ny + (pt.z - cz) * nz) for pt in pts)
        if max_dev < 0.12:
            return True
    return False


def _repair_bond_orders_from_3d(mol, obabel_bin: str | None):
    """Perceive missing double/aromatic bond orders from 3D coordinates via OpenBabel or rdDetermineBonds."""
    from rdkit import Chem
    name = mol.GetProp('_Name') if mol.HasProp('_Name') else ''
    no_h = Chem.RemoveHs(mol, sanitize=False)
    if obabel_bin:
        try:
            pdb_block = Chem.MolToPDBBlock(no_h)
            res = subprocess.run(
                [obabel_bin, '-ipdb', '-osdf'],
                input=pdb_block,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
                shell=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                fixed = Chem.MolFromMolBlock(res.stdout, sanitize=True, removeHs=False)
                if fixed is not None and any(b.GetBondType() != Chem.BondType.SINGLE for b in fixed.GetBonds()):
                    if name:
                        fixed.SetProp('_Name', name)
                    return fixed
        except Exception:
            pass
    try:
        from rdkit.Chem import rdDetermineBonds
        det = Chem.Mol(no_h)
        rdDetermineBonds.DetermineBondOrders(det, charge=0)
        Chem.SanitizeMol(det)
        if name:
            det.SetProp('_Name', name)
        return det
    except Exception:
        return mol


def _enforce_strict_valency(mol):
    """Sanitize strict valency and fix spurious protonation on amide nitrogens."""
    from rdkit import Chem
    rw = Chem.RWMol(mol)
    changed = False
    amide_n_pat = Chem.MolFromSmarts('[#7+;X4]-[CX3](=[OX1])')
    if amide_n_pat is not None:
        for match in rw.GetSubstructMatches(amide_n_pat):
            n_idx = match[0]
            atom = rw.GetAtomWithIdx(n_idx)
            # Remove one explicit H and reset formal charge to 0
            h_nbrs = [nb.GetIdx() for nb in atom.GetNeighbors() if nb.GetAtomicNum() == 1]
            if h_nbrs:
                rw.RemoveAtom(h_nbrs[0])
                atom.SetFormalCharge(0)
                changed = True
                break
    out = rw.GetMol() if changed else mol
    Chem.SanitizeMol(out)
    return out


def prepare_ligand(payload: dict) -> dict:
    from rdkit import Chem
    from rdkit.Chem import AllChem
    from rdkit.Chem.MolStandardize import rdMolStandardize

    lig_text = str(payload.get('ligand_data') or '')
    lig_ext = str(payload.get('ligand_ext') or 'sdf')
    if not lig_text.strip():
        raise ValueError('ligand_data is required')

    ph = max(1.0, min(13.0, float(payload.get('ph', 7.4))))
    desalt = bool(payload.get('desalt', True))
    standardize = bool(payload.get('standardize', True))
    protonate = bool(payload.get('protonate', True))
    generate_3d = bool(payload.get('generate_3d', False))
    minimize = bool(payload.get('minimize', False))

    mols = _load_ligands(lig_text, lig_ext)
    if not mols:
        raise ValueError(f'Could not parse ligand ({lig_ext}) with RDKit')

    lfc = rdMolStandardize.LargestFragmentChooser()
    obabel_bin = shutil.which('obabel')
    steps: list[str] = []
    warnings: list[str] = []
    out_blocks: list[str] = []
    salts_removed = 0
    embedded_count = 0
    minimized_count = 0
    total_heavy = 0
    total_h = 0
    formal_charges: list[int] = []
    ligand_records: list[dict] = []
    protonation_method = 'none'

    for idx, mol in enumerate(mols):
        name = mol.GetProp('_Name') if mol.HasProp('_Name') and mol.GetProp('_Name').strip() else f'ligand_{idx + 1}'
        had_3d = _is_3d(mol)
        if had_3d and _has_planar_unsaturated_ring_bug(mol):
            mol = _repair_bond_orders_from_3d(mol, obabel_bin)
            if 'repaired_3d_bond_orders' not in steps:
                steps.append('repaired_3d_bond_orders')

        if desalt:
            n_frags = len(Chem.GetMolFrags(mol))
            if n_frags > 1:
                mol = lfc.choose(mol)
                salts_removed += n_frags - 1
                if 'desalt_largest_fragment' not in steps:
                    steps.append('desalt_largest_fragment')

        if standardize:
            try:
                mol = rdMolStandardize.Cleanup(mol)
                if 'rdkit_standardize' not in steps:
                    steps.append('rdkit_standardize')
            except Exception as exc:
                warnings.append(f'{name}: standardization partial ({str(exc)[:100]})')

        # Protonation at physiological pH via OpenBabel -p <ph> (preserving 3D coords if present)
        if protonate:
            did_obabel = False
            if obabel_bin:
                try:
                    # Strip Hs before OpenBabel pH ionization so protonation is freshly assigned
                    mol_noh = Chem.RemoveHs(mol, sanitize=False)
                    mol_noh.SetProp('_Name', name)
                    sdf_in = Chem.MolToMolBlock(mol_noh)
                    res = subprocess.run(
                        [obabel_bin, '-isdf', '-osdf', '-p', f'{ph:.2f}'],
                        input=sdf_in,
                        capture_output=True,
                        text=True,
                        timeout=30,
                        check=False,
                        shell=False,
                    )
                    if res.returncode == 0 and res.stdout.strip():
                        m_ph = Chem.MolFromMolBlock(res.stdout, sanitize=True, removeHs=False)
                        if m_ph is not None:
                            mol = _enforce_strict_valency(m_ph)
                            protonation_method = f'obabel_ph{ph:.1f}'
                            if protonation_method not in steps:
                                steps.append(protonation_method)
                            did_obabel = True
                except Exception as exc:
                    warnings.append(f'{name}: OpenBabel pH fallback ({str(exc)[:100]})')
            if not did_obabel:
                mol = Chem.AddHs(mol, addCoords=had_3d)
                protonation_method = 'rdkit_addhs'
                if protonation_method not in steps:
                    steps.append(protonation_method)

        need_3d = generate_3d or not _is_3d(mol)
        if need_3d:
            mol = Chem.AddHs(mol, addCoords=False)
            params = AllChem.ETKDGv3()
            params.randomSeed = 42
            rc = AllChem.EmbedMolecule(mol, params)
            if rc != 0:
                rc = AllChem.EmbedMolecule(mol, randomSeed=42)
            if rc == 0:
                embedded_count += 1
                if 'etkdgv3_3d' not in steps:
                    steps.append('etkdgv3_3d')
                try:
                    if AllChem.MMFFHasAllMoleculeParams(mol):
                        AllChem.MMFFOptimizeMolecule(mol, mmffVariant='MMFF94s', maxIters=500)
                    else:
                        AllChem.UFFOptimizeMolecule(mol, maxIters=500)
                    minimized_count += 1
                    if 'mmff94s_minimize' not in steps:
                        steps.append('mmff94s_minimize')
                except Exception:
                    pass
            else:
                warnings.append(f'{name}: 3D embedding failed')
        elif minimize:
            try:
                if AllChem.MMFFHasAllMoleculeParams(mol):
                    AllChem.MMFFOptimizeMolecule(mol, mmffVariant='MMFF94s', maxIters=500)
                else:
                    AllChem.UFFOptimizeMolecule(mol, maxIters=500)
                minimized_count += 1
                if 'mmff94s_minimize' not in steps:
                    steps.append('mmff94s_minimize')
            except Exception as exc:
                warnings.append(f'{name}: minimization skipped ({str(exc)[:100]})')

        mol.SetProp('_Name', name)
        n_heavy_i = int(mol.GetNumHeavyAtoms())
        n_h_i = int(mol.GetNumAtoms() - n_heavy_i)
        fc_i = int(Chem.GetFormalCharge(mol))
        total_heavy += n_heavy_i
        total_h += n_h_i
        formal_charges.append(fc_i)
        if len(ligand_records) < 200:
            try:
                from rdkit.Chem import Descriptors, Lipinski, rdMolDescriptors
                mol_noh = Chem.RemoveHs(Chem.Mol(mol))
                ligand_records.append({
                    'name': name,
                    'net_charge': fc_i,
                    'heavy_atoms': n_heavy_i,
                    'hydrogens': n_h_i,
                    'mw': round(float(Descriptors.MolWt(mol_noh)), 2),
                    'clogp': round(float(Descriptors.MolLogP(mol_noh)), 2),
                    'tpsa': round(float(rdMolDescriptors.CalcTPSA(mol_noh)), 2),
                    'hbd': int(Lipinski.NumHDonors(mol_noh)),
                    'hba': int(Lipinski.NumHAcceptors(mol_noh)),
                    'rotatable_bonds': int(Lipinski.NumRotatableBonds(mol_noh)),
                    'smiles': Chem.MolToSmiles(mol_noh, isomericSmiles=True)[:240],
                })
            except Exception:
                ligand_records.append({'name': name, 'net_charge': fc_i, 'heavy_atoms': n_heavy_i, 'hydrogens': n_h_i})
        out_blocks.append(Chem.MolToMolBlock(mol) + '$$$$\n')

    return {
        'prepared_sdf': ''.join(out_blocks),
        'stats': {
            'ph': ph,
            'molecules_prepared': len(out_blocks),
            'salts_removed': salts_removed,
            'embedded_3d': embedded_count,
            'minimized': minimized_count,
            'heavy_atoms': total_heavy,
            'hydrogens': total_h,
            'formal_charges': formal_charges,
            'ligand_records': ligand_records,
            'protonation_method': protonation_method,
        },
        'steps': steps,
        'warnings': warnings,
    }


def main() -> int:
    payload = json.loads(sys.stdin.read())
    mode = str(payload.get('mode') or '').strip()
    if mode == 'status':
        print(json.dumps({'capabilities': _check_capabilities()}))
        return 0
    if mode == 'receptor':
        print(json.dumps(prepare_receptor(payload)))
        return 0
    if mode == 'ligand':
        print(json.dumps(prepare_ligand(payload)))
        return 0
    raise ValueError(f'Unknown prep mode: {mode}')


if __name__ == '__main__':
    raise SystemExit(main())
