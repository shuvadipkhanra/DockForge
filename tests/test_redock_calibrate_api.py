"""Unit tests for Phase 2 diagnosis-driven Re-Docking Auto-Calibration."""
import base64
from pathlib import Path

from backend.engine.redock_calibrate import (
    MIN_AUTOBOX_ADD,
    RedockCalibrationStore,
    export_calibration_csv,
    split_sdf_poses,
)


def _b64(text: str) -> str:
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def _sample_sdf(poses_meta: list[tuple[float, float, float]]) -> str:
    blocks = []
    for idx, (aff, cnn_s, cnn_a) in enumerate(poses_meta, 1):
        blocks.append(
            f"pose_{idx}\n  RDKit\n\n  1  0  0  0  0  0  0  0  0  0999 V2000\n"
            f"    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
            f"M  END\n"
            f">  <minimizedAffinity>\n{aff}\n\n"
            f">  <CNNscore>\n{cnn_s}\n\n"
            f">  <CNNaffinity>\n{cnn_a}\n\n"
            f"$$$$"
        )
    return "\n".join(blocks) + "\n"


def _base_payload(**overrides):
    p = {
        'name': '4jx9 Calibration',
        'mode': 'auto',
        'engine': 'gnina',
        'cutoff_angstrom': 2.0,
        'unbiased_conformer': True,
        'seed': 42,
        'autobox_add': 2.0,  # Intentionally below 4.0 A floor to test anti-cheat
        'receptor': {'name': 'apo.pdb', 'data_base64': _b64('ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00 20.00           C  \n')},
        'reference_ligand': {'name': 'ccl.sdf', 'data_base64': _b64(_sample_sdf([(-7.0, 0.9, 6.5)]))},
    }
    p.update(overrides)
    return p


def test_split_sdf_poses_extracts_gnina_metrics():
    poses = split_sdf_poses(_sample_sdf([(-6.5, 0.45, 5.8), (-6.1, 0.91, 6.9)]))
    assert len(poses) == 2
    assert poses[0]['metrics']['affinity'] == -6.5
    assert poses[1]['metrics']['cnn_score'] == 0.91
    assert poses[1]['metrics']['cnn_affinity'] == 6.9


def test_anti_cheat_floor_and_scoring_gap_zero_cost_rerank(tmp_path: Path):
    store = RedockCalibrationStore(tmp_path / 'cal.sqlite3')
    rec, inputs = store.create_calibration(_base_payload(autobox_add=1.5))

    # Anti-cheat floor enforced
    assert inputs['autobox_add'] == MIN_AUTOBOX_ADD
    assert any('anti-cheat floor' in n for n in rec['guardrail_notes'])

    dock_calls = []
    sdf_two = _sample_sdf([(-7.2, 0.30, 5.1), (-6.8, 0.94, 7.2)])
    poses_two = split_sdf_poses(sdf_two)

    def fake_dock(req):
        dock_calls.append(req)
        return f'job_{len(dock_calls)}', poses_two

    def fake_qc(wp):
        if wp['mode'] == 'unbiased_conformer':
            return {'ok': True, 'method': 'etkdgv3_mmff94', 'sdf_data': sdf_two}
        # Pose 1 is decoy (3.5 A), Pose 2 is native (1.1 A) -> scoring_gap until re-ranked by CNNscore
        first_id = wp['poses'][0]['id']
        if first_id == 'pose_2':
            return {
                'summary': {
                    'top1_rmsd': 1.1, 'best_rmsd': 1.1, 'best_pose_label': 'Pose 2',
                    'top1_physics_pass': True, 'top1_tier_verdict': 'strict_pass',
                    'diagnosis': 'success', 'recommendation': 'Passed.',
                },
                'poses': [{'id': 'pose_2', 'clash_count': 0, 'min_vdw_ratio': 0.95, 'chirality_preserved': True}],
            }
        return {
            'summary': {
                'top1_rmsd': 3.5, 'best_rmsd': 1.1, 'best_pose_label': 'Pose 2',
                'top1_physics_pass': True, 'top1_tier_verdict': 'fail',
                'diagnosis': 'scoring_gap', 'recommendation': 'Re-rank.',
            },
            'poses': [{'id': 'pose_1', 'clash_count': 0, 'min_vdw_ratio': 0.92, 'chirality_preserved': True}],
        }

    done = store.execute_calibration(rec['id'], inputs, dock_fn=fake_dock, qc_fn=fake_qc)
    assert done['status'] == 'passed'
    assert len(dock_calls) == 1  # Zero-cost re-rank avoided a second dock!
    assert len(done['rungs']) == 2
    assert done['rungs'][1]['code'] == 'rung_2a_rerank'
    assert done['locked_config']['rank_by'] in ('cnn_score', 'cnn_affinity')
    assert done['locked_config']['validated_top1_rmsd'] == 1.1
    assert done['starting_conformer_method'] == 'etkdgv3_mmff94'

    csv_out = export_calibration_csv(done)
    assert 'rung_1_baseline' in csv_out and 'rung_2a_rerank' in csv_out


def test_sampling_gap_escalates_to_cnn_refinement_and_locks(tmp_path: Path):
    store = RedockCalibrationStore(tmp_path / 'cal.sqlite3')
    rec, inputs = store.create_calibration(_base_payload(cutoff_angstrom=2.5))

    sdf_one = _sample_sdf([(-6.5, 0.85, 6.2)])
    poses_one = split_sdf_poses(sdf_one)
    seen_cnn = []

    def fake_dock(req):
        seen_cnn.append(req.get('cnn_scoring'))
        return f'job_{len(seen_cnn)}', poses_one

    def fake_qc(wp):
        if wp['mode'] == 'unbiased_conformer':
            return {'ok': True, 'method': 'etkdgv3_mmff94', 'sdf_data': sdf_one}
        # Succeed on Rung 3 (cnn_scoring='refinement')
        if seen_cnn[-1] == 'refinement':
            return {
                'summary': {
                    'top1_rmsd': 2.15, 'best_rmsd': 2.15, 'best_pose_label': 'Pose 1',
                    'top1_physics_pass': True, 'top1_tier_verdict': 'accepted_pass',
                    'diagnosis': 'success', 'recommendation': 'Accepted pass.',
                },
                'poses': [{'id': 'pose_1', 'clash_count': 0, 'min_vdw_ratio': 0.90, 'chirality_preserved': True}],
            }
        return {
            'summary': {
                'top1_rmsd': 3.4, 'best_rmsd': 3.1, 'best_pose_label': 'Pose 1',
                'top1_physics_pass': True, 'top1_tier_verdict': 'fail',
                'diagnosis': 'sampling_gap', 'recommendation': 'Increase sampling.',
            },
            'poses': [{'id': 'pose_1', 'clash_count': 0, 'min_vdw_ratio': 0.88, 'chirality_preserved': True}],
        }

    done = store.execute_calibration(rec['id'], inputs, dock_fn=fake_dock, qc_fn=fake_qc)
    assert done['status'] == 'passed'
    assert seen_cnn == ['rescore', 'rescore', 'refinement']
    assert done['locked_config']['cnn_scoring'] == 'refinement'
    assert done['locked_config']['tier_verdict'] == 'accepted_pass'


def test_hard_stop_after_4_rungs_emits_structural_diagnostics(tmp_path: Path):
    store = RedockCalibrationStore(tmp_path / 'cal.sqlite3')
    rec, inputs = store.create_calibration(_base_payload())

    sdf_one = _sample_sdf([(-5.2, 0.40, 4.5)])
    poses_one = split_sdf_poses(sdf_one)

    def fake_dock(req):
        return 'job_fail', poses_one

    def fake_qc(wp):
        if wp['mode'] == 'unbiased_conformer':
            return {'ok': True, 'method': 'etkdgv3_mmff94', 'sdf_data': sdf_one}
        return {
            'summary': {
                'top1_rmsd': 4.1, 'best_rmsd': 3.2, 'best_pose_label': 'Pose 1',
                'top1_physics_pass': True, 'top1_tier_verdict': 'fail',
                'diagnosis': 'sampling_gap', 'recommendation': 'Still failing.',
            },
            'poses': [{'id': 'pose_1', 'clash_count': 0, 'min_vdw_ratio': 0.85, 'chirality_preserved': True}],
        }

    done = store.execute_calibration(rec['id'], inputs, dock_fn=fake_dock, qc_fn=fake_qc)
    assert done['status'] == 'failed'
    assert len(done['rungs']) == 4
    assert done['locked_config'] is None
    assert len(done['structural_diagnostics']) >= 4


def test_crystal_local_refinement_preserves_blank_sdf_header_and_populates_metrics(tmp_path: Path):
    """GNINA .pdb inputs emit 3 blank header lines before V2000; split_sdf_poses must keep them intact."""
    blank_header_sdf = (
        "\n\n\n"
        "  2  1  0  0  0  0  0  0  0  0999 V2000\n"
        "    1.0000    2.0000    3.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    2.5000    2.0000    3.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "  1  2  1  0  0  0  0\n"
        "M  END\n"
        "> <minimizedAffinity>\n-9.42\n\n"
        "> <CNNscore>\n0.88\n\n"
        "> <CNNaffinity>\n7.91\n\n"
        "$$$$\n"
    )
    poses = split_sdf_poses(blank_header_sdf)
    assert len(poses) == 1
    pose_lines = poses[0]['data'].splitlines()
    assert pose_lines[3].endswith('V2000')
    assert pose_lines[3].startswith('  2  1')

    store = RedockCalibrationStore(tmp_path / 'cal.sqlite3')
    payload = _base_payload(mode='manual', unbiased_conformer=False)
    rec, runtime_inputs = store.create_calibration(payload)

    seen_pose_headers = []

    def fake_dock(_req):
        return 'job-crystal-1', poses

    def fake_qc(wp):
        assert wp['mode'] == 'redock_bench'
        first_lines = wp['poses'][0]['data'].splitlines()
        seen_pose_headers.append(first_lines[3])
        return {
            'summary': {
                'total_poses': 1,
                'evaluated_poses': 1,
                'cutoff_angstrom': 2.0,
                'top1_rmsd': 1.39,
                'best_rmsd': 1.39,
                'best_pose_label': 'Pose 1',
                'top1_physics_pass': True,
                'top1_tier_verdict': 'strict_pass',
                'diagnosis': 'success',
                'recommendation': 'Top-1 pose reproduces crystal binding mode (strict <= 2.0 A) with clean physics.',
            },
            'poses': [{
                'id': 'pose_1',
                'label': 'Pose 1',
                'rmsd_angstrom': 1.39,
                'clash_count': 0,
                'min_vdw_ratio': 0.94,
                'chirality_preserved': True,
                'strain_kcal': 3.2,
                'buried_sasa_a2': 380.0,
                'buried_pct': 82.5,
                'plif_recovery_pct': 88.0,
                'plif_tanimoto': 0.76,
            }],
        }

    done = store.execute_calibration(rec['id'], runtime_inputs, dock_fn=fake_dock, qc_fn=fake_qc)
    assert done['starting_conformer_method'] == 'crystal_local_refinement'
    assert done['status'] == 'passed'
    assert seen_pose_headers and seen_pose_headers[0].endswith('V2000')
    rung = done['rungs'][0]
    assert rung['top1_rmsd'] == 1.39
    assert rung['top1_clash_count'] == 0
    assert rung['top1_chirality_preserved'] is True
    assert rung['top1_strain_kcal'] == 3.2
    assert rung['top1_buried_pct'] == 82.5
    assert rung['top1_plif_recovery_pct'] == 88.0
    assert rung['tier_verdict'] == 'strict_pass'


def test_crystal_local_refinement_surfaces_explicit_error_on_zero_poses(tmp_path: Path):
    """0 poses must surface an explicit execution error rather than silently recording no_data."""
    store = RedockCalibrationStore(tmp_path / 'cal_err.sqlite3')
    payload = _base_payload(mode='manual', unbiased_conformer=False)
    rec, runtime_inputs = store.create_calibration(payload)

    done = store.execute_calibration(
        rec['id'],
        runtime_inputs,
        dock_fn=lambda _req: ('job-empty', []),
        qc_fn=lambda _wp: {},
    )
    assert done['status'] == 'error'
    assert '0 parsable poses' in (done.get('error') or '')
    assert done['rungs'] == []


def test_needs_bond_order_perception_flags_all_single_bond_pdb():
    """PDB/PDBQT ligands loaded as all-single-bond graphs must route to bond-order perception."""
    from backend.qc_worker import _needs_bond_order_perception

    class _Bond:
        def __init__(self, order=1.0, aromatic=False):
            self._order = order
            self._aromatic = aromatic

        def GetIsAromatic(self):
            return self._aromatic

        def GetBondTypeAsDouble(self):
            return self._order

    class _Mol:
        def __init__(self, bonds):
            self._bonds = bonds

        def GetNumBonds(self):
            return len(self._bonds)

        def GetBonds(self):
            return self._bonds

    all_single = _Mol([_Bond(1.0, False), _Bond(1.0, False)])
    with_arom = _Mol([_Bond(1.0, False), _Bond(1.5, True)])
    assert _needs_bond_order_perception(all_single, 'pdb') is True
    assert _needs_bond_order_perception(all_single, 'pdbqt') is True
    assert _needs_bond_order_perception(all_single, 'sdf') is False
    assert _needs_bond_order_perception(with_arom, 'pdb') is False
