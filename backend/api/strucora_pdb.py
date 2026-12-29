"""DockForge x Strucora ("Get PDB") transactional handoff, RCSB/UniProt/Name search, wwPDB validation, Ramachandran, B-factor & multi-structure support."""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
import statistics
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

router = APIRouter(tags=['strucora_pdb'])

_PDB_ID_RE = re.compile(r'^[0-9][A-Za-z0-9]{3}$')
_UNIPROT_RE = re.compile(r'^[A-Za-z0-9_-]{4,20}$')
_RE465 = re.compile(r'^REMARK 465\s+(?:(\d+)\s+)?([A-Z0-9]{3})\s+(\S)\s*(-?\d+)(\S?)\s*$')
_RE470 = re.compile(r'^REMARK 470\s+(?:(\d+)\s+)?([A-Z0-9]{3})\s+(\S)\s*(-?\d+)(\S?)\s+(.+?)\s*$')
_SESSION_TTL_SEC = 1800.0
_WATERS = {'HOH', 'WAT', 'DOD'}
_METALS = {'MG', 'MN', 'ZN', 'FE', 'FE2', 'CA', 'CU', 'CO', 'NI', 'NA', 'K', 'CD', 'HG', 'PT', 'AU'}
_BUFFERS_SOLVENTS = {
    'SO4', 'PO4', 'GOL', 'EDO', 'PEG', 'PGE', 'PG4', '1PE', 'P6G', 'DMS', 'DMSO',
    'MES', 'TRS', 'EPE', 'ACT', 'ACY', 'CIT', 'FLC', 'FMT', 'MPD', 'NO3', 'CL', 'BR', 'IOD',
    'NA', 'K', 'CA', 'MG', 'ZN', 'NH4', 'SCN', 'TAR', 'TLA', 'BME', 'DTT', 'IMD', 'IPA', 'EOH', 'MOH',
}
_LOCK = threading.Lock()
_SESSIONS: dict[str, dict[str, Any]] = {}


def _prune_expired_sessions(now: float) -> None:
    expired = [k for k, v in _SESSIONS.items() if now - float(v.get('created_at') or 0.0) > _SESSION_TTL_SEC]
    for k in expired:
        _SESSIONS.pop(k, None)


def _require_studio_header(request: Request) -> None:
    hdr = (request.headers.get('X-Studio-Request') or '').strip()
    if hdr != 'review-project':
        raise HTTPException(status_code=403, detail='Missing or invalid X-Studio-Request header')


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8', errors='replace')).hexdigest()


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 20) -> dict[str, Any]:
    headers = {'User-Agent': 'DockForge-Strucora/2.2', 'Accept': 'application/json'}
    data = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers=headers, method='POST' if data is not None else 'GET')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode('utf-8', errors='replace')
    return json.loads(raw) if raw.strip() else {}


def _fetch_rcsb_entry_summaries(pdb_ids: list[str]) -> list[dict[str, Any]]:
    """Batch-fetch actual PDB titles, resolution, R-free, method, ligands & organism via RCSB GraphQL."""
    clean_ids = [p.strip().upper() for p in pdb_ids if _PDB_ID_RE.match((p or '').strip())]
    if not clean_ids:
        return []
    gql_query = """
    query($ids: [String!]!) {
      entries(entry_ids: $ids) {
        rcsb_id
        struct { title }
        exptl { method }
        rcsb_entry_info {
          resolution_combined
          deposited_atom_count
          polymer_entity_count_protein
        }
        refine {
          ls_R_factor_R_free
          ls_R_factor_R_work
        }
        rcsb_accession_info {
          initial_release_date
        }
        polymer_entities {
          rcsb_polymer_entity { pdbx_description }
          rcsb_entity_source_organism { ncbi_scientific_name }
          rcsb_polymer_entity_container_identifiers { uniprot_ids }
        }
        nonpolymer_entities {
          nonpolymer_comp {
            chem_comp { id name }
          }
        }
      }
    }
    """
    try:
        data = _http_json('https://data.rcsb.org/graphql', {'query': gql_query, 'variables': {'ids': clean_ids[:25]}}, timeout=20)
        entries = (data.get('data') or {}).get('entries') or []
    except Exception:
        return [{'pdb_id': pid, 'title': '', 'method': '', 'resolution_a': None, 'r_free': None, 'r_work': None, 'ligands': [], 'organism': '', 'uniprot_ids': [], 'release_date': ''} for pid in clean_ids]

    results: list[dict[str, Any]] = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        pid = str(e.get('rcsb_id') or '').upper()
        title = str(((e.get('struct') or {}).get('title')) or '').strip()
        exptl = e.get('exptl') or []
        method = str(exptl[0].get('method') or '') if exptl and isinstance(exptl[0], dict) else ''
        info = e.get('rcsb_entry_info') or {}
        res_list = info.get('resolution_combined') or []
        res_val = float(res_list[0]) if res_list and isinstance(res_list[0], (int, float)) else None
        refine = e.get('refine') or []
        r_free = refine[0].get('ls_R_factor_R_free') if refine and isinstance(refine[0], dict) else None
        r_work = refine[0].get('ls_R_factor_R_work') if refine and isinstance(refine[0], dict) else None
        rel_date = str(((e.get('rcsb_accession_info') or {}).get('initial_release_date')) or '')[:10]

        ligs: list[str] = []
        for np_ent in (e.get('nonpolymer_entities') or []):
            cc = ((np_ent or {}).get('nonpolymer_comp') or {}).get('chem_comp') or {}
            cid = str(cc.get('id') or '').strip()
            if cid and cid not in _WATERS and cid not in _BUFFERS_SOLVENTS and cid not in ligs:
                ligs.append(cid)

        orgs: list[str] = []
        uniprots: list[str] = []
        protein_names: list[str] = []
        for p_ent in (e.get('polymer_entities') or []):
            if not isinstance(p_ent, dict):
                continue
            desc = str(((p_ent.get('rcsb_polymer_entity') or {}).get('pdbx_description')) or '').strip()
            if desc and desc not in protein_names:
                protein_names.append(desc)
            for org in (p_ent.get('rcsb_entity_source_organism') or []):
                sn = str((org or {}).get('ncbi_scientific_name') or '').strip()
                if sn and sn not in orgs:
                    orgs.append(sn)
            for uid in (((p_ent.get('rcsb_polymer_entity_container_identifiers') or {}).get('uniprot_ids')) or []):
                su = str(uid or '').strip()
                if su and su not in uniprots:
                    uniprots.append(su)

        results.append({
            'pdb_id': pid,
            'title': title,
            'protein_name': protein_names[0] if protein_names else title,
            'method': method,
            'resolution_a': round(res_val, 2) if res_val is not None else None,
            'r_free': round(float(r_free), 3) if isinstance(r_free, (int, float)) else None,
            'r_work': round(float(r_work), 3) if isinstance(r_work, (int, float)) else None,
            'ligands': ligs[:6],
            'organism': orgs[0] if orgs else '',
            'uniprot_ids': uniprots[:4],
            'release_date': rel_date,
        })

    results.sort(key=lambda x: (x['resolution_a'] is None, x['resolution_a'] if x['resolution_a'] is not None else 99.0, x['pdb_id']))
    return results


def _dihedral_deg(p0: tuple[float, float, float], p1: tuple[float, float, float], p2: tuple[float, float, float], p3: tuple[float, float, float]) -> float | None:
    b0 = (p0[0] - p1[0], p0[1] - p1[1], p0[2] - p1[2])
    b1 = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
    b2 = (p3[0] - p2[0], p3[1] - p2[1], p3[2] - p2[2])

    b1_len = math.sqrt(b1[0] ** 2 + b1[1] ** 2 + b1[2] ** 2)
    if b1_len < 1e-6:
        return None
    b1n = (b1[0] / b1_len, b1[1] / b1_len, b1[2] / b1_len)

    def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    v_dot = _dot(b0, b1n)
    v = (b0[0] - v_dot * b1n[0], b0[1] - v_dot * b1n[1], b0[2] - v_dot * b1n[2])
    w_dot = _dot(b2, b1n)
    w = (b2[0] - w_dot * b1n[0], b2[1] - w_dot * b1n[1], b2[2] - w_dot * b1n[2])

    x = _dot(v, w)
    y = _dot(_cross(b1n, v), w)
    if abs(x) < 1e-9 and abs(y) < 1e-9:
        return None
    return math.degrees(math.atan2(y, x))


def _classify_rama(phi: float, psi: float, resname: str) -> str:
    """MolProbity-inspired Ramachandran region classifier (General, GLY, PRO)."""
    if resname == 'GLY':
        if ((-180 <= phi <= -35 and (psi >= 95 or psi <= -135))
                or (-120 <= phi <= -35 and -65 <= psi <= 55)
                or (35 <= phi <= 180 and (psi >= 95 or psi <= -135))
                or (35 <= phi <= 120 and -55 <= psi <= 65)):
            return 'favored'
        if (-180 <= phi <= -20 or 20 <= phi <= 180):
            return 'allowed'
        return 'outlier'
    if resname == 'PRO':
        if -95 <= phi <= -35 and ((-60 <= psi <= 10) or (110 <= psi <= 180) or (-180 <= psi <= -155)):
            return 'favored'
        if -115 <= phi <= -25 and ((-80 <= psi <= 45) or (90 <= psi <= 180) or (-180 <= psi <= -140)):
            return 'allowed'
        return 'outlier'
    if ((-165 <= phi <= -45 and (100 <= psi <= 180 or -180 <= psi <= -155))
            or (-110 <= phi <= -40 and -65 <= psi <= 15)
            or (40 <= phi <= 85 and 5 <= psi <= 75)):
        return 'favored'
    if ((-180 <= phi <= -30 and (70 <= psi <= 180 or -180 <= psi <= -120))
            or (-155 <= phi <= -25 and -85 <= psi <= 65)
            or (25 <= phi <= 115 and -25 <= psi <= 105)):
        return 'allowed'
    return 'outlier'


def _compute_ramachandran(pdb_text: str, wwpdb_rama_calls: dict[str, str] | None = None) -> dict[str, Any]:
    """Extract N/CA/C backbone coords from first MODEL and compute (phi, psi) torsion pairs."""
    backbone: dict[str, dict[int, dict[str, Any]]] = {}
    for ln in pdb_text.splitlines():
        rec = ln[:6].strip()
        if rec == 'ENDMDL':
            break
        if rec != 'ATOM' or len(ln) < 54:
            continue
        alt = ln[16:17].strip()
        if alt not in ('', 'A', '1'):
            continue
        aname = ln[12:16].strip()
        if aname not in ('N', 'CA', 'C'):
            continue
        ch = ln[21:22].strip() or 'A'
        resname = ln[17:20].strip().upper()
        try:
            resnum = int(ln[22:26].strip())
            x = float(ln[30:38].strip())
            y = float(ln[38:46].strip())
            z = float(ln[46:54].strip())
        except ValueError:
            continue
        res = backbone.setdefault(ch, {}).setdefault(resnum, {'resname': resname})
        res[aname] = (x, y, z)

    points: list[dict[str, Any]] = []
    outliers_list: list[dict[str, Any]] = []
    favored = allowed = outliers = 0

    for ch in sorted(backbone.keys()):
        res_map = backbone[ch]
        for num in sorted(res_map.keys()):
            cur = res_map[num]
            prev = res_map.get(num - 1)
            nxt = res_map.get(num + 1)
            if not prev or not nxt:
                continue
            if not ('C' in prev and 'N' in cur and 'CA' in cur and 'C' in cur and 'N' in nxt):
                continue
            if math.dist(prev['C'], cur['N']) > 2.2 or math.dist(cur['C'], nxt['N']) > 2.2:
                continue
            phi = _dihedral_deg(prev['C'], cur['N'], cur['CA'], cur['C'])
            psi = _dihedral_deg(cur['N'], cur['CA'], cur['C'], nxt['N'])
            if phi is None or psi is None:
                continue
            xml_call = (wwpdb_rama_calls or {}).get(f'{ch}:{num}')
            region = xml_call if xml_call in ('favored', 'allowed', 'outlier') else _classify_rama(phi, psi, cur['resname'])
            pt = {
                'chain': ch,
                'resname': cur['resname'],
                'resnum': num,
                'phi': round(phi, 1),
                'psi': round(psi, 1),
                'region': region,
            }
            if region == 'favored':
                favored += 1
            elif region == 'allowed':
                allowed += 1
            else:
                outliers += 1
                outliers_list.append(pt)
            points.append(pt)

    total = len(points)
    return {
        'source': 'wwpdb_molprobity' if wwpdb_rama_calls else 'geometric_approx',
        'total': total,
        'favored': favored,
        'allowed': allowed,
        'outliers': outliers,
        'favored_pct': round(100.0 * favored / total, 2) if total else None,
        'allowed_pct': round(100.0 * allowed / total, 2) if total else None,
        'outlier_pct': round(100.0 * outliers / total, 2) if total else None,
        'outliers_list': outliers_list[:100],
        'points': points[:2500],
    }


def _compute_bfactor_profile(pdb_text: str) -> dict[str, Any]:
    """Compute per-residue mean B-factor profile from first MODEL ATOM records."""
    res_b: dict[tuple[str, int, str], list[float]] = {}
    for ln in pdb_text.splitlines():
        rec = ln[:6].strip()
        if rec == 'ENDMDL':
            break
        if rec != 'ATOM' or len(ln) < 66:
            continue
        alt = ln[16:17].strip()
        if alt not in ('', 'A', '1'):
            continue
        ch = ln[21:22].strip() or 'A'
        resname = ln[17:20].strip().upper()
        try:
            resnum = int(ln[22:26].strip())
            bf = float(ln[60:66].strip())
        except ValueError:
            continue
        res_b.setdefault((ch, resnum, resname), []).append(bf)

    profile: list[dict[str, Any]] = []
    vals: list[float] = []
    for (ch, resnum, resname), blist in sorted(res_b.items(), key=lambda x: (x[0][0], x[0][1])):
        mean_b = round(sum(blist) / len(blist), 2)
        vals.append(mean_b)
        profile.append({'chain': ch, 'resnum': resnum, 'resname': resname, 'bfactor': mean_b})

    if not vals:
        return {'count': 0, 'min': None, 'median': None, 'mean': None, 'max': None, 'stdev': None, 'profile': []}
    return {
        'count': len(vals),
        'min': round(min(vals), 2),
        'median': round(statistics.median(vals), 2),
        'mean': round(statistics.mean(vals), 2),
        'max': round(max(vals), 2),
        'stdev': round(statistics.pstdev(vals), 2) if len(vals) > 1 else 0.0,
        'profile': profile[:3000],
    }


def _parse_missing_records(pdb_text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse exact wwPDB REMARK 465 (missing residues) and REMARK 470 (missing atoms) rows."""
    missing_residues: list[dict[str, Any]] = []
    missing_atoms: list[dict[str, Any]] = []

    for ln in pdb_text.splitlines():
        m465 = _RE465.match(ln)
        if m465:
            model, resname, chain, resnum, icode = m465.groups()
            missing_residues.append({
                'model': int(model) if model else None,
                'resname': resname,
                'chain': chain,
                'resnum': int(resnum),
                'icode': icode or '',
            })
            continue
        m470 = _RE470.match(ln)
        if m470:
            model, resname, chain, resnum, icode, atoms_text = m470.groups()
            missing_atoms.append({
                'model': int(model) if model else None,
                'resname': resname,
                'chain': chain,
                'resnum': int(resnum),
                'icode': icode or '',
                'atoms': [a for a in atoms_text.split() if a],
            })

    by_chain: dict[str, list[dict[str, Any]]] = {}
    for mr in missing_residues:
        by_chain.setdefault(mr['chain'], []).append(mr)

    gap_ranges: list[dict[str, Any]] = []
    for ch, items in sorted(by_chain.items()):
        items_sorted = sorted(items, key=lambda x: x['resnum'])
        start = prev = items_sorted[0]
        count = 1
        for cur in items_sorted[1:]:
            if cur['resnum'] == prev['resnum'] + 1:
                prev = cur
                count += 1
            else:
                gap_ranges.append({
                    'chain': ch,
                    'start': start['resnum'],
                    'end': prev['resnum'],
                    'start_res': f"{start['resname']}{start['resnum']}",
                    'end_res': f"{prev['resname']}{prev['resnum']}",
                    'count': count,
                })
                start = prev = cur
                count = 1
        gap_ranges.append({
            'chain': ch,
            'start': start['resnum'],
            'end': prev['resnum'],
            'start_res': f"{start['resname']}{start['resnum']}",
            'end_res': f"{prev['resname']}{prev['resnum']}",
            'count': count,
        })

    return missing_residues, missing_atoms, gap_ranges


def fetch_wwpdb_validation_metrics(pdb_id: str) -> dict[str, Any]:
    """Fetch official wwPDB validation XML sliders (R-free, clashscore, Rama/Rota/RSRZ outliers & percentiles)."""
    out: dict[str, Any] = {
        'source': 'unavailable',
        'url': '',
        'r_free': None,
        'r_work': None,
        'r_gap': None,
        'clashscore': None,
        'clash_pct_abs': None,
        'clash_pct_rel': None,
        'rama_outliers_pct': None,
        'rama_pct_abs': None,
        'rama_pct_rel': None,
        'rota_outliers_pct': None,
        'rota_pct_abs': None,
        'rota_pct_rel': None,
        'rsrz_outliers_pct': None,
        'rsrz_pct_abs': None,
        'rsrz_pct_rel': None,
    }
    pdb = (pdb_id or '').strip().lower()
    if len(pdb) != 4:
        return out

    subdir = pdb[1:3]
    url = f'https://files.rcsb.org/pub/pdb/validation_reports/{subdir}/{pdb}/{pdb}_validation.xml.gz'
    out['url'] = url
    req = urllib.request.Request(url, headers={'User-Agent': 'DockForge-Strucora/2.2'})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_gz = resp.read()
        xml_bytes = gzip.decompress(raw_gz)
        root = ET.fromstring(xml_bytes)
        entry = root.find('.//Entry')
        if entry is None and root.tag.endswith('Entry'):
            entry = root
        if entry is None:
            return out
        attrs = {str(k).lower(): v for k, v in entry.attrib.items()}

        def fval(*names: str) -> float | None:
            for nm in names:
                raw = attrs.get(nm.lower())
                if raw not in (None, '', '?', '.'):
                    try:
                        return float(raw)
                    except ValueError:
                        continue
            return None

        pdb_rfree = fval('pdb-rfree', 'rfree')
        dcc_rfree = fval('dcc_rfree')
        r_free = pdb_rfree if pdb_rfree is not None else dcc_rfree
        pdb_rwork = fval('pdb-r', 'rwork')
        dcc_rwork = fval('dcc_r')
        r_work = pdb_rwork if pdb_rwork is not None else dcc_rwork

        # Authoritative per-residue MolProbity Ramachandran calls from wwPDB XML
        rama_calls: dict[str, str] = {}
        ligand_density: dict[str, dict[str, Any]] = {}
        for sub in root.findall('.//ModelledSubgroup'):
            s_ch = (sub.attrib.get('chain') or '').strip()
            s_num = (sub.attrib.get('resnum') or '').strip()
            s_resname = (sub.attrib.get('resname') or '').strip().upper()
            if s_ch and s_num and s_resname and s_resname not in ('HOH', 'WAT', 'DOD'):
                s_rscc = sub.attrib.get('rscc')
                s_rsr = sub.attrib.get('rsr')
                if s_rscc is not None or s_rsr is not None:
                    lkey = f'{s_ch}:{s_resname}:{s_num}'
                    def _sf(v):
                        try:
                            return round(float(v), 3) if v is not None else None
                        except (TypeError, ValueError):
                            return None
                    ligand_density[lkey] = {
                        'rscc': _sf(s_rscc),
                        'rsr': _sf(s_rsr),
                        'owab': _sf(sub.attrib.get('owab')),
                        'occupancy': _sf(sub.attrib.get('avgoccu')),
                    }
            s_rama = (sub.attrib.get('rama') or '').strip().lower()
            if s_ch and s_num and s_rama:
                key = f'{s_ch}:{s_num}'
                if s_rama == 'outlier':
                    rama_calls[key] = 'outlier'
                elif s_rama == 'allowed' and rama_calls.get(key) != 'outlier':
                    rama_calls[key] = 'allowed'
                elif s_rama == 'favored' and key not in rama_calls:
                    rama_calls[key] = 'favored'

        out.update({
            'source': 'wwpdb_xml',
            'r_free': r_free,
            'r_free_dcc': dcc_rfree,
            'r_work': r_work,
            'r_work_dcc': dcc_rwork,
            'r_gap': round(r_free - r_work, 4) if (r_free is not None and r_work is not None) else None,
            '_rama_calls': rama_calls,
            'ligand_density': ligand_density,
            'clashscore': fval('clashscore'),
            'clash_pct_abs': fval('absolute-percentile-clashscore'),
            'clash_pct_rel': fval('relative-percentile-clashscore'),
            'rama_outliers_pct': fval('percent-rama-outliers', 'percent_ramachandran_outliers'),
            'rama_pct_abs': fval('absolute-percentile-percent-rama-outliers'),
            'rama_pct_rel': fval('relative-percentile-percent-rama-outliers'),
            'rota_outliers_pct': fval('percent-rota-outliers', 'percent-sidechain-outliers'),
            'rota_pct_abs': fval('absolute-percentile-percent-rota-outliers'),
            'rota_pct_rel': fval('relative-percentile-percent-rota-outliers'),
            'rsrz_outliers_pct': fval('percent-rsrz-outliers'),
            'rsrz_pct_abs': fval('absolute-percentile-percent-rsrz-outliers'),
            'rsrz_pct_rel': fval('relative-percentile-percent-rsrz-outliers'),
        })
    except Exception:
        pass
    return out


def analyze_pdb_structure(
    pdb_text: str,
    pdb_id: str = '',
    source_url: str = '',
    wwpdb_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute Strucora structural validation, actual PDB title, wwPDB metrics, Ramachandran, B-factor & missing residues."""
    lines = pdb_text.splitlines()
    chains: dict[str, dict[str, Any]] = {}
    hetatms: list[dict[str, Any]] = []
    altloc_count = 0
    atom_count = 0
    resolution: float | None = None
    header_r_work: float | None = None
    header_r_free: float | None = None
    experiment: str = ''
    title: str = ''
    classification: str = ''
    organism: str = ''

    for ln in lines:
        rec = ln[:6].strip()
        if rec == 'HEADER':
            classification = ln[10:50].strip()
        elif rec == 'TITLE':
            title = (title + ' ' + ln[10:].strip()).strip()
        elif rec == 'EXPDTA':
            experiment = (experiment + ' ' + ln[10:].strip()).strip()
        elif rec == 'SOURCE' and 'ORGANISM_SCIENTIFIC:' in ln.upper() and not organism:
            part = ln.split(':', 1)[1].strip().rstrip(';')
            organism = part
        elif rec == 'REMARK':
            up = ln.upper()
            if 'RESOLUTION.' in up and resolution is None:
                m = re.search(r'RESOLUTION\.\s+([0-9]+(?:\.[0-9]+)?)', ln, re.IGNORECASE)
                if m:
                    try:
                        resolution = float(m.group(1))
                    except ValueError:
                        pass
            elif 'FREE R VALUE' in up and ':' in ln and header_r_free is None:
                m = re.search(r'FREE R VALUE\s*:\s*([0-9]+(?:\.[0-9]+)?)', ln, re.IGNORECASE)
                if m:
                    try:
                        header_r_free = float(m.group(1))
                    except ValueError:
                        pass
            elif 'R VALUE' in up and 'WORKING SET' in up and ':' in ln and header_r_work is None:
                m = re.search(r':\s*([0-9]+(?:\.[0-9]+)?)', ln)
                if m:
                    try:
                        header_r_work = float(m.group(1))
                    except ValueError:
                        pass
        elif rec == 'ATOM' and len(ln) >= 27:
            atom_count += 1
            alt = ln[16:17].strip()
            if alt:
                altloc_count += 1
            ch = ln[21:22].strip() or 'A'
            resseq = ln[22:26].strip()
            resname = ln[17:20].strip()
            entry = chains.setdefault(ch, {'chain': ch, 'atoms': 0, 'residues': set()})
            entry['atoms'] += 1
            entry['residues'].add(f'{resname}:{resseq}')
        elif rec == 'HETATM' and len(ln) >= 27:
            ch = ln[21:22].strip() or 'A'
            resseq = ln[22:26].strip()
            resname = ln[17:20].strip()
            bfac = 0.0
            if len(ln) >= 66:
                try:
                    bfac = float(ln[60:66].strip())
                except ValueError:
                    bfac = 0.0
            hetatms.append({'id': f'{ch}:{resname}:{resseq}', 'resname': resname, 'chain': ch, 'resseq': resseq, 'bfactor': bfac})

    chain_summary = [
        {'chain': k, 'atoms': v['atoms'], 'residues': len(v['residues'])}
        for k, v in sorted(chains.items())
    ]

    het_agg: dict[str, dict[str, Any]] = {}
    for h in hetatms:
        hid = h['id']
        cur = het_agg.setdefault(hid, {'id': hid, 'resname': h['resname'], 'chain': h['chain'], 'resseq': h['resseq'], 'atoms': 0, 'bfactor_sum': 0.0})
        cur['atoms'] += 1
        cur['bfactor_sum'] += h['bfactor']
    def _het_role(resname: str) -> str:
        rn = resname.upper()
        if rn in _WATERS:
            return 'water'
        if rn in _METALS:
            return 'metal'
        if rn in _BUFFERS_SOLVENTS:
            return 'buffer'
        return 'ligand'

    role_rank = {'ligand': 0, 'metal': 1, 'buffer': 2, 'water': 3}
    het_summary = [
        {
            'id': v['id'],
            'resname': v['resname'],
            'chain': v['chain'],
            'resseq': v['resseq'],
            'role': _het_role(v['resname']),
            'atoms': v['atoms'],
            'mean_bfactor': round(v['bfactor_sum'] / max(1, v['atoms']), 2),
        }
        for v in sorted(
            het_agg.values(),
            key=lambda x: (role_rank.get(_het_role(x['resname']), 9), -x['atoms'], x['id']),
        )
    ]

    waters = sum(1 for h in het_summary if h['role'] == 'water')
    metals = sum(1 for h in het_summary if h['role'] == 'metal')
    true_ligands = [h['resname'] for h in het_summary if h['role'] == 'ligand']
    buffers_ions = [h['resname'] for h in het_summary if h['role'] in ('buffer', 'metal')]

    wwpdb = dict(wwpdb_metrics or {})
    wwpdb_rama_calls = wwpdb.pop('_rama_calls', None)

    missing_residues, missing_atoms, missing_gaps = _parse_missing_records(pdb_text)
    ramachandran = _compute_ramachandran(pdb_text, wwpdb_rama_calls=wwpdb_rama_calls)
    bfactor_profile = _compute_bfactor_profile(pdb_text)
    if wwpdb.get('r_free') is None and header_r_free is not None:
        wwpdb['r_free'] = header_r_free
    if wwpdb.get('r_work') is None and header_r_work is not None:
        wwpdb['r_work'] = header_r_work
    if wwpdb.get('r_gap') is None and wwpdb.get('r_free') is not None and wwpdb.get('r_work') is not None:
        wwpdb['r_gap'] = round(float(wwpdb['r_free']) - float(wwpdb['r_work']), 4)

    issues: list[str] = []
    if atom_count == 0:
        issues.append('No ATOM records found in structure.')
    if altloc_count > 0:
        issues.append(f'{altloc_count} alternate-location (altloc) atom records detected; verify occupancy before docking.')
    if missing_residues:
        issues.append(f'{len(missing_residues)} missing residues across {len(missing_gaps)} gap(s) in REMARK 465; consider PDBFixer repair.')
    if missing_atoms:
        issues.append(f'{len(missing_atoms)} residue(s) with missing heavy atoms (REMARK 470).')

    r_free_val = wwpdb.get('r_free')
    clash_val = wwpdb.get('clashscore')
    rama_val = wwpdb.get('rama_outliers_pct')
    if r_free_val is not None and r_free_val > 0.25:
        issues.append(f'Elevated R-free ({r_free_val:.3f} > 0.25).')
    if clash_val is not None and clash_val > 5.0:
        issues.append(f'Elevated wwPDB clashscore ({clash_val:.1f} > 5.0).')
    if rama_val is not None and rama_val > 0.5:
        issues.append(f'Elevated wwPDB Ramachandran outliers ({rama_val:.2f}% > 0.5%).')

    disposition = 'FAIL' if atom_count == 0 else ('WARN' if issues else 'PASS')

    return {
        'pdb_id': pdb_id.upper() if pdb_id else '',
        'actual_name': title[:280] if title else (classification[:180] or pdb_id.upper()),
        'classification': classification[:120],
        'organism': organism[:120],
        'source_url': source_url,
        'title': title[:280],
        'experiment': experiment[:120],
        'resolution_a': resolution,
        'atom_count': atom_count,
        'chain_count': len(chain_summary),
        'chains': chain_summary,
        'hetatm_groups': len(het_summary),
        'waters': waters,
        'metals': metals,
        'ligands': list(dict.fromkeys(true_ligands))[:12],
        'buffers_ions': list(dict.fromkeys(buffers_ions))[:12],
        'hetatms': het_summary[:60],
        'altloc_atoms': altloc_count,
        'missing_residues_count': len(missing_residues),
        'missing_atoms_count': len(missing_atoms),
        'missing_gaps': missing_gaps[:40],
        'missing_residues': missing_residues[:120],
        'missing_atoms': missing_atoms[:80],
        'wwpdb': wwpdb,
        'ramachandran': ramachandran,
        'bfactor_profile': bfactor_profile,
        'issues': issues,
        'disposition': disposition,
        'covalent_ligands': (cov := _detect_covalent_ligands(pdb_text)),
        'covalent_flag': bool(cov),
        'pocket_audit': _compute_pocket_audit(pdb_text, wwpdb_metrics=wwpdb_metrics),
        'cryst1': _parse_cryst1(pdb_text),
        'sha256': _sha256_text(pdb_text),
    }



_MANIFEST_WATERS = {'HOH', 'WAT', 'DOD', 'H2O'}
_MANIFEST_METALS = {'ZN', 'MG', 'MN', 'CA', 'FE', 'FE2', 'CU', 'CO', 'NI', 'NA', 'K', 'CD', 'HG', 'PT', 'AU', 'LI', 'CS', 'RB'}
_MANIFEST_COFACTORS = {'HEM', 'HEC', 'FAD', 'FMN', 'NAD', 'NAP', 'NDP', 'ADP', 'ATP', 'GDP', 'GTP', 'PLP', 'SAM', 'SAH', 'COA', 'BTN'}
_MANIFEST_BUFFERS = {'EDO', 'MES', 'NO3', 'SO4', 'PO4', 'GOL', 'PEG', 'PGE', 'DMS', 'DMSO', 'CL', 'BR', 'IOD', 'F', 'ACT', 'ACY', 'TRS', 'FMT', 'CIT', 'MPD', 'EPE', 'IMD', 'BME', 'DTT', 'PG4', '1PE', 'P6G'}


def _detect_covalent_ligands(pdb_text: str) -> list[str]:
    """Detect covalent protein-ligand linkages from PDB LINK, CONECT, or heavy-atom distance (<= 2.0 A, Model 1)."""
    protein_keys: set[tuple[str, str, str]] = set()
    ligand_keys: set[tuple[str, str, str]] = set()
    protein_serials: set[int] = set()
    ligand_serials: dict[int, str] = {}
    protein_heavy: list[tuple[float, float, float]] = []
    ligand_heavy: dict[str, list[tuple[float, float, float]]] = {}

    def _is_hydrogen(line: str) -> bool:
        elem = line[76:78].strip().upper() if len(line) >= 78 else ''
        if elem in ('H', 'D'):
            return True
        if not elem:
            aname = line[12:16].strip().upper()
            if aname.startswith('H') or (len(aname) >= 2 and aname[0].isdigit() and aname[1] == 'H'):
                return True
        return False

    in_model = False
    for line in pdb_text.splitlines():
        rec = line[:6].strip()
        if rec == 'MODEL':
            in_model = True
        elif rec == 'ENDMDL' and in_model:
            break
        elif rec == 'ATOM' and len(line) >= 54:
            ch = line[21].strip() or 'A'
            resname = line[17:20].strip().upper()
            resseq = (line[22:26].strip() + line[26].strip())
            protein_keys.add((ch, resname, resseq))
            try:
                protein_serials.add(int(line[6:11].strip()))
            except ValueError:
                pass
            if not _is_hydrogen(line):
                try:
                    protein_heavy.append((float(line[30:38]), float(line[38:46]), float(line[46:54])))
                except ValueError:
                    pass
        elif rec == 'HETATM' and len(line) >= 54:
            resname = line[17:20].strip().upper()
            if resname in _MANIFEST_WATERS or resname in _MANIFEST_METALS or resname in _MANIFEST_BUFFERS:
                continue
            ch = line[21].strip() or 'A'
            resseq = (line[22:26].strip() + line[26].strip())
            lkey = f'{ch}:{resname}:{resseq}'
            ligand_keys.add((ch, resname, resseq))
            try:
                ligand_serials[int(line[6:11].strip())] = lkey
            except ValueError:
                pass
            if not _is_hydrogen(line):
                try:
                    ligand_heavy.setdefault(lkey, []).append((float(line[30:38]), float(line[38:46]), float(line[46:54])))
                except ValueError:
                    pass

    covalent: set[str] = set()
    for line in pdb_text.splitlines():
        if line.startswith('LINK') and len(line) >= 57:
            r1 = (line[21].strip() or 'A', line[17:20].strip().upper(), (line[22:26].strip() + line[26].strip()))
            r2 = (line[51].strip() or 'A', line[47:50].strip().upper(), (line[52:56].strip() + line[56].strip()))
            if r1 in protein_keys and r2 in ligand_keys:
                covalent.add(f'{r2[0]}:{r2[1]}:{r2[2]}')
            elif r2 in protein_keys and r1 in ligand_keys:
                covalent.add(f'{r1[0]}:{r1[1]}:{r1[2]}')
        elif line.startswith('CONECT') and len(line) >= 16:
            serials: list[int] = []
            for start in range(6, min(len(line), 31), 5):
                tok = line[start:start + 5].strip()
                if tok.isdigit():
                    serials.append(int(tok))
            if len(serials) >= 2:
                src = serials[0]
                for dst in serials[1:]:
                    if src in protein_serials and dst in ligand_serials:
                        covalent.add(ligand_serials[dst])
                    elif dst in protein_serials and src in ligand_serials:
                        covalent.add(ligand_serials[src])

    # Geometric fallback: heavy-atom covalent bond distance <= 2.0 A (bbox-prefiltered)
    if protein_heavy and ligand_heavy:
        for lkey, lcoords in ligand_heavy.items():
            if lkey in covalent or not lcoords:
                continue
            minx = min(c[0] for c in lcoords) - 2.05
            maxx = max(c[0] for c in lcoords) + 2.05
            miny = min(c[1] for c in lcoords) - 2.05
            maxy = max(c[1] for c in lcoords) + 2.05
            minz = min(c[2] for c in lcoords) - 2.05
            maxz = max(c[2] for c in lcoords) + 2.05
            nearby = [p for p in protein_heavy if minx <= p[0] <= maxx and miny <= p[1] <= maxy and minz <= p[2] <= maxz]
            found = False
            for lx, ly, lz in lcoords:
                for px, py, pz in nearby:
                    dx, dy, dz = lx - px, ly - py, lz - pz
                    if (dx * dx + dy * dy + dz * dz) <= 4.0:
                        covalent.add(lkey)
                        found = True
                        break
                if found:
                    break

    return sorted(covalent)

def build_split_manifest(
    pdb_text: str,
    pdb_id: str = '',
    *,
    source_sha256: str = '',
    kept_chains: list[str] | None = None,
    retained_metals: list[str] | None = None,
    altloc_policy: str = 'primary_or_A',
) -> dict[str, Any]:
    """Build smart-split provenance manifest for single/batch Strucora handoffs."""
    requested_metals = {m.strip().upper() for m in (retained_metals or []) if m and m.strip()}
    chains_found: list[str] = []
    seen_chains: set[str] = set()
    waters: set[str] = set()
    retained: set[str] = set()
    extracted_ccls: set[str] = set()
    stripped_buffers_ions: set[str] = set()

    in_model = False
    for line in pdb_text.splitlines():
        rec = line[:6].strip()
        if rec == 'MODEL':
            in_model = True
        elif rec == 'ENDMDL' and in_model:
            break
        elif rec == 'ATOM' and len(line) >= 22:
            ch = line[21].strip() or 'A'
            if ch not in seen_chains:
                seen_chains.add(ch)
                chains_found.append(ch)
        elif rec == 'HETATM' and len(line) >= 27:
            ch = line[21].strip() or 'A'
            resname = line[17:20].strip().upper()
            resseq = (line[22:26].strip() + line[26].strip())
            key = f'{ch}:{resname}:{resseq}'
            if resname in _MANIFEST_WATERS:
                waters.add(key)
            elif key.upper() in requested_metals or resname in requested_metals:
                retained.add(key)
            elif resname in _MANIFEST_METALS or resname in _MANIFEST_BUFFERS:
                stripped_buffers_ions.add(key)
            else:
                extracted_ccls.add(key)

    final_chains = [c.strip() for c in (kept_chains or []) if c and c.strip()] or chains_found
    cov = _detect_covalent_ligands(pdb_text)
    return {
        'source_pdb_id': (pdb_id or '').strip().upper(),
        'source_sha256': source_sha256 or _sha256_text(pdb_text),
        'kept_chains': final_chains,
        'retained_metals': sorted(retained),
        'extracted_ccls': sorted(extracted_ccls),
        'stripped_buffers_ions': sorted(stripped_buffers_ions),
        'stripped_waters': len(waters),
        'altloc_policy': (altloc_policy or 'primary_or_A').strip() or 'primary_or_A',
        'covalent_flag': bool(cov),
        'covalent_ligands': cov,
    }




def _select_altloc_ok(line: str, seen_atoms: set[tuple[str, str, str, str]], policy: str = 'primary_or_A') -> bool:
    if len(line) < 27:
        return True
    alt = line[16:17]
    ch = line[21].strip() or 'A'
    resseq = (line[22:26].strip() + line[26].strip())
    aname = line[12:16].strip()
    akey = (ch, resseq, line[17:20].strip().upper(), aname)
    if alt in (' ', ''):
        seen_atoms.add(akey)
        return True
    if policy == 'primary_or_A':
        if alt in ('A', '1') and akey not in seen_atoms:
            seen_atoms.add(akey)
            return True
        if akey not in seen_atoms:
            seen_atoms.add(akey)
            return True
        return False
    return True


def split_pdb_for_handoff(
    pdb_text: str,
    pdb_id: str = '',
    *,
    kept_chains: list[str] | None = None,
    retained_metals: list[str] | None = None,
    retained_buffers: list[str] | None = None,
    keep_waters: bool = False,
    ref_ligand_id: str = '',
    altloc_policy: str = 'primary_or_A',
) -> dict[str, Any]:
    """Deterministically split Model 1 into cleaned Apo receptor and Reference Ligand PDBs."""
    keep_chain_set = {c.strip() for c in (kept_chains or []) if c and c.strip()}
    ret_het_set = {
        m.strip().upper()
        for m in ((retained_metals or []) + (retained_buffers or []))
        if m and m.strip()
    }
    req_ref = (ref_ligand_id or '').strip().upper()

    # Pass 1: discover chains and candidate true ligands (Model 1 only)
    all_chains: list[str] = []
    seen_c: set[str] = set()
    lig_atom_counts: dict[str, int] = {}
    in_model = False
    for line in pdb_text.splitlines():
        rec = line[:6].strip()
        if rec == 'MODEL':
            in_model = True
        elif rec == 'ENDMDL' and in_model:
            break
        elif rec == 'ATOM' and len(line) >= 22:
            ch = line[21].strip() or 'A'
            if ch not in seen_c:
                seen_c.add(ch)
                all_chains.append(ch)
        elif rec == 'HETATM' and len(line) >= 27:
            ch = line[21].strip() or 'A'
            resname = line[17:20].strip().upper()
            resseq = (line[22:26].strip() + line[26].strip())
            key = f'{ch}:{resname}:{resseq}'
            if resname not in _MANIFEST_WATERS and resname not in _MANIFEST_METALS and resname not in _MANIFEST_BUFFERS:
                lig_atom_counts[key] = lig_atom_counts.get(key, 0) + 1

    active_chains = keep_chain_set if keep_chain_set else set(all_chains)
    if req_ref == 'NONE':
        selected_ref = ''
    elif req_ref:
        selected_ref = req_ref
    elif lig_atom_counts:
        selected_ref = max(lig_atom_counts.items(), key=lambda kv: kv[1])[0]
    else:
        selected_ref = ''

    # Pass 2: build apo_lines and ref_lines (Model 1, primary_or_A altlocs)
    apo_lines: list[str] = []
    ref_lines: list[str] = []
    seen_apo_atoms: set[tuple[str, str, str, str]] = set()
    seen_ref_atoms: set[tuple[str, str, str, str]] = set()
    in_model = False
    for line in pdb_text.splitlines():
        rec = line[:6].strip()
        if rec == 'MODEL':
            in_model = True
            continue
        if rec == 'ENDMDL' and in_model:
            break
        if rec in ('HEADER', 'TITLE', 'CRYST1') or line.startswith('REMARK   2'):
            apo_lines.append(line)
            continue
        if rec == 'ATOM' and len(line) >= 27:
            ch = line[21].strip() or 'A'
            if ch in active_chains and _select_altloc_ok(line, seen_apo_atoms, altloc_policy):
                clean = (line[:16] + ' ' + line[17:]) if len(line) > 17 and line[16] != ' ' else line
                apo_lines.append(clean)
        elif rec == 'TER':
            ch = (line[21].strip() if len(line) >= 22 else '') or 'A'
            if ch in active_chains:
                apo_lines.append(line)
        elif rec == 'HETATM' and len(line) >= 27:
            ch = line[21].strip() or 'A'
            resname = line[17:20].strip().upper()
            resseq = (line[22:26].strip() + line[26].strip())
            key = f'{ch}:{resname}:{resseq}'
            key_u = key.upper()

            if selected_ref and key_u == selected_ref.upper():
                if _select_altloc_ok(line, seen_ref_atoms, altloc_policy):
                    clean = (line[:16] + ' ' + line[17:]) if len(line) > 17 and line[16] != ' ' else line
                    ref_lines.append(clean)
                continue

            if resname in _MANIFEST_WATERS:
                if keep_waters and (not active_chains or ch in active_chains):
                    apo_lines.append(line)
            elif key_u in ret_het_set or resname in ret_het_set:
                if _select_altloc_ok(line, seen_apo_atoms, altloc_policy):
                    clean = (line[:16] + ' ' + line[17:]) if len(line) > 17 and line[16] != ' ' else line
                    apo_lines.append(clean)

    apo_pdb = ('\n'.join(apo_lines) + '\nEND\n') if apo_lines else pdb_text
    ref_pdb = ('\n'.join(ref_lines) + '\nEND\n') if ref_lines else ''

    stem = re.sub(r'[^A-Za-z0-9._-]+', '_', (pdb_id or 'receptor').strip()).lower() or 'receptor'
    apo_filename = f'{stem}_apo.pdb'
    ref_filename = ''
    if ref_pdb and selected_ref:
        parts = selected_ref.split(':')
        lig_tag = re.sub(r'[^A-Za-z0-9_-]+', '_', parts[1] if len(parts) >= 2 else 'lig').lower()
        ref_filename = f'{stem}_{lig_tag}_ref.pdb'

    return {
        'apo_pdb_text': apo_pdb,
        'apo_filename': apo_filename,
        'ref_ligand_id': selected_ref if ref_pdb else '',
        'ref_ligand_pdb_text': ref_pdb,
        'ref_ligand_filename': ref_filename,
    }




def _parse_cryst1(pdb_text: str) -> dict[str, Any]:
    """Parse unit cell parameters and space group from PDB CRYST1 record."""
    for ln in pdb_text.splitlines():
        if ln.startswith('CRYST1') and len(ln) >= 55:
            try:
                return {
                    'a': round(float(ln[6:15]), 2),
                    'b': round(float(ln[15:24]), 2),
                    'c': round(float(ln[24:33]), 2),
                    'alpha': round(float(ln[33:40]), 1),
                    'beta': round(float(ln[40:47]), 1),
                    'gamma': round(float(ln[47:54]), 1),
                    'space_group': ln[55:66].strip(),
                }
            except ValueError:
                return {}
    return {}


def _compute_pocket_audit(pdb_text: str, wwpdb_metrics: dict[str, Any] | None = None, cutoff_a: float = 5.0) -> dict[str, Any]:
    """Compute 5.0 A binding-pocket audit around the primary true ligand (Model 1)."""
    lig_coords: dict[str, list[tuple[float, float, float, float]]] = {}
    metal_coords: dict[str, list[tuple[float, float, float]]] = {}
    protein_atoms: list[tuple[str, str, str, float, float, float, float, bool]] = []
    global_b: list[float] = []
    rem470_res: set[tuple[str, str]] = set()

    in_model = False
    for ln in pdb_text.splitlines():
        rec = ln[:6].strip()
        if rec == 'MODEL':
            in_model = True
        elif rec == 'ENDMDL' and in_model:
            break
        elif ln.startswith('REMARK 470') and len(ln) >= 26:
            toks = ln[10:].split()
            if len(toks) >= 4 and toks[0].isalpha() and len(toks[0]) <= 3 and len(toks[1]) == 1 and toks[2].lstrip('-').isdigit():
                rem470_res.add((toks[1], toks[2]))
        elif rec == 'ATOM' and len(ln) >= 66:
            ch = ln[21].strip() or 'A'
            resname = ln[17:20].strip().upper()
            resnum = ln[22:26].strip()
            has_alt = ln[16:17] not in (' ', '')
            try:
                x, y, z, bf = float(ln[30:38]), float(ln[38:46]), float(ln[46:54]), float(ln[60:66])
                global_b.append(bf)
                protein_atoms.append((ch, resname, resnum, x, y, z, bf, has_alt))
            except ValueError:
                pass
        elif rec == 'HETATM' and len(ln) >= 66:
            ch = ln[21].strip() or 'A'
            resname = ln[17:20].strip().upper()
            resseq = (ln[22:26].strip() + ln[26].strip())
            if resname in _MANIFEST_WATERS:
                continue
            key = f'{ch}:{resname}:{resseq}'
            try:
                x, y, z, bf = float(ln[30:38]), float(ln[38:46]), float(ln[46:54]), float(ln[60:66])
            except ValueError:
                continue
            if resname in _MANIFEST_METALS or resname in _MANIFEST_COFACTORS:
                metal_coords.setdefault(key, []).append((x, y, z))
            elif resname not in _MANIFEST_BUFFERS:
                lig_coords.setdefault(key, []).append((x, y, z, bf))

    lig_density = (wwpdb_metrics or {}).get('ligand_density') or {}
    if not lig_coords:
        return {
            'primary_ligand': '',
            'cutoff_a': cutoff_a,
            'pocket_residues': [],
            'pocket_residue_count': 0,
            'pocket_mean_bfactor': None,
            'global_mean_bfactor': round(sum(global_b) / len(global_b), 2) if global_b else None,
            'ligand_mean_bfactor': None,
            'pocket_altloc_residues': [],
            'pocket_missing_atom_residues': [],
            'pocket_metals': [],
            'ligand_density': lig_density,
        }

    primary_lig = max(lig_coords.items(), key=lambda kv: len(kv[1]))[0]
    lpts = lig_coords[primary_lig]
    lig_mean_b = round(sum(p[3] for p in lpts) / len(lpts), 2) if lpts else None

    minx = min(p[0] for p in lpts) - cutoff_a
    maxx = max(p[0] for p in lpts) + cutoff_a
    miny = min(p[1] for p in lpts) - cutoff_a
    maxy = max(p[1] for p in lpts) + cutoff_a
    minz = min(p[2] for p in lpts) - cutoff_a
    maxz = max(p[2] for p in lpts) + cutoff_a
    c2 = cutoff_a * cutoff_a

    pocket_res_map: dict[tuple[str, str], dict[str, Any]] = {}
    for ch, resname, resnum, x, y, z, bf, has_alt in protein_atoms:
        if not (minx <= x <= maxx and miny <= y <= maxy and minz <= z <= maxz):
            continue
        near = False
        for lx, ly, lz, _ in lpts:
            dx, dy, dz = x - lx, y - ly, z - lz
            if (dx * dx + dy * dy + dz * dz) <= c2:
                near = True
                break
        if near:
            rk = (ch, resnum)
            ent = pocket_res_map.setdefault(rk, {'id': f'{ch}:{resname}:{resnum}', 'chain': ch, 'resnum': resnum, 'bf': [], 'alt': False})
            ent['bf'].append(bf)
            if has_alt:
                ent['alt'] = True

    pocket_res_list = sorted(pocket_res_map.values(), key=lambda d: (d['chain'], int(d['resnum']) if d['resnum'].lstrip('-').isdigit() else 0))
    pocket_b_vals = [b for d in pocket_res_list for b in d['bf']]
    pocket_altlocs = [d['id'] for d in pocket_res_list if d['alt']]
    pocket_missing = [d['id'] for d in pocket_res_list if (d['chain'], d['resnum']) in rem470_res]

    m_cut2 = 4.5 * 4.5
    pocket_metals: list[str] = []
    for mkey, mpts in metal_coords.items():
        hit = False
        for mx, my, mz in mpts:
            for lx, ly, lz, _ in lpts:
                dx, dy, dz = mx - lx, my - ly, mz - lz
                if (dx * dx + dy * dy + dz * dz) <= m_cut2:
                    hit = True
                    break
            if hit:
                break
        if hit:
            pocket_metals.append(mkey)

    return {
        'primary_ligand': primary_lig,
        'cutoff_a': cutoff_a,
        'pocket_residues': [d['id'] for d in pocket_res_list],
        'pocket_residue_count': len(pocket_res_list),
        'pocket_mean_bfactor': round(sum(pocket_b_vals) / len(pocket_b_vals), 2) if pocket_b_vals else None,
        'global_mean_bfactor': round(sum(global_b) / len(global_b), 2) if global_b else None,
        'ligand_mean_bfactor': lig_mean_b,
        'pocket_altloc_residues': pocket_altlocs,
        'pocket_missing_atom_residues': pocket_missing,
        'pocket_metals': sorted(pocket_metals),
        'ligand_density': lig_density,
    }


class CreateSessionRequest(BaseModel):
    project_id: str = Field(default='', max_length=128)
    epoch: int = Field(default=1, ge=1)
    source_pdb_id: str = Field(default='', max_length=16)


class CommitItem(BaseModel):
    pdb_id: str = Field(default='', max_length=16)
    filename: str = Field(default='receptor.pdb', max_length=180)
    pdb_text: str = Field(..., min_length=20, max_length=12_000_000)
    sha256: str = Field(default='', max_length=128)
    source_url: str = Field(default='', max_length=512)
    notes: str = Field(default='', max_length=2000)
    kept_chains: list[str] | None = None
    retained_metals: list[str] = Field(default_factory=list)
    altloc_policy: str = Field(default='primary_or_A', max_length=32)
    retained_buffers: list[str] = Field(default_factory=list)
    keep_waters: bool = False
    ref_ligand_id: str = Field(default='', max_length=64)
    stage_ref_as_ligand: bool = False


class CommitHandoffRequest(BaseModel):
    handoff_id: str = Field(..., min_length=6, max_length=128)
    epoch: int = Field(..., ge=1)
    pdb_id: str = Field(default='', max_length=16)
    filename: str = Field(default='receptor.pdb', max_length=180)
    pdb_text: str = Field(..., min_length=20, max_length=12_000_000)
    sha256: str = Field(default='', max_length=128)
    source_url: str = Field(default='', max_length=512)
    notes: str = Field(default='', max_length=2000)
    kept_chains: list[str] | None = None
    retained_metals: list[str] = Field(default_factory=list)
    altloc_policy: str = Field(default='primary_or_A', max_length=32)
    retained_buffers: list[str] = Field(default_factory=list)
    keep_waters: bool = False
    ref_ligand_id: str = Field(default='', max_length=64)
    stage_ref_as_ligand: bool = False


class CommitBatchRequest(BaseModel):
    handoff_id: str = Field(..., min_length=6, max_length=128)
    epoch: int = Field(..., ge=1)
    items: list[CommitItem] = Field(..., min_length=1, max_length=12)


@router.get('/receptor/strucora/search')
def search_rcsb_structures(
    request: Request,
    q: str = Query(..., min_length=2, max_length=160),
    mode: str = Query(default='name', pattern='^(pdb_id|uniprot|name)$'),
    limit: int = Query(default=15, ge=1, le=25),
):
    """Search RCSB PDB by PDB ID(s), UniProt accession, or Protein/Target Name."""
    _require_studio_header(request)
    query_str = (q or '').strip()

    if mode == 'pdb_id':
        tokens = [t.strip().upper() for t in re.split(r'[\s,;]+', query_str) if t.strip()]
        valid_ids = [t for t in tokens if _PDB_ID_RE.match(t)]
        if not valid_ids:
            raise HTTPException(status_code=422, detail='Enter one or more 4-character PDB IDs (e.g., 3W32, 4JX9).')
        entries = _fetch_rcsb_entry_summaries(valid_ids[:limit])
        return {'mode': mode, 'query': query_str, 'count': len(entries), 'results': entries}

    if mode == 'uniprot':
        acc = query_str.upper()
        if not _UNIPROT_RE.match(acc):
            raise HTTPException(status_code=422, detail='Invalid UniProt accession (e.g., P00533).')
        rcsb_query = {
            'query': {
                'type': 'group',
                'logical_operator': 'and',
                'nodes': [
                    {
                        'type': 'terminal',
                        'service': 'text',
                        'parameters': {
                            'attribute': 'rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers.database_accession',
                            'operator': 'exact_match',
                            'value': acc,
                        },
                    },
                    {
                        'type': 'terminal',
                        'service': 'text',
                        'parameters': {
                            'attribute': 'rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers.database_name',
                            'operator': 'exact_match',
                            'value': 'UniProt',
                        },
                    },
                ],
            },
            'return_type': 'entry',
            'request_options': {
                'paginate': {'start': 0, 'rows': limit},
                'sort': [{'sort_by': 'rcsb_entry_info.resolution_combined', 'direction': 'asc'}],
            },
        }
    else:
        rcsb_query = {
            'query': {
                'type': 'terminal',
                'service': 'full_text',
                'parameters': {'value': query_str},
            },
            'return_type': 'entry',
            'request_options': {
                'paginate': {'start': 0, 'rows': limit},
                'sort': [{'sort_by': 'score', 'direction': 'desc'}],
            },
        }

    try:
        resp = _http_json('https://search.rcsb.org/rcsbsearch/v2/query', rcsb_query, timeout=20)
    except urllib.error.HTTPError as exc:
        if exc.code == 204:
            return {'mode': mode, 'query': query_str, 'count': 0, 'results': []}
        raise HTTPException(status_code=502, detail=f'RCSB search failed ({exc.code}).')
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f'RCSB search error: {str(exc)[:180]}')

    ids = [str(item.get('identifier') or '').upper() for item in (resp.get('result_set') or []) if isinstance(item, dict)]
    entries = _fetch_rcsb_entry_summaries(ids[:limit])
    return {'mode': mode, 'query': query_str, 'count': len(entries), 'results': entries}


@router.post('/receptor/strucora/session')
def create_strucora_session(req: CreateSessionRequest, request: Request):
    _require_studio_header(request)
    now = time.time()
    hid = hashlib.sha256(f'{now}:{req.project_id}:{req.epoch}:{id(req)}'.encode('utf-8')).hexdigest()[:24]
    with _LOCK:
        _prune_expired_sessions(now)
        _SESSIONS[hid] = {
            'handoff_id': hid,
            'project_id': req.project_id,
            'epoch': req.epoch,
            'source_pdb_id': req.source_pdb_id.upper(),
            'status': 'pending',
            'created_at': now,
            'committed_at': None,
            'payload': None,
            'payloads': [],
        }
    return {'handoff_id': hid, 'epoch': req.epoch, 'status': 'pending', 'expires_in_sec': int(_SESSION_TTL_SEC)}


@router.get('/receptor/strucora/fetch/{pdb_id}')
def fetch_rcsb_pdb(pdb_id: str, request: Request):
    _require_studio_header(request)
    clean_id = (pdb_id or '').strip().upper()
    if not _PDB_ID_RE.match(clean_id):
        raise HTTPException(status_code=422, detail='Invalid PDB ID; expected 4-character alphanumeric code (e.g., 4JX9).')
    url = f'https://files.rcsb.org/download/{clean_id}.pdb'
    req = urllib.request.Request(url, headers={'User-Agent': 'DockForge-Strucora/2.2'})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=502 if exc.code >= 500 else exc.code, detail=f'RCSB fetch failed ({exc.code}) for {clean_id}.')
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f'RCSB download error: {str(exc)[:180]}')

    if 'ATOM' not in raw and 'HETATM' not in raw:
        raise HTTPException(status_code=422, detail=f'Downloaded {clean_id}.pdb contains no ATOM/HETATM records.')

    wwpdb = fetch_wwpdb_validation_metrics(clean_id)
    validation = analyze_pdb_structure(raw, pdb_id=clean_id, source_url=url, wwpdb_metrics=wwpdb)
    return {
        'pdb_id': clean_id,
        'actual_name': validation.get('actual_name') or clean_id,
        'filename': f'{clean_id}.pdb',
        'source_url': url,
        'pdb_text': raw,
        'validation': validation,
    }


def _safe_pdb_filename(raw_name: str, pdb_id: str = '') -> str:
    base = (raw_name or f'{pdb_id or "receptor"}.pdb').strip()
    safe_name = re.sub(r'[^A-Za-z0-9._-]+', '_', base) or 'receptor.pdb'
    if not safe_name.lower().endswith('.pdb'):
        safe_name += '.pdb'
    return safe_name


@router.post('/receptor/strucora/commit')
def commit_strucora_handoff(req: CommitHandoffRequest, request: Request):
    _require_studio_header(request)
    now = time.time()
    with _LOCK:
        _prune_expired_sessions(now)
        sess = _SESSIONS.get(req.handoff_id)
        if not sess:
            raise HTTPException(status_code=404, detail='Handoff session expired or not found.')
        if int(sess['epoch']) != int(req.epoch):
            sess['status'] = 'stale_epoch'
            raise HTTPException(status_code=409, detail='Handoff epoch is stale; reopen Get PDB from DockForge.')
        computed_hash = _sha256_text(req.pdb_text)
        if req.sha256 and req.sha256.strip().lower() != computed_hash.lower():
            sess['status'] = 'checksum_mismatch'
            raise HTTPException(status_code=409, detail='SHA-256 checksum mismatch on committed PDB payload.')

        wwpdb = fetch_wwpdb_validation_metrics(req.pdb_id) if req.pdb_id and _PDB_ID_RE.match(req.pdb_id.strip()) else None
        validation = analyze_pdb_structure(req.pdb_text, pdb_id=req.pdb_id, source_url=req.source_url, wwpdb_metrics=wwpdb)
        safe_name = _safe_pdb_filename(req.filename, req.pdb_id)
        split_manifest = build_split_manifest(
            req.pdb_text,
            req.pdb_id,
            source_sha256=computed_hash,
            kept_chains=req.kept_chains,
            retained_metals=req.retained_metals,
            altloc_policy=req.altloc_policy,
        )
        split_out = split_pdb_for_handoff(
            req.pdb_text,
            req.pdb_id or safe_name.rsplit('.', 1)[0],
            kept_chains=req.kept_chains,
            retained_metals=req.retained_metals,
            retained_buffers=req.retained_buffers,
            keep_waters=req.keep_waters,
            ref_ligand_id=req.ref_ligand_id,
            altloc_policy=req.altloc_policy,
        )
        split_manifest.update({
            'retained_buffers': sorted({b.strip() for b in req.retained_buffers if b and b.strip()}),
            'keep_waters': bool(req.keep_waters),
            'stripped_waters': 0 if req.keep_waters else split_manifest.get('stripped_waters', 0),
            'ref_ligand_id': split_out['ref_ligand_id'],
            'apo_filename': split_out['apo_filename'],
            'ref_ligand_filename': split_out['ref_ligand_filename'],
            'stage_ref_as_ligand': bool(req.stage_ref_as_ligand),
        })
        payload = {
            'handoff_id': req.handoff_id,
            'epoch': req.epoch,
            'filename': safe_name,
            'actual_name': validation.get('actual_name') or req.pdb_id,
            'pdb_text': req.pdb_text,
            'apo_filename': split_out['apo_filename'],
            'apo_pdb_text': split_out['apo_pdb_text'],
            'ref_ligand_id': split_out['ref_ligand_id'],
            'ref_ligand_filename': split_out['ref_ligand_filename'],
            'ref_ligand_pdb_text': split_out['ref_ligand_pdb_text'],
            'stage_ref_as_ligand': bool(req.stage_ref_as_ligand),
            'sha256': computed_hash,
            'notes': req.notes,
            'validation': validation,
            'split_manifest': split_manifest,
        }
        sess['status'] = 'committed'
        sess['committed_at'] = now
        sess['payload'] = payload
        sess['payloads'] = [payload]
    return {
        'status': 'committed',
        'handoff_id': req.handoff_id,
        'filename': safe_name,
        'sha256': computed_hash,
        'validation': validation,
        'split_manifest': split_manifest,
    }


@router.post('/receptor/strucora/commit_batch')
def commit_strucora_batch(req: CommitBatchRequest, request: Request):
    """Commit multiple validated PDB structures in one atomic transactional handoff."""
    _require_studio_header(request)
    now = time.time()
    with _LOCK:
        _prune_expired_sessions(now)
        sess = _SESSIONS.get(req.handoff_id)
        if not sess:
            raise HTTPException(status_code=404, detail='Handoff session expired or not found.')
        if int(sess['epoch']) != int(req.epoch):
            sess['status'] = 'stale_epoch'
            raise HTTPException(status_code=409, detail='Handoff epoch is stale; reopen Get PDB from DockForge.')

        committed: list[dict[str, Any]] = []
        for item in req.items:
            computed_hash = _sha256_text(item.pdb_text)
            if item.sha256 and item.sha256.strip().lower() != computed_hash.lower():
                sess['status'] = 'checksum_mismatch'
                raise HTTPException(status_code=409, detail=f'SHA-256 mismatch on {item.filename or item.pdb_id}.')
            wwpdb = fetch_wwpdb_validation_metrics(item.pdb_id) if item.pdb_id and _PDB_ID_RE.match(item.pdb_id.strip()) else None
            validation = analyze_pdb_structure(item.pdb_text, pdb_id=item.pdb_id, source_url=item.source_url, wwpdb_metrics=wwpdb)
            safe_name = _safe_pdb_filename(item.filename, item.pdb_id)
            split_manifest = build_split_manifest(
                item.pdb_text,
                item.pdb_id,
                source_sha256=computed_hash,
                kept_chains=item.kept_chains,
                retained_metals=item.retained_metals,
                altloc_policy=item.altloc_policy,
            )
            split_out = split_pdb_for_handoff(
                item.pdb_text,
                item.pdb_id or safe_name.rsplit('.', 1)[0],
                kept_chains=item.kept_chains,
                retained_metals=item.retained_metals,
                retained_buffers=item.retained_buffers,
                keep_waters=item.keep_waters,
                ref_ligand_id=item.ref_ligand_id,
                altloc_policy=item.altloc_policy,
            )
            split_manifest.update({
                'retained_buffers': sorted({b.strip() for b in item.retained_buffers if b and b.strip()}),
                'keep_waters': bool(item.keep_waters),
                'stripped_waters': 0 if item.keep_waters else split_manifest.get('stripped_waters', 0),
                'ref_ligand_id': split_out['ref_ligand_id'],
                'apo_filename': split_out['apo_filename'],
                'ref_ligand_filename': split_out['ref_ligand_filename'],
                'stage_ref_as_ligand': bool(item.stage_ref_as_ligand),
            })
            committed.append({
                'handoff_id': req.handoff_id,
                'epoch': req.epoch,
                'filename': safe_name,
                'actual_name': validation.get('actual_name') or item.pdb_id,
                'pdb_text': item.pdb_text,
                'apo_filename': split_out['apo_filename'],
                'apo_pdb_text': split_out['apo_pdb_text'],
                'ref_ligand_id': split_out['ref_ligand_id'],
                'ref_ligand_filename': split_out['ref_ligand_filename'],
                'ref_ligand_pdb_text': split_out['ref_ligand_pdb_text'],
                'stage_ref_as_ligand': bool(item.stage_ref_as_ligand),
                'sha256': computed_hash,
                'notes': item.notes,
                'validation': validation,
                'split_manifest': split_manifest,
            })

        sess['status'] = 'committed'
        sess['committed_at'] = now
        sess['payload'] = committed[0]
        sess['payloads'] = committed

    return {
        'status': 'committed',
        'handoff_id': req.handoff_id,
        'count': len(committed),
        'filenames': [c['filename'] for c in committed],
        'split_manifests': [c['split_manifest'] for c in committed],
    }


@router.get('/receptor/strucora/session/{handoff_id}')
def get_strucora_session(handoff_id: str, request: Request, consume: bool = False):
    _require_studio_header(request)
    now = time.time()
    with _LOCK:
        _prune_expired_sessions(now)
        sess = _SESSIONS.get(handoff_id)
        if not sess:
            raise HTTPException(status_code=404, detail='Handoff session not found or expired.')
        out = {
            'handoff_id': sess['handoff_id'],
            'epoch': sess['epoch'],
            'status': sess['status'],
            'payload': sess['payload'],
            'payloads': sess.get('payloads') or ([sess['payload']] if sess['payload'] else []),
        }
        if consume and sess['status'] == 'committed':
            sess['status'] = 'consumed'
            sess['payload'] = None
            sess['payloads'] = []
    return out
