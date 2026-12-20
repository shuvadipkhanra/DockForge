"""Sequential Multi-Ligand Batch Queue & Glide-Style 3-Tier Virtual Screening Funnel."""
from __future__ import annotations

import asyncio
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
from uuid import uuid4

from backend.engine.command import output_path
from backend.engine.proc import SAFE_PATH
from backend.engine.hardware import detect_hardware_profile
from backend.engine.spec import SpecError, parse_request
from backend.engine.store import EngineJobConflict, EngineJobLimit, EngineRefused

MAX_CAMPAIGN_LIGANDS = 500
TERMINAL_JOB_STATUSES = frozenset({'succeeded', 'failed', 'cancelled', 'interrupted'})
CAMPAIGN_MODES = ('batch', 'vsw_funnel')
TAG_RE = re.compile(r'>\s*<([^>]+)>\s*\r?\n([^\r\n]*)')


class ScreeningError(ValueError):
    """Client-safe validation or state error for screening campaigns."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def default_vsw_preset(hardware: dict | None = None) -> dict:
    """Return Glide-style 3-Tier VSW defaults tuned to the detected hardware profile."""
    hw = hardware or detect_hardware_profile()
    rec = hw.get('recommended') or {}
    gnina_cpu = int(rec.get('gnina_cpu') or 6)
    vina_cpu = int(rec.get('vina_cpu') or 6)
    device = 'gpu' if hw.get('gpu_available') else 'cpu'
    return {
        'mode': 'vsw_funnel',
        'hardware_tier': hw.get('tier', 'laptop_safe'),
        'prefilter': {
            'enabled': True,
            'max_mw': 500.0,
            'max_clogp': 5.0,
            'max_hbd': 5,
            'max_hba': 10,
            'max_tpsa': 140.0,
            'max_rotatable_bonds': 10,
            'max_lipinski_violations': 1,
            'exclude_pains': True,
        },
        'tiers': [
            {
                'tier': 1,
                'name': 'Fast Screen (HTVS)',
                'enabled': True,
                'engine': 'vina',
                'run_mode': 'dock',
                'exhaustiveness': 4,
                'num_modes': 3,
                'cnn_scoring': 'none',
                'device': 'cpu',
                'cpu_threads': vina_cpu,
                'keep_percent': 50.0,
                'keep_top_n': None,
                'rank_by': 'affinity',
            },
            {
                'tier': 2,
                'name': 'Standard Dock (SP)',
                'enabled': True,
                'engine': 'gnina',
                'run_mode': 'dock',
                'exhaustiveness': 8,
                'num_modes': 9,
                'cnn_scoring': 'rescore',
                'device': device,
                'cpu_threads': gnina_cpu,
                'keep_percent': 25.0,
                'keep_top_n': None,
                'rank_by': 'cnn_vs',
            },
            {
                'tier': 3,
                'name': 'Precision Refine (XP)',
                'enabled': True,
                'engine': 'gnina',
                'run_mode': 'dock',
                'exhaustiveness': 16,
                'num_modes': 9,
                'cnn_scoring': 'rescore',
                'device': device,
                'cpu_threads': gnina_cpu,
                'keep_percent': 100.0,
                'keep_top_n': 10,
                'rank_by': 'cnn_vs',
            },
        ],
    }


def _split_sdf_blocks(sdf_text: str) -> list[tuple[str, str]]:
    """Split a multi-record SDF or Tripos MOL2 text into [(name, block), ...]."""
    out: list[tuple[str, str]] = []
    if '@<TRIPOS>MOLECULE' in sdf_text and '$$$$' not in sdf_text:
        parts = sdf_text.split('@<TRIPOS>MOLECULE')
        for idx, chunk in enumerate(parts[1:], start=1):
            body = chunk.strip('\r\n')
            if not body.strip():
                continue
            lines = body.splitlines()
            mol_name = lines[0].strip() if lines else ''
            name = (mol_name if mol_name and not mol_name.startswith('#') else f'lig_{idx}')[:120]
            out.append((name, '@<TRIPOS>MOLECULE\n' + body + '\n'))
        return out
    for idx, raw in enumerate(sdf_text.split('$$$$'), start=1):
        block = raw.strip('\r\n')
        if not block.strip():
            continue
        if '@<TRIPOS>MOLECULE' in block:
            for m_name, m_block in _split_sdf_blocks(block):
                out.append((m_name, m_block))
            continue
        first_line = block.splitlines()[0].strip() if block.splitlines() else ''
        name = (first_line or f'lig_{idx}')[:120]
        out.append((name, block + '\n$$$$\n'))
    return out


def _evaluate_rdkit_triage(mol, prefilter: dict) -> tuple[dict, str, str]:
    """Compute physicochemical descriptors and apply Stage 0 pre-filters."""
    from rdkit.Chem import Descriptors, FilterCatalog, Lipinski, rdMolDescriptors

    mw = round(float(Descriptors.MolWt(mol)), 2)
    clogp = round(float(Descriptors.MolLogP(mol)), 2)
    hbd = int(Lipinski.NumHDonors(mol))
    hba = int(Lipinski.NumHAcceptors(mol))
    tpsa = round(float(rdMolDescriptors.CalcTPSA(mol)), 2)
    rotb = int(Lipinski.NumRotatableBonds(mol))

    pains_alert = ''
    try:
        params = FilterCatalog.FilterCatalogParams()
        params.AddCatalog(FilterCatalog.FilterCatalogParams.FilterCatalogs.PAINS)
        catalog = FilterCatalog.FilterCatalog(params)
        entry = catalog.GetFirstMatch(mol)
        if entry is not None:
            pains_alert = entry.GetDescription()
    except Exception:
        pains_alert = ''

    props = {
        'mw': mw,
        'clogp': clogp,
        'hbd': hbd,
        'hba': hba,
        'tpsa': tpsa,
        'rotatable_bonds': rotb,
        'pains_alert': pains_alert,
    }
    if not prefilter.get('enabled', False):
        return props, 'passed', ''

    reasons: list[str] = []
    lipinski_violations = 0
    if mw > float(prefilter.get('max_mw', 500.0)):
        lipinski_violations += 1
    if clogp > float(prefilter.get('max_clogp', 5.0)):
        lipinski_violations += 1
    if hbd > int(prefilter.get('max_hbd', 5)):
        lipinski_violations += 1
    if hba > int(prefilter.get('max_hba', 10)):
        lipinski_violations += 1

    max_vio = int(prefilter.get('max_lipinski_violations', 1))
    if lipinski_violations > max_vio:
        reasons.append(f'Lipinski violations ({lipinski_violations} > {max_vio})')
    if tpsa > float(prefilter.get('max_tpsa', 140.0)):
        reasons.append(f'TPSA {tpsa} > {prefilter.get("max_tpsa", 140.0)}')
    if rotb > int(prefilter.get('max_rotatable_bonds', 10)):
        reasons.append(f'Rotatable bonds {rotb} > {prefilter.get("max_rotatable_bonds", 10)}')
    if prefilter.get('exclude_pains', True) and pains_alert:
        reasons.append(f'PAINS alert: {pains_alert}')

    if reasons:
        return props, 'filtered', '; '.join(reasons)
    return props, 'passed', ''



TRIAGE_WORKER = Path(__file__).resolve().parent / 'screening_triage_worker.py'


def _run_external_rdkit_triage(payload: dict) -> list[dict] | None:
    try:
        from backend.api.prolif import _prolif_python
        py = _prolif_python()
    except Exception:
        py = None
    if py is None:
        return None
    try:
        done = subprocess.run(
            [str(py), '-E', '-B', str(TRIAGE_WORKER)],
            input=json.dumps(payload).encode('utf-8'),
            capture_output=True,
            timeout=120,
            check=False,
            shell=False,
            env={'PATH': SAFE_PATH, 'LANG': 'C.UTF-8'},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    try:
        parsed = json.loads(done.stdout.decode('utf-8'))
        return parsed.get('ligands') if isinstance(parsed, dict) else None
    except (UnicodeDecodeError, ValueError):
        return None


def prepare_and_triage_ligands(
    *,
    smiles_records: list[dict] | None = None,
    ligand_sdf: str | None = None,
    prefilter: dict | None = None,
) -> list[dict]:
    """Ingest SMILES/CSV or multi-record SDF and apply Stage 0 RDKit triage."""
    pf = prefilter or {'enabled': False}
    has_smiles = bool(smiles_records)
    has_sdf = bool(ligand_sdf and ligand_sdf.strip())
    if not has_smiles and not has_sdf:
        raise ScreeningError('Provide either smiles_records or a multi-record ligand_sdf')
    if has_smiles and has_sdf:
        raise ScreeningError('Provide either smiles_records or ligand_sdf, not both')

    try:
        from rdkit import Chem
        from rdkit.Chem import AllChem
        rdkit_ok = True
    except ImportError:
        Chem = None
        AllChem = None
        rdkit_ok = False

    ligands: list[dict] = []

    if has_smiles:
        if not isinstance(smiles_records, list) or len(smiles_records) > MAX_CAMPAIGN_LIGANDS:
            raise ScreeningError(f'smiles_records must contain 1 to {MAX_CAMPAIGN_LIGANDS} ligands')
        if not rdkit_ok:
            ext = _run_external_rdkit_triage({'smiles_records': smiles_records, 'prefilter': pf})
            if ext is not None:
                return ext
            raise ScreeningError('RDKit is required to prepare SMILES libraries for screening')
        for idx, item in enumerate(smiles_records, start=1):
            if not isinstance(item, dict):
                raise ScreeningError(f'SMILES record {idx} must be an object')
            smi = str(item.get('smiles', '')).strip()
            name = (str(item.get('name', '')).strip() or f'mol_{idx}')[:120]
            mol = Chem.MolFromSmiles(smi) if smi else None
            if mol is None:
                ligands.append({
                    'idx': idx, 'name': name, 'smiles': smi, 'sdf_text': '',
                    'triage_status': 'filtered', 'triage_reason': 'Invalid SMILES',
                    'mw': None, 'clogp': None, 'hbd': None, 'hba': None,
                    'tpsa': None, 'rotatable_bonds': None, 'pains_alert': '',
                })
                continue
            props, t_status, t_reason = _evaluate_rdkit_triage(mol, pf)
            sdf_block = ''
            if t_status == 'passed':
                mol3d = Chem.AddHs(mol)
                params = AllChem.ETKDGv3()
                params.randomSeed = 42
                rc = AllChem.EmbedMolecule(mol3d, params)
                if rc != 0:
                    params.useRandomCoords = True
                    rc = AllChem.EmbedMolecule(mol3d, params)
                if rc != 0:
                    t_status, t_reason = 'filtered', '3D conformer embedding failed'
                else:
                    try:
                        if AllChem.MMFFHasAllMoleculeParams(mol3d):
                            AllChem.MMFFOptimizeMolecule(mol3d, maxIters=200)
                        else:
                            AllChem.UFFOptimizeMolecule(mol3d, maxIters=200)
                    except Exception:
                        pass
                    mol3d.SetProp('_Name', name)
                    mol3d.SetProp('Input_SMILES', smi)
                    sdf_block = Chem.MolToMolBlock(mol3d) + '\n$$$$\n'
            ligands.append({
                'idx': idx, 'name': name, 'smiles': smi, 'sdf_text': sdf_block,
                'triage_status': t_status, 'triage_reason': t_reason,
                **props,
            })
    else:
        blocks = _split_sdf_blocks(ligand_sdf or '')
        if not blocks:
            raise ScreeningError('No valid SDF records found in ligand_sdf')
        if len(blocks) > MAX_CAMPAIGN_LIGANDS:
            raise ScreeningError(f'ligand_sdf exceeds maximum of {MAX_CAMPAIGN_LIGANDS} ligands per campaign')
        if not rdkit_ok and pf.get('enabled', False):
            ext = _run_external_rdkit_triage({'sdf_blocks': blocks, 'prefilter': pf})
            if ext is not None:
                return ext
        for idx, (name, block) in enumerate(blocks, start=1):
            if rdkit_ok:
                if '@<TRIPOS>MOLECULE' in block:
                    mol = Chem.MolFromMol2Block(block, sanitize=True, removeHs=False)
                    if mol is not None:
                        mol.SetProp('_Name', name)
                        block = Chem.MolToMolBlock(mol) + '\n$$$$\n'
                else:
                    mol = Chem.MolFromMolBlock(block, sanitize=True, removeHs=False)
                if mol is None:
                    ligands.append({
                        'idx': idx, 'name': name, 'smiles': '', 'sdf_text': '',
                        'triage_status': 'filtered', 'triage_reason': 'Unparseable SDF molecule',
                        'mw': None, 'clogp': None, 'hbd': None, 'hba': None,
                        'tpsa': None, 'rotatable_bonds': None, 'pains_alert': '',
                    })
                    continue
                smi = Chem.MolToSmiles(Chem.RemoveHs(mol))
                props, t_status, t_reason = _evaluate_rdkit_triage(mol, pf)
                ligands.append({
                    'idx': idx, 'name': name, 'smiles': smi, 'sdf_text': block,
                    'triage_status': t_status, 'triage_reason': t_reason,
                    **props,
                })
            else:
                ligands.append({
                    'idx': idx, 'name': name, 'smiles': '', 'sdf_text': block,
                    'triage_status': 'passed', 'triage_reason': '',
                    'mw': None, 'clogp': None, 'hbd': None, 'hba': None,
                    'tpsa': None, 'rotatable_bonds': None, 'pains_alert': '',
                })

    return ligands


def select_tier_survivors(
    scored_ligands: list[dict],
    *,
    keep_percent: float = 50.0,
    keep_top_n: int | None = None,
    rank_by: str = 'affinity',
) -> tuple[list[int], list[int]]:
    """Rank ligands from a completed tier and return (survivor_ids, eliminated_ids)."""
    if not scored_ligands:
        return [], []

    def sort_key(item: dict):
        if rank_by == 'cnn_vs':
            cvs = item.get('cnn_vs')
            if cvs is None and item.get('cnn_score') is not None and item.get('cnn_affinity') is not None:
                cvs = float(item['cnn_score']) * float(item['cnn_affinity'])
            if cvs is not None:
                return (-float(cvs), float(item.get('score') or 999.0), item['idx'])
        if rank_by == 'cnn_affinity' and item.get('cnn_affinity') is not None:
            return (-float(item['cnn_affinity']), float(item.get('score') or 999.0), item['idx'])
        if rank_by == 'cnn_score' and item.get('cnn_score') is not None:
            return (-float(item['cnn_score']), float(item.get('score') or 999.0), item['idx'])
        score = item.get('score')
        return (float(score) if score is not None else 999.0, item['idx'])

    ranked = sorted(scored_ligands, key=sort_key)
    pct = max(1.0, min(100.0, float(keep_percent or 100.0)))
    count = max(1, math.ceil(len(ranked) * (pct / 100.0)))
    if keep_top_n is not None and int(keep_top_n) >= 1:
        count = min(count, int(keep_top_n))
    survivors = [r['id'] for r in ranked[:count]]
    eliminated = [r['id'] for r in ranked[count:]]
    return survivors, eliminated


def _extract_top_pose_from_sdf_gz(gz_path: Path) -> dict:
    """Read docked.sdf.gz and return best pose affinity, CNN scores, and SDF text."""
    if not gz_path.is_file():
        return {'affinity': None, 'cnn_score': None, 'cnn_affinity': None, 'pose_sdf': ''}
    with gzip.open(gz_path, 'rt', encoding='utf-8', errors='replace') as fh:
        text = fh.read(8 * 1024 * 1024)
    blocks = [b.strip('\r\n') for b in text.split('$$$$') if b.strip()]
    if not blocks:
        return {'affinity': None, 'cnn_score': None, 'cnn_affinity': None, 'pose_sdf': ''}
    first = blocks[0]
    tags: dict[str, str] = {}
    for m in TAG_RE.finditer(first):
        k, v = m.group(1).strip(), m.group(2).strip()
        if k and k not in tags:
            tags[k] = v

    def _f(val: str | None) -> float | None:
        if not val:
            return None
        try:
            return float(val)
        except ValueError:
            return None

    aff = _f(tags.get('minimizedAffinity') or tags.get('Vina_affinity') or tags.get('affinity'))
    cnn_s = _f(tags.get('CNNscore') or tags.get('CNN_score'))
    cnn_a = _f(tags.get('CNNaffinity') or tags.get('CNN_affinity'))
    cnn_vs = _f(tags.get('CNN_VS'))
    if cnn_vs is None and cnn_s is not None and cnn_a is not None:
        cnn_vs = round(cnn_s * cnn_a, 4)
    return {
        'affinity': aff,
        'cnn_score': cnn_s,
        'cnn_affinity': cnn_a,
        'cnn_vs': cnn_vs,
        'pose_sdf': first + '\n$$$$\n',
    }


class ScreeningStore:
    """SQLite-backed store and strictly sequential 3-tier orchestrator."""

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)
        self.root = self.workspace / 'screening'
        self.db_file = self.root / 'campaigns.sqlite3'

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS campaigns (
                    id TEXT PRIMARY KEY,
                    project_id TEXT,
                    name TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage INTEGER NOT NULL DEFAULT 1,
                    config_json TEXT NOT NULL,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT
                );
                CREATE TABLE IF NOT EXISTS campaign_ligands (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id TEXT NOT NULL,
                    idx INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    smiles TEXT,
                    sdf_text TEXT,
                    triage_status TEXT NOT NULL,
                    triage_reason TEXT,
                    mw REAL,
                    clogp REAL,
                    hbd INTEGER,
                    hba INTEGER,
                    tpsa REAL,
                    rotatable_bonds INTEGER,
                    pains_alert TEXT,
                    stage_reached INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    job_id TEXT,
                    score_t1 REAL,
                    score_t2 REAL,
                    score_t3 REAL,
                    cnn_score REAL,
                    cnn_affinity REAL,
                    best_pose_sdf TEXT,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_cl_campaign ON campaign_ligands(campaign_id, idx);
            """)

    @contextmanager
    def _connect(self):
        self.root.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(self.db_file), timeout=30.0)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA foreign_keys = ON;')
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def create_campaign(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ScreeningError('Request must be a JSON object')
        mode = str(payload.get('mode') or 'vsw_funnel')
        if mode not in CAMPAIGN_MODES:
            raise ScreeningError('mode must be one of: ' + ', '.join(CAMPAIGN_MODES))
        name = str(payload.get('name') or ('VSW Campaign' if mode == 'vsw_funnel' else 'Multi-Ligand Batch')).strip()[:120]
        project_id = payload.get('project_id')

        receptor = payload.get('receptor')
        if not isinstance(receptor, dict) or not receptor.get('name') or not receptor.get('data_base64'):
            raise ScreeningError('receptor object with name and data_base64 is required')
        autobox_ligand = payload.get('autobox_ligand')
        box = payload.get('box')
        if not autobox_ligand and not box:
            raise ScreeningError('Either autobox_ligand or manual box is required')

        preset = default_vsw_preset()
        prefilter = payload.get('prefilter')
        if prefilter is None:
            prefilter = preset['prefilter'] if mode == 'vsw_funnel' else {'enabled': False}

        tiers = payload.get('tiers')
        if not tiers:
            if mode == 'vsw_funnel':
                tiers = preset['tiers']
            else:
                tiers = [{
                    'tier': 1,
                    'name': 'Multi-Ligand Batch',
                    'enabled': True,
                    'engine': payload.get('engine') or 'gnina',
                    'run_mode': payload.get('run_mode') or 'dock',
                    'exhaustiveness': payload.get('exhaustiveness') or 8,
                    'num_modes': payload.get('num_modes') or 9,
                    'cnn_scoring': payload.get('cnn_scoring') or 'rescore',
                    'device': payload.get('device') or preset['tiers'][1]['device'],
                    'cpu_threads': payload.get('cpu_threads') or preset['tiers'][1]['cpu_threads'],
                    'keep_percent': 100.0,
                    'keep_top_n': None,
                    'rank_by': 'affinity',
                }]
        enabled_tiers = [t for t in tiers if t.get('enabled', True)]
        if not enabled_tiers:
            raise ScreeningError('At least one screening tier must be enabled')

        ligands = prepare_and_triage_ligands(
            smiles_records=payload.get('smiles_records'),
            ligand_sdf=payload.get('ligand_sdf'),
            prefilter=prefilter,
        )
        passed_count = sum(1 for lig in ligands if lig['triage_status'] == 'passed')
        if passed_count == 0:
            raise ScreeningError('All ligands were filtered out during Stage 0 pre-filtering; relax filter thresholds.')

        cid = str(uuid4())
        now = _utc_now()
        first_stage = int(enabled_tiers[0]['tier'])
        config = {
            'receptor': receptor,
            'autobox_ligand': autobox_ligand,
            'autobox_add': payload.get('autobox_add'),
            'box': box,
            'prefilter': prefilter,
            'tiers': enabled_tiers,
        }

        with self._connect() as con:
            con.execute(
                """INSERT INTO campaigns (id, project_id, name, mode, status, current_stage, config_json, error, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'queued', ?, ?, NULL, ?, ?)""",
                (cid, project_id, name, mode, first_stage, json.dumps(config), now, now),
            )
            for lig in ligands:
                passed = lig['triage_status'] == 'passed'
                con.execute(
                    """INSERT INTO campaign_ligands (
                           campaign_id, idx, name, smiles, sdf_text,
                           triage_status, triage_reason, mw, clogp, hbd, hba, tpsa, rotatable_bonds, pains_alert,
                           stage_reached, status, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        cid, lig['idx'], lig['name'], lig['smiles'], lig['sdf_text'],
                        lig['triage_status'], lig['triage_reason'],
                        lig['mw'], lig['clogp'], lig['hbd'], lig['hba'], lig['tpsa'], lig['rotatable_bonds'], lig['pains_alert'],
                        first_stage if passed else 0,
                        'pending' if passed else 'filtered',
                        now,
                    ),
                )
        return self.get_campaign(cid)

    def _summarize_campaign(self, row: sqlite3.Row, ligands: list[sqlite3.Row], include_ligands: bool = True) -> dict:
        cfg = json.loads(row['config_json'])
        tiers_meta = []
        for t in cfg.get('tiers', []):
            t_num = int(t['tier'])
            entered = sum(1 for l in ligands if l['stage_reached'] >= t_num and l['triage_status'] == 'passed')
            done = sum(
                1 for l in ligands
                if l['triage_status'] == 'passed' and (
                    l['stage_reached'] > t_num
                    or (l['stage_reached'] == t_num and l['status'] in ('succeeded', 'eliminated', 'failed'))
                )
            )
            tiers_meta.append({
                'tier': t_num,
                'name': t.get('name', f'Tier {t_num}'),
                'engine': t.get('engine', 'gnina'),
                'keep_percent': t.get('keep_percent', 100.0),
                'keep_top_n': t.get('keep_top_n'),
                'entered': entered,
                'completed': done,
            })

        total = len(ligands)
        passed_triage = sum(1 for l in ligands if l['triage_status'] == 'passed')
        filtered_triage = total - passed_triage
        out = {
            'id': row['id'],
            'project_id': row['project_id'],
            'name': row['name'],
            'mode': row['mode'],
            'status': row['status'],
            'current_stage': row['current_stage'],
            'error': row['error'],
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
            'started_at': row['started_at'],
            'finished_at': row['finished_at'],
            'counts': {
                'total': total,
                'triage_passed': passed_triage,
                'triage_filtered': filtered_triage,
                'running': sum(1 for l in ligands if l['status'] == 'running'),
                'succeeded': sum(1 for l in ligands if l['status'] == 'succeeded'),
                'eliminated': sum(1 for l in ligands if l['status'] == 'eliminated'),
                'failed': sum(1 for l in ligands if l['status'] == 'failed'),
            },
            'tiers': tiers_meta,
        }
        if include_ligands:
            out['ligands'] = [
                {
                    'id': l['id'],
                    'idx': l['idx'],
                    'name': l['name'],
                    'smiles': l['smiles'],
                    'triage_status': l['triage_status'],
                    'triage_reason': l['triage_reason'],
                    'mw': l['mw'],
                    'clogp': l['clogp'],
                    'tpsa': l['tpsa'],
                    'pains_alert': l['pains_alert'],
                    'stage_reached': l['stage_reached'],
                    'status': l['status'],
                    'job_id': l['job_id'],
                    'score_t1': l['score_t1'],
                    'score_t2': l['score_t2'],
                    'score_t3': l['score_t3'],
                    'cnn_score': l['cnn_score'],
                    'cnn_affinity': l['cnn_affinity'],
                }
                for l in ligands
            ]
        return out

    def list_campaigns(self, project_id: str | None = None) -> list[dict]:
        with self._connect() as con:
            if project_id:
                rows = con.execute(
                    'SELECT * FROM campaigns WHERE project_id = ? ORDER BY created_at DESC', (project_id,)
                ).fetchall()
            else:
                rows = con.execute('SELECT * FROM campaigns ORDER BY created_at DESC').fetchall()
            out = []
            for row in rows:
                ligs = con.execute(
                    'SELECT * FROM campaign_ligands WHERE campaign_id = ? ORDER BY idx ASC', (row['id'],)
                ).fetchall()
                out.append(self._summarize_campaign(row, ligs, include_ligands=False))
            return out

    def get_campaign(self, campaign_id: str) -> dict | None:
        with self._connect() as con:
            row = con.execute('SELECT * FROM campaigns WHERE id = ?', (campaign_id,)).fetchone()
            if row is None:
                return None
            ligs = con.execute(
                'SELECT * FROM campaign_ligands WHERE campaign_id = ? ORDER BY idx ASC', (campaign_id,)
            ).fetchall()
            return self._summarize_campaign(row, ligs, include_ligands=True)

    def pause_campaign(self, campaign_id: str) -> dict | None:
        now = _utc_now()
        with self._connect() as con:
            row = con.execute('SELECT status FROM campaigns WHERE id = ?', (campaign_id,)).fetchone()
            if row is None:
                return None
            if row['status'] not in ('queued', 'running'):
                raise ScreeningError(f'Cannot pause campaign in status "{row["status"]}"')
            con.execute(
                'UPDATE campaigns SET status = ?, updated_at = ? WHERE id = ?',
                ('paused', now, campaign_id),
            )
        return self.get_campaign(campaign_id)

    def resume_campaign(self, campaign_id: str) -> dict | None:
        now = _utc_now()
        with self._connect() as con:
            row = con.execute('SELECT status FROM campaigns WHERE id = ?', (campaign_id,)).fetchone()
            if row is None:
                return None
            if row['status'] != 'paused':
                raise ScreeningError(f'Cannot resume campaign in status "{row["status"]}"')
            con.execute(
                'UPDATE campaigns SET status = ?, updated_at = ? WHERE id = ?',
                ('running', now, campaign_id),
            )
        return self.get_campaign(campaign_id)

    def cancel_campaign(self, campaign_id: str, engine_store=None) -> dict | None:
        now = _utc_now()
        active_job_id = None
        with self._connect() as con:
            row = con.execute('SELECT status FROM campaigns WHERE id = ?', (campaign_id,)).fetchone()
            if row is None:
                return None
            if row['status'] in ('succeeded', 'failed', 'cancelled'):
                return self.get_campaign(campaign_id)
            running_lig = con.execute(
                'SELECT id, job_id FROM campaign_ligands WHERE campaign_id = ? AND status = ? LIMIT 1',
                (campaign_id, 'running'),
            ).fetchone()
            if running_lig is not None:
                active_job_id = running_lig['job_id']
                con.execute(
                    'UPDATE campaign_ligands SET status = ?, updated_at = ? WHERE id = ?',
                    ('cancelled', now, running_lig['id']),
                )
            con.execute(
                'UPDATE campaign_ligands SET status = ?, updated_at = ? WHERE campaign_id = ? AND status = ?',
                ('cancelled', now, campaign_id, 'pending'),
            )
            con.execute(
                'UPDATE campaigns SET status = ?, finished_at = ?, updated_at = ? WHERE id = ?',
                ('cancelled', now, now, campaign_id),
            )
        if active_job_id and engine_store is not None:
            try:
                engine_store.cancel(active_job_id)
            except (EngineJobConflict, Exception):
                pass
        return self.get_campaign(campaign_id)

    def export_top_hits_sdf(self, campaign_id: str) -> str | None:
        with self._connect() as con:
            row = con.execute('SELECT id FROM campaigns WHERE id = ?', (campaign_id,)).fetchone()
            if row is None:
                return None
            ligs = con.execute(
                """SELECT name, stage_reached, score_t1, score_t2, score_t3, cnn_score, best_pose_sdf
                   FROM campaign_ligands
                   WHERE campaign_id = ? AND best_pose_sdf IS NOT NULL AND best_pose_sdf != ''
                   ORDER BY stage_reached DESC,
                            COALESCE(score_t3, score_t2, score_t1, 999.0) ASC""",
                (campaign_id,),
            ).fetchall()
        chunks: list[str] = []
        for l in ligs:
            block = str(l['best_pose_sdf']).strip()
            if block.endswith('$$$$'):
                block = block[:-4].rstrip()
            tags = [
                f'> <DockForge_Ligand>\n{l["name"]}\n',
                f'> <DockForge_Stage>\n{l["stage_reached"]}\n',
            ]
            if l['score_t1'] is not None:
                tags.append(f'> <DockForge_Tier1_Affinity>\n{l["score_t1"]}\n')
            if l['score_t2'] is not None:
                tags.append(f'> <DockForge_Tier2_Affinity>\n{l["score_t2"]}\n')
            if l['score_t3'] is not None:
                tags.append(f'> <DockForge_Tier3_Affinity>\n{l["score_t3"]}\n')
            chunks.append(block + '\n' + '\n'.join(tags) + '\n$$$$\n')
        return ''.join(chunks)

    def tick(self, engine_store) -> bool:
        """Advance active screening campaign by strictly 1 sequential step. Returns True if work progressed."""
        if engine_store is None:
            return False
        now = _utc_now()
        with self._connect() as con:
            camp = con.execute(
                "SELECT * FROM campaigns WHERE status IN ('running', 'queued') ORDER BY CASE status WHEN 'running' THEN 0 ELSE 1 END, created_at ASC LIMIT 1"
            ).fetchone()
            if camp is None:
                return False

            cid = camp['id']
            cfg = json.loads(camp['config_json'])
            tiers = cfg.get('tiers', [])
            cur_stage = int(camp['current_stage'])
            tier_cfg = next((t for t in tiers if int(t['tier']) == cur_stage), None)
            if tier_cfg is None:
                con.execute(
                    "UPDATE campaigns SET status = 'failed', error = ?, finished_at = ?, updated_at = ? WHERE id = ?",
                    (f'Invalid tier {cur_stage}', now, now, cid),
                )
                return True

            if camp['status'] == 'queued':
                con.execute(
                    "UPDATE campaigns SET status = 'running', started_at = COALESCE(started_at, ?), updated_at = ? WHERE id = ?",
                    (now, now, cid),
                )

            # 1. Check if a ligand job is currently running; enforce strict 1-at-a-time execution
            running = con.execute(
                "SELECT * FROM campaign_ligands WHERE campaign_id = ? AND status = 'running' LIMIT 1",
                (cid,),
            ).fetchone()
            if running is not None:
                job = engine_store.get(running['job_id']) if running['job_id'] else None
                if job is None:
                    con.execute(
                        "UPDATE campaign_ligands SET status = 'failed', updated_at = ? WHERE id = ?",
                        (now, running['id']),
                    )
                    return True
                j_status = job.get('status')
                if j_status not in TERMINAL_JOB_STATUSES:
                    return False  # Still running on EngineJobStore; wait cleanly

                if j_status == 'succeeded':
                    gz = output_path(engine_store._job_dir(running['job_id']))
                    parsed = _extract_top_pose_from_sdf_gz(gz)
                    score_col = f'score_t{cur_stage}' if cur_stage in (1, 2, 3) else 'score_t1'
                    con.execute(
                        f"""UPDATE campaign_ligands
                            SET status = 'succeeded', {score_col} = ?,
                                cnn_score = COALESCE(?, cnn_score),
                                cnn_affinity = COALESCE(?, cnn_affinity),
                                best_pose_sdf = CASE WHEN ? != '' THEN ? ELSE best_pose_sdf END,
                                updated_at = ?
                            WHERE id = ?""",
                        (
                            parsed['affinity'], parsed['cnn_score'], parsed['cnn_affinity'],
                            parsed['pose_sdf'], parsed['pose_sdf'], now, running['id'],
                        ),
                    )
                else:
                    con.execute(
                        "UPDATE campaign_ligands SET status = 'failed', updated_at = ? WHERE id = ?",
                        (now, running['id']),
                    )
                return True

            # 2. Pick next pending ligand in current stage
            nxt = con.execute(
                "SELECT * FROM campaign_ligands WHERE campaign_id = ? AND stage_reached = ? AND status = 'pending' ORDER BY idx ASC LIMIT 1",
                (cid, cur_stage),
            ).fetchone()
            if nxt is not None:
                req = {
                    'receptor': cfg['receptor'],
                    'ligand': {
                        'name': f'lig_{nxt["idx"]}.sdf',
                        'data_base64': base64.b64encode((nxt['sdf_text'] or '').encode('utf-8')).decode('ascii'),
                    },
                    'engine': tier_cfg.get('engine', 'gnina'),
                    'run_mode': tier_cfg.get('run_mode', 'dock'),
                }
                if cfg.get('autobox_ligand'):
                    req['autobox_ligand'] = cfg['autobox_ligand']
                    if cfg.get('autobox_add') is not None:
                        req['autobox_add'] = cfg['autobox_add']
                if cfg.get('box'):
                    req['box'] = cfg['box']
                if camp['project_id']:
                    req['project_id'] = camp['project_id']
                for opt in ('exhaustiveness', 'num_modes', 'cpu_threads'):
                    if tier_cfg.get(opt) is not None:
                        req[opt] = tier_cfg[opt]
                if req['engine'] != 'vina':
                    if tier_cfg.get('cnn_scoring'):
                        req['cnn_scoring'] = tier_cfg['cnn_scoring']
                    if tier_cfg.get('device') in ('gpu', 'cpu'):
                        req['device'] = tier_cfg['device']

                try:
                    spec = parse_request(req)
                    created = engine_store.create(spec)
                except (SpecError, EngineRefused) as exc:
                    con.execute(
                        "UPDATE campaign_ligands SET status = 'failed', triage_reason = ?, updated_at = ? WHERE id = ?",
                        (str(exc)[:200], now, nxt['id']),
                    )
                    return True
                except EngineJobLimit:
                    return False  # Queue temporarily full; retry next tick

                con.execute(
                    "UPDATE campaign_ligands SET status = 'running', job_id = ?, updated_at = ? WHERE id = ?",
                    (created['id'], now, nxt['id']),
                )
                return True

            # 3. Current stage finished: either promote survivors to next tier or complete campaign
            tier_order = [int(t['tier']) for t in tiers]
            pos = tier_order.index(cur_stage)
            if pos + 1 < len(tier_order):
                next_stage = tier_order[pos + 1]
                score_col = f'score_t{cur_stage}' if cur_stage in (1, 2, 3) else 'score_t1'
                done_ligs = con.execute(
                    f"SELECT id, idx, {score_col} AS score, cnn_score, cnn_affinity FROM campaign_ligands WHERE campaign_id = ? AND stage_reached = ? AND status = 'succeeded'",
                    (cid, cur_stage),
                ).fetchall()
                survivor_ids, eliminated_ids = select_tier_survivors(
                    [dict(r) for r in done_ligs],
                    keep_percent=float(tier_cfg.get('keep_percent') or 50.0),
                    keep_top_n=tier_cfg.get('keep_top_n'),
                    rank_by=str(tier_cfg.get('rank_by') or 'affinity'),
                )
                if not survivor_ids:
                    con.execute(
                        "UPDATE campaigns SET status = 'failed', error = 'No ligands succeeded in current tier', finished_at = ?, updated_at = ? WHERE id = ?",
                        (now, now, cid),
                    )
                    return True
                for lid in survivor_ids:
                    con.execute(
                        "UPDATE campaign_ligands SET stage_reached = ?, status = 'pending', job_id = NULL, updated_at = ? WHERE id = ?",
                        (next_stage, now, lid),
                    )
                for lid in eliminated_ids:
                    con.execute(
                        "UPDATE campaign_ligands SET status = 'eliminated', updated_at = ? WHERE id = ?",
                        (now, lid),
                    )
                con.execute(
                    "UPDATE campaigns SET current_stage = ?, updated_at = ? WHERE id = ?",
                    (next_stage, now, cid),
                )
                return True

            con.execute(
                "UPDATE campaigns SET status = 'succeeded', finished_at = ?, updated_at = ? WHERE id = ?",
                (now, now, cid),
            )
            return True


async def screening_worker(screening_store: ScreeningStore, engine_store) -> None:
    """Background loop that advances screening campaigns strictly sequentially."""
    while True:
        try:
            await asyncio.to_thread(screening_store.tick, engine_store)
        except Exception:
            pass
        await asyncio.sleep(0.5)
