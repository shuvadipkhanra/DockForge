"""Diagnosis-driven, PoseBusters-grade Re-Docking Auto-Calibration orchestrator."""
from __future__ import annotations

import base64
import csv
import gzip
from backend.engine.redock_provenance import build_pymol_overlay, collect_software_versions, estimate_resolved_box, sha256_text
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Callable
from uuid import uuid4

from backend.engine.command import output_path as engine_output_path
from backend.engine.spec import SpecError, parse_request
from backend.engine.store import EngineJobLimit, EngineRefused

MIN_AUTOBOX_ADD = 4.0
MIN_BOX_SIZE = 15.0
MAX_RUNGS = 4
JOB_POLL_INTERVAL = 0.5
JOB_TIMEOUT_SECONDS = 900.0


class CalibrationError(ValueError):
    """Invalid calibration request or configuration."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _decode_b64_text(data_b64: str) -> str:
    return base64.b64decode(data_b64).decode('utf-8', errors='replace')


def _encode_b64_text(text: str) -> str:
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def _ext_from_name(name: str, default: str = 'sdf') -> str:
    suffix = Path(str(name or '')).suffix.lstrip('.').lower()
    return suffix if suffix in ('sdf', 'mol2', 'pdb', 'pdbqt', 'mol') else default


def _parse_sdf_props(block: str) -> dict[str, float]:
    """Extract numeric docking score tags from a single SDF pose block."""
    props: dict[str, float] = {}
    pattern = re.compile(r'>\s*<([^>]+)>\s*\n([^\n]+)')
    for key, val in pattern.findall(block):
        k = key.strip()
        try:
            props[k] = float(val.strip().split()[0])
        except (ValueError, IndexError):
            continue
    return props


def _preserve_sdf_header(chunk: str, is_first: bool) -> str:
    """Keep V2000/V3000 3-line headers intact (GNINA .pdb inputs emit leading blank lines)."""
    norm = chunk.replace('\r\n', '\n').replace('\r', '\n')
    if not is_first and norm.startswith('\n'):
        norm = norm[1:]
    norm = norm.rstrip()
    if not norm.strip():
        return ''
    lines = norm.split('\n')
    for i, ln in enumerate(lines[:4]):
        if ln.rstrip().endswith(('V2000', 'V3000')):
            if i < 3:
                lines = [''] * (3 - i) + lines
            break
    return '\n'.join(lines)


def split_sdf_poses(sdf_text: str) -> list[dict[str, Any]]:
    """Split a multi-record SDF string into pose dicts with extracted scores."""
    poses: list[dict[str, Any]] = []
    if not sdf_text or not sdf_text.strip():
        return poses
    raw_blocks = sdf_text.split('$$$$')
    idx = 0
    for b_idx, chunk in enumerate(raw_blocks):
        cleaned = _preserve_sdf_header(chunk, b_idx == 0)
        if not cleaned or len(cleaned.splitlines()) < 4:
            continue
        idx += 1
        props = _parse_sdf_props(cleaned)
        affinity = props.get('minimizedAffinity')
        if affinity is None:
            affinity = props.get('affinity') or props.get('SCORE')
        cnn_score = props.get('CNNscore')
        cnn_affinity = props.get('CNNaffinity')
        poses.append({
            'id': f'pose_{idx}',
            'label': f'Pose {idx}',
            'data': cleaned + '\n$$$$\n',
            'ext': 'sdf',
            'score': affinity,
            'metrics': {
                'affinity': affinity,
                'cnn_score': cnn_score,
                'cnn_affinity': cnn_affinity,
            },
        })
    return poses


def _enforce_box_guardrails(autobox_add: float | None, box: dict | None) -> tuple[float, dict | None, list[str]]:
    """Enforce anti-cheat minimum box padding (>= 4.0 A) and dimension (>= 15.0 A)."""
    notes: list[str] = []
    eff_add = MIN_AUTOBOX_ADD if autobox_add is None else float(autobox_add)
    if eff_add < MIN_AUTOBOX_ADD:
        notes.append(f'Enforced anti-cheat floor: autobox_add raised from {eff_add:.1f} A to {MIN_AUTOBOX_ADD:.1f} A.')
        eff_add = MIN_AUTOBOX_ADD
    eff_box = None
    if isinstance(box, dict):
        eff_box = dict(box)
        for axis in ('size_x', 'size_y', 'size_z'):
            if axis in eff_box and isinstance(eff_box[axis], (int, float)):
                if float(eff_box[axis]) < MIN_BOX_SIZE:
                    notes.append(f'Enforced anti-cheat floor: {axis} raised to {MIN_BOX_SIZE:.1f} A.')
                    eff_box[axis] = MIN_BOX_SIZE
    return eff_add, eff_box, notes


def _structural_diagnostics(last_rung: dict | None, cutoff: float) -> list[str]:
    """Return actionable structural biology diagnostics when all bounded rungs fail."""
    diags = [
        f'All bounded calibration rungs exceeded the {cutoff:.1f} A acceptance cutoff; halting to prevent parameter overfitting.',
        'Check conserved bridging waters: structural water molecules forming >= 2 H-bonds between pocket and ligand may have been stripped during receptor prep.',
        'Check catalytic metals and cofactors: verify Zn2+/Mg2+/Fe2+, heme, or NAD/FAD cofactors were retained inside the active site.',
        'Check protonation and tautomers: verify physiological pH (7.4) states for ionizable ligand groups and pocket Histidine (HID/HIE/HIP) / Asp / Glu residues.',
        'Check covalent linkage or induced-fit flexibility: non-covalent rigid docking cannot recover covalent bonds or large loop rearrangements.',
    ]
    if last_rung and last_rung.get('diagnosis') == 'physics_fail':
        diags.insert(
            1,
            'Top-1 pose achieved low RMSD but failed physical plausibility (steric clashes < 0.75x vdW or stereochemistry inversion); inspect receptor clashes and ligand chirality.',
        )
    return diags


class RedockCalibrationStore:
    """SQLite persistence + diagnosis-driven calibration state machine."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=30.0)
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.execute(
                """CREATE TABLE IF NOT EXISTS redock_calibrations (
                       id TEXT PRIMARY KEY,
                       project_id TEXT,
                       status TEXT NOT NULL,
                       payload_json TEXT NOT NULL,
                       created_at TEXT NOT NULL,
                       updated_at TEXT NOT NULL
                   )"""
            )

    def _save(self, rec: dict) -> None:
        rec['updated_at'] = _utc_now()
        with self._lock, self._connect() as con:
            con.execute(
                """INSERT INTO redock_calibrations (id, project_id, status, payload_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       status = excluded.status,
                       payload_json = excluded.payload_json,
                       updated_at = excluded.updated_at""",
                (
                    rec['id'],
                    rec.get('project_id'),
                    rec['status'],
                    json.dumps(rec),
                    rec['created_at'],
                    rec['updated_at'],
                ),
            )

    def get(self, calibration_id: str) -> dict | None:
        with self._connect() as con:
            row = con.execute(
                'SELECT payload_json FROM redock_calibrations WHERE id = ?',
                (calibration_id,),
            ).fetchone()
        return json.loads(row['payload_json']) if row else None

    def list(self, project_id: str | None = None, limit: int = 50) -> list[dict]:
        with self._connect() as con:
            if project_id:
                rows = con.execute(
                    'SELECT payload_json FROM redock_calibrations WHERE project_id = ? ORDER BY created_at DESC LIMIT ?',
                    (project_id, int(limit)),
                ).fetchall()
            else:
                rows = con.execute(
                    'SELECT payload_json FROM redock_calibrations ORDER BY created_at DESC LIMIT ?',
                    (int(limit),),
                ).fetchall()
        return [json.loads(r['payload_json']) for r in rows]

    def create_calibration(self, payload: dict) -> tuple[dict, dict]:
        """Validate request, persist initial record, and return (record, runtime_inputs)."""
        if not isinstance(payload, dict):
            raise CalibrationError('Request must be a JSON object')

        receptor = payload.get('receptor')
        if not isinstance(receptor, dict) or not receptor.get('name') or not receptor.get('data_base64'):
            raise CalibrationError('receptor object with name and data_base64 is required')

        ref_lig = payload.get('reference_ligand')
        if not isinstance(ref_lig, dict) or not ref_lig.get('name') or not ref_lig.get('data_base64'):
            raise CalibrationError('reference_ligand object with name and data_base64 is required')

        autobox_ligand = payload.get('autobox_ligand') or ref_lig
        box = payload.get('box')

        mode = str(payload.get('mode') or 'auto').strip().lower()
        if mode not in ('auto', 'manual'):
            raise CalibrationError('mode must be "auto" or "manual"')

        engine = str(payload.get('engine') or 'gnina').strip().lower()
        if engine not in ('gnina', 'vina'):
            raise CalibrationError('engine must be "gnina" or "vina"')

        try:
            cutoff = float(payload.get('cutoff_angstrom', 2.0))
        except (TypeError, ValueError):
            raise CalibrationError('cutoff_angstrom must be a number') from None
        cutoff = round(max(1.0, min(5.0, cutoff)), 2)

        unbiased = bool(payload.get('unbiased_conformer', True))
        try:
            seed = int(payload.get('seed', 42))
        except (TypeError, ValueError):
            seed = 42

        eff_add, eff_box, guardrail_notes = _enforce_box_guardrails(payload.get('autobox_add'), box)

        cid = str(uuid4())
        now = _utc_now()
        rec = {
            'id': cid,
            'project_id': payload.get('project_id'),
            'name': str(payload.get('name') or f'Re-Docking Calibration ({ref_lig["name"]})').strip()[:120],
            'mode': mode,
            'engine': engine,
            'cutoff_angstrom': cutoff,
            'unbiased_conformer': unbiased,
            'starting_conformer_method': None,
            'seed': seed,
            'receptor_name': str(receptor['name'])[:120],
            'reference_ligand_name': str(ref_lig['name'])[:120],
            'software_versions': collect_software_versions(),
            'input_provenance': {'receptor_sha256': sha256_text(_decode_b64_text(receptor['data_base64'])), 'reference_ligand_sha256': sha256_text(_decode_b64_text(ref_lig['data_base64']))},
            'resolved_box': estimate_resolved_box(_decode_b64_text(ref_lig['data_base64']), _ext_from_name(ref_lig['name']), eff_add, eff_box),
            'guardrail_notes': guardrail_notes,
            'status': 'queued',
            'current_rung': 0,
            'max_rungs': 1 if mode == 'manual' else MAX_RUNGS,
            'rungs': [],
            'locked_config': None,
            'best_rung': None,
            'structural_diagnostics': [],
            'error': None,
            'created_at': now,
            'updated_at': now,
        }
        self._save(rec)

        runtime_inputs = {
            'receptor': receptor,
            'reference_ligand': ref_lig,
            'autobox_ligand': autobox_ligand if not eff_box else payload.get('autobox_ligand'),
            'autobox_add': eff_add,
            'box': eff_box,
            'device': payload.get('device'),
            'cpu_threads': payload.get('cpu_threads'),
            'exhaustiveness': payload.get('exhaustiveness'),
            'num_modes': payload.get('num_modes'),
            'cnn_scoring': payload.get('cnn_scoring'),
        }
        return rec, runtime_inputs

    def execute_calibration(
        self,
        calibration_id: str,
        runtime_inputs: dict,
        *,
        dock_fn: Callable[[dict], tuple[str | None, list[dict[str, Any]]]],
        qc_fn: Callable[[dict], dict],
    ) -> dict:
        """Run the bounded diagnosis-driven calibration ladder synchronously."""
        rec = self.get(calibration_id)
        if rec is None:
            raise CalibrationError('Calibration record not found')

        rec['status'] = 'running'
        self._save(rec)

        try:
            rec_text = _decode_b64_text(runtime_inputs['receptor']['data_base64'])
            ref_text = _decode_b64_text(runtime_inputs['reference_ligand']['data_base64'])
            ref_ext = _ext_from_name(runtime_inputs['reference_ligand']['name'], default='mol2')

            # Step 0: Prepare unbiased starting conformer (if enabled)
            dock_ligand = dict(runtime_inputs['reference_ligand'])
            if rec['unbiased_conformer']:
                unb = qc_fn({
                    'mode': 'unbiased_conformer',
                    'ligand_data': ref_text,
                    'ligand_ext': ref_ext,
                    'seed': rec['seed'],
                })
                sdf_data = str(unb.get('sdf_data') or '')
                if not sdf_data.strip():
                    raise RuntimeError('Unbiased conformer generator returned empty SDF')
                dock_ligand = {
                    'name': f"{Path(runtime_inputs['reference_ligand']['name']).stem}_unbiased.sdf",
                    'data_base64': _encode_b64_text(sdf_data),
                }
                rec['starting_conformer_method'] = str(unb.get('method') or 'etkdgv3')
            else:
                rec['starting_conformer_method'] = 'crystal_local_refinement'
            self._save(rec)

            cutoff = float(rec['cutoff_angstrom'])
            engine = rec['engine']
            base_add = float(runtime_inputs['autobox_add'])

            def _eval_poses(poses: list[dict[str, Any]], label: str) -> dict:
                if not poses:
                    raise RuntimeError(f'{label}: docking engine returned 0 parsable poses.')
                qc_poses = [
                    {
                        'id': p['id'],
                        'label': p['label'],
                        'data': p['data'],
                        'ext': p.get('ext', 'sdf'),
                        **({'score': p['score']} if isinstance(p.get('score'), (int, float)) else {}),
                    }
                    for p in poses
                ]
                res = qc_fn({
                    'mode': 'redock_bench',
                    'bench_name': label,
                    'reference_data': ref_text,
                    'reference_ext': ref_ext,
                    'receptor_data': rec_text,
                    'cutoff_angstrom': cutoff,
                    'poses': qc_poses,
                })
                summ = (res or {}).get('summary') or {}
                if summ.get('diagnosis') == 'no_data' or summ.get('evaluated_poses') == 0:
                    detail = summ.get('recommendation') or 'Pose coordinates could not be parsed against the reference ligand.'
                    raise RuntimeError(f'{label}: pose evaluation failed (0/{len(qc_poses)} poses parsed). {detail}')
                return res

            def _make_dock_req(params: dict) -> dict:
                req: dict[str, Any] = {
                    'receptor': runtime_inputs['receptor'],
                    'ligand': dock_ligand,
                    'engine': engine,
                    'run_mode': 'dock',
                    'exhaustiveness': int(params['exhaustiveness']),
                    'num_modes': int(params['num_modes']),
                    'seed': int(rec['seed']),
                }
                if rec.get('project_id'):
                    req['project_id'] = rec['project_id']
                if runtime_inputs.get('box'):
                    req['box'] = runtime_inputs['box']
                if runtime_inputs.get('autobox_ligand'):
                    req['autobox_ligand'] = runtime_inputs['autobox_ligand']
                    req['autobox_add'] = max(MIN_AUTOBOX_ADD, float(params['autobox_add']))
                if engine != 'vina':
                    req['cnn_scoring'] = params.get('cnn_scoring', 'rescore')
                    if runtime_inputs.get('device') in ('gpu', 'cpu'):
                        req['device'] = runtime_inputs['device']
                if runtime_inputs.get('cpu_threads'):
                    req['cpu_threads'] = int(runtime_inputs['cpu_threads'])
                return req

            def _record_rung(
                rung_no: int,
                rung_code: str,
                rung_name: str,
                params: dict,
                job_id: str | None,
                qc_res: dict,
            ) -> dict:
                summary = qc_res.get('summary') or {}
                poses_out = qc_res.get('poses') or []
                top1_pose = poses_out[0] if poses_out else {}
                passed = (
                    summary.get('diagnosis') == 'success'
                    and summary.get('top1_rmsd') is not None
                    and float(summary['top1_rmsd']) <= cutoff
                    and summary.get('top1_physics_pass') is not False
                )
                entry = {
                    'rung': rung_no,
                    'code': rung_code,
                    'name': rung_name,
                    'job_id': job_id,
                    'params': params,
                    'top1_rmsd': summary.get('top1_rmsd'),
                    'best_rmsd': summary.get('best_rmsd'),
                    'top1_vina_affinity': top1_pose.get('affinity') if top1_pose.get('affinity') is not None else top1_pose.get('minimizedAffinity'),
                    'top1_cnn_score': top1_pose.get('cnn_score') if top1_pose.get('cnn_score') is not None else top1_pose.get('CNNscore'),
                    'top1_cnn_affinity': top1_pose.get('cnn_affinity') if top1_pose.get('cnn_affinity') is not None else top1_pose.get('CNNaffinity'),
                    'best_pose_label': summary.get('best_pose_label'),
                    'top1_clash_count': top1_pose.get('clash_count'),
                    'top1_min_vdw_ratio': top1_pose.get('min_vdw_ratio'),
                    'top1_chirality_preserved': top1_pose.get('chirality_preserved'),
                    'top1_strain_kcal': top1_pose.get('strain_kcal'),
                    'top1_buried_sasa_a2': top1_pose.get('buried_sasa_a2'),
                    'top1_buried_pct': top1_pose.get('buried_pct'),
                    'top1_pb_geom_status': (top1_pose.get('geometry') or {}).get('status') if isinstance(top1_pose.get('geometry'), dict) else None,
                    'top1_plif_recovery_pct': top1_pose.get('plif_recovery_pct'),
                    'top1_plif_tanimoto': top1_pose.get('plif_tanimoto'),
                    'top1_physics_pass': summary.get('top1_physics_pass'),
                    'tier_verdict': summary.get('top1_tier_verdict') or 'no_data',
                    'diagnosis': summary.get('diagnosis') or 'no_data',
                    'recommendation': summary.get('recommendation') or '',
                    'passed': bool(passed),
                    'completed_at': _utc_now(),
                }
                rec['rungs'].append(entry)
                rec['current_rung'] = rung_no
                valid_rungs = [r for r in rec['rungs'] if isinstance(r.get('top1_rmsd'), (int, float))]
                if valid_rungs:
                    rec['best_rung'] = min(valid_rungs, key=lambda r: float(r['top1_rmsd']))
                self._save(rec)
                return entry

            def _lock_and_finish(winning_rung: dict) -> dict:
                p = dict(winning_rung['params'])
                rec['status'] = 'passed'
                rec['locked_config'] = {
                    'engine': engine,
                    'exhaustiveness': p.get('exhaustiveness'),
                    'num_modes': p.get('num_modes'),
                    'autobox_add': p.get('autobox_add'),
                    'cnn_scoring': p.get('cnn_scoring'),
                    'rank_by': p.get('rank_by', 'default'),
                    'seed': rec['seed'],
                    'validated_top1_rmsd': winning_rung['top1_rmsd'],
                    'validated_cutoff_angstrom': cutoff,
                    'tier_verdict': winning_rung['tier_verdict'],
                    'starting_conformer_method': rec['starting_conformer_method'],
                    'winning_rung': winning_rung['code'],
                }
                self._save(rec)
                return rec

            # --- RUNG 1: Baseline (or Manual single rung) ---
            r1_params = {
                'exhaustiveness': int(runtime_inputs.get('exhaustiveness') or 8),
                'num_modes': int(runtime_inputs.get('num_modes') or 9),
                'autobox_add': base_add,
                'cnn_scoring': str(runtime_inputs.get('cnn_scoring') or 'rescore') if engine != 'vina' else None,
                'rank_by': 'default',
            }
            r1_job_id, r1_poses = dock_fn(_make_dock_req(r1_params))
            r1_qc = _eval_poses(r1_poses, 'Rung 1 — Baseline')
            r1 = _record_rung(1, 'rung_1_baseline', 'Baseline', r1_params, r1_job_id, r1_qc)

            if r1['passed']:
                return _lock_and_finish(r1)

            if rec['mode'] == 'manual':
                rec['status'] = 'failed'
                rec['structural_diagnostics'] = _structural_diagnostics(r1, cutoff)
                self._save(rec)
                return rec

            # --- RUNG 2A: Zero-cost Re-Rank (only on scoring_gap) ---
            if r1['diagnosis'] == 'scoring_gap' and r1_poses:
                best_rerank_qc = None
                best_rerank_metric = None
                candidates = [
                    ('cnn_score', True),
                    ('cnn_affinity', True),
                    ('affinity', False),
                ]
                for metric_key, reverse_sort in candidates:
                    scored = [p for p in r1_poses if isinstance((p.get('metrics') or {}).get(metric_key), (int, float))]
                    if len(scored) < 2:
                        continue
                    reordered = sorted(scored, key=lambda p: float(p['metrics'][metric_key]), reverse=reverse_sort)
                    # Append any un-scored poses at the end
                    seen_ids = {p['id'] for p in reordered}
                    reordered.extend(p for p in r1_poses if p['id'] not in seen_ids)
                    qc_try = _eval_poses(reordered, f'Rung 2A — Re-Rank ({metric_key})')
                    t1 = (qc_try.get('summary') or {}).get('top1_rmsd')
                    if best_rerank_qc is None or (
                        isinstance(t1, (int, float))
                        and (
                            best_rerank_qc['summary'].get('top1_rmsd') is None
                            or float(t1) < float(best_rerank_qc['summary']['top1_rmsd'])
                        )
                    ):
                        best_rerank_qc = qc_try
                        best_rerank_metric = metric_key
                if best_rerank_qc is not None and best_rerank_metric is not None:
                    r2a_params = dict(r1_params, rank_by=best_rerank_metric)
                    r2a = _record_rung(2, 'rung_2a_rerank', f'Re-Rank ({best_rerank_metric})', r2a_params, r1_job_id, best_rerank_qc)
                    if r2a['passed']:
                        return _lock_and_finish(r2a)

            # --- RUNG 2B: Deep Search ---
            r2b_params = {
                'exhaustiveness': max(16, int(r1_params['exhaustiveness'])),
                'num_modes': max(20, int(r1_params['num_modes'])),
                'autobox_add': base_add,
                'cnn_scoring': 'rescore' if engine != 'vina' else None,
                'rank_by': 'default',
            }
            r2b_job_id, r2b_poses = dock_fn(_make_dock_req(r2b_params))
            r2b_qc = _eval_poses(r2b_poses, 'Rung 2B — Deep Search')
            r2b = _record_rung(len(rec['rungs']) + 1, 'rung_2b_deep_search', 'Deep Search', r2b_params, r2b_job_id, r2b_qc)
            if r2b['passed']:
                return _lock_and_finish(r2b)

            # --- RUNG 3: CNN Refinement (or Vina High Exhaustiveness) ---
            r3_params = {
                'exhaustiveness': 16 if engine != 'vina' else 24,
                'num_modes': 20,
                'autobox_add': base_add,
                'cnn_scoring': 'refinement' if engine != 'vina' else None,
                'rank_by': 'default',
            }
            r3_label = 'CNN Refinement' if engine != 'vina' else 'Vina Deep Search'
            r3_job_id, r3_poses = dock_fn(_make_dock_req(r3_params))
            r3_qc = _eval_poses(r3_poses, f'Rung 3 — {r3_label}')
            r3 = _record_rung(len(rec['rungs']) + 1, 'rung_3_refinement', r3_label, r3_params, r3_job_id, r3_qc)
            if r3['passed']:
                return _lock_and_finish(r3)

            # --- RUNG 4: Expanded Pocket (capped at MAX_RUNGS) ---
            if len(rec['rungs']) < MAX_RUNGS:
                r4_params = {
                    'exhaustiveness': 24,
                    'num_modes': 20,
                    'autobox_add': max(6.0, base_add + 2.0),
                    'cnn_scoring': 'refinement' if engine != 'vina' else None,
                    'rank_by': 'default',
                }
                r4_job_id, r4_poses = dock_fn(_make_dock_req(r4_params))
                r4_qc = _eval_poses(r4_poses, 'Rung 4 — Expanded Pocket')
                r4 = _record_rung(len(rec['rungs']) + 1, 'rung_4_expanded_pocket', 'Expanded Pocket', r4_params, r4_job_id, r4_qc)
                if r4['passed']:
                    return _lock_and_finish(r4)

            # Hard stop: emit honest structural biology diagnostics
            rec['status'] = 'failed'
            last_rung = rec['rungs'][-1] if rec['rungs'] else None
            rec['structural_diagnostics'] = _structural_diagnostics(last_rung, cutoff)
            self._save(rec)
            return rec

        except Exception as exc:
            rec['status'] = 'error'
            rec['error'] = str(exc)[:300]
            self._save(rec)
            return rec


def make_engine_dock_fn(engine_store) -> Callable[[dict], tuple[str | None, list[dict[str, Any]]]]:
    """Build a synchronous dock_fn backed by DockForge's EngineStore."""

    def _dock(req: dict) -> tuple[str | None, list[dict[str, Any]]]:
        spec = parse_request(req)
        created = None
        wait_start = time.monotonic()
        while created is None:
            try:
                created = engine_store.create(spec)
            except EngineJobLimit:
                if time.monotonic() - wait_start > 120.0:
                    raise RuntimeError('Engine queue remained full for 120s') from None
                time.sleep(1.0)
            except (SpecError, EngineRefused) as exc:
                raise RuntimeError(f'Engine rejected docking rung: {exc}') from None

        job_id = created['id']
        project_id = req.get('project_id')
        start = time.monotonic()
        while True:
            job = engine_store.get(job_id)
            if job is None:
                raise RuntimeError(f'Engine job {job_id} disappeared')
            status = str(job.get('status') or '').lower()
            if status in ('succeeded', 'completed', 'done'):
                break
            if status in ('failed', 'cancelled', 'error'):
                raise RuntimeError(f'Engine job {job_id} ended with status "{status}"')
            if time.monotonic() - start > JOB_TIMEOUT_SECONDS:
                raise RuntimeError(f'Engine job {job_id} timed out after {int(JOB_TIMEOUT_SECONDS)}s')
            time.sleep(JOB_POLL_INTERVAL)

        job_dir = engine_store._job_dir(job_id, project_id)
        out_file = engine_output_path(job_dir)
        if not out_file.exists():
            for cand in sorted(job_dir.glob('*.sdf')):
                if cand.name not in ('ligand.sdf', 'autobox_ligand.sdf'):
                    out_file = cand
                    break
        if not out_file.exists():
            raise RuntimeError(f'Engine job {job_id} finished without an output SDF file')
        raw_bytes = out_file.read_bytes()
        if raw_bytes[:2] == b'\x1f\x8b' or out_file.suffix.lower() == '.gz':
            raw_bytes = gzip.decompress(raw_bytes)
        sdf_text = raw_bytes.decode('utf-8', errors='replace')
        poses = split_sdf_poses(sdf_text)
        if not poses:
            raise RuntimeError(f'Engine job {job_id} output {out_file.name} contained 0 parsable SDF poses')
        return job_id, poses

    return _dock


def export_calibration_csv(rec: dict) -> str:
    """Render a publication-ready CSV audit trail for a calibration run."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        'Rung', 'Code', 'Name', 'Engine', 'Exhaustiveness', 'Num Modes',
        'Autobox Add (A)', 'CNN Scoring', 'Rank By', 'Top-1 RMSD (A)',
        'Best-of-N RMSD (A)', 'Top-1 Clashes', 'Min vdW Ratio',
        'Chirality Preserved', 'Physics Pass', 'Tier Verdict', 'Diagnosis', 'Passed',
    ])
    for r in rec.get('rungs', []):
        p = r.get('params') or {}
        writer.writerow([
            r.get('rung', ''),
            r.get('code', ''),
            r.get('name', ''),
            rec.get('engine', ''),
            p.get('exhaustiveness', ''),
            p.get('num_modes', ''),
            p.get('autobox_add', ''),
            p.get('cnn_scoring', '') or 'none',
            p.get('rank_by', 'default'),
            '' if r.get('top1_rmsd') is None else r['top1_rmsd'],
            '' if r.get('best_rmsd') is None else r['best_rmsd'],
            '' if r.get('top1_clash_count') is None else r['top1_clash_count'],
            '' if r.get('top1_min_vdw_ratio') is None else r['top1_min_vdw_ratio'],
            '' if r.get('top1_chirality_preserved') is None else r['top1_chirality_preserved'],
            '' if r.get('top1_physics_pass') is None else r['top1_physics_pass'],
            r.get('tier_verdict', ''),
            r.get('diagnosis', ''),
            r.get('passed', False),
        ])
    return buf.getvalue()


def export_pymol_overlay(rec: dict, engine_store) -> str:
    return build_pymol_overlay(rec, engine_store, err_cls=CalibrationError)
