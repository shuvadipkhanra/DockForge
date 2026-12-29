from __future__ import annotations

import csv
import io

from backend.api.posebusters_batch import (
    BATCH_CSV_COLUMNS,
    POSEBUSTERS_CHECKS,
    build_affinity_vs_cnn_svg,
    build_affinity_vs_rmsd_svg,
    compute_batch_metrics,
    normalize_pose_rows,
    render_posebusters_batch_csv,
)


def _all_pass() -> dict[str, bool]:
    return {k: True for k in POSEBUSTERS_CHECKS}


def test_deterministic_sort_and_na_serialization():
    poses = [
        {
            "pose_id": "ligB_2",
            "ligand_id": "LigB",
            "rank": 2,
            "affinity": -7.4,
            "cnn_score": 0.62,
            "checks": {**_all_pass(), "bond_lengths": False},
        },
        {
            "pose_id": "ligA_1",
            "ligand_id": "LigA",
            "rank": 1,
            "affinity_kcal_mol": -9.2,
            "cnn_score": 0.89,
            "rmsd_ref_a": 1.15,
            "posebusters": {"checks": _all_pass()},
        },
        {
            "pose_id": "ligA_unranked",
            "ligand_id": "LigA",
            "affinity_kcal_mol": -6.1,
        },
    ]

    csv_text = render_posebusters_batch_csv(poses)
    parsed = list(csv.DictReader(io.StringIO(csv_text)))
    assert tuple(parsed[0].keys()) == BATCH_CSV_COLUMNS
    assert [r["pose_id"] for r in parsed] == ["ligA_1", "ligA_unranked", "ligB_2"]

    assert parsed[0]["pb_pass_count"] == "8"
    assert parsed[0]["pb_overall"] == "PASS"
    assert parsed[1]["pb_pass_count"] == "NA"
    assert parsed[1]["pb_overall"] == "NA"
    assert parsed[1]["rmsd_ref_a"] == "NA"
    assert parsed[2]["pb_pass_count"] == "7"
    assert parsed[2]["pb_overall"] == "FAIL"
    assert parsed[2]["bond_lengths"] == "FAIL"


def test_batch_metrics_and_top_k_rmsd():
    poses = [
        {"pose_id": "a1", "ligand_id": "A", "rank": 1, "affinity": -9.5, "cnn_score": 0.91, "rmsd": 1.2, "checks": _all_pass()},
        {"pose_id": "a2", "ligand_id": "A", "rank": 2, "affinity": -8.5, "cnn_score": 0.78, "rmsd": 2.4, "checks": _all_pass()},
        {"pose_id": "b1", "ligand_id": "B", "rank": 1, "affinity": -8.0, "cnn_score": 0.70, "rmsd": 3.1, "checks": {**_all_pass(), "sanitization": False}},
        {"pose_id": "b2", "ligand_id": "B", "rank": 2, "affinity": -7.8, "cnn_score": 0.68, "rmsd": 1.8, "checks": _all_pass()},
    ]
    rows = normalize_pose_rows(poses)
    metrics = compute_batch_metrics(rows, rmsd_cutoff_a=2.0)

    assert metrics["total_poses"] == 4
    assert metrics["pb_pass_count"] == 3
    assert metrics["pb_evaluated_count"] == 4
    assert metrics["pb_pass_rate"] == 0.75
    assert metrics["top1_rmsd_success_rate"] == 0.5
    assert metrics["top3_rmsd_success_rate"] == 1.0
    assert metrics["affinity_cnn_pearson_r"] is not None
    assert metrics["affinity_rmsd_spearman_rho"] is not None


def test_svg_plots_non_empty_and_empty_fallback():
    empty_cnn = build_affinity_vs_cnn_svg([])
    empty_rmsd = build_affinity_vs_rmsd_svg([])
    assert "<svg" in empty_cnn and "No affinity vs. CNN score pairs available" in empty_cnn
    assert "<svg" in empty_rmsd and "No reference RMSD values available" in empty_rmsd

    sample = [
        {"pose_id": "p1", "ligand_id": "L1", "rank": 1, "affinity": -9.0, "cnn_score": 0.88, "rmsd": 1.3, "checks": _all_pass()},
        {"pose_id": "p2", "ligand_id": "L1", "rank": 2, "affinity": -7.5, "cnn_score": 0.55, "rmsd": 2.9, "checks": {**_all_pass(), "bond_angles": False}},
    ]
    svg_cnn = build_affinity_vs_cnn_svg(sample)
    svg_rmsd = build_affinity_vs_rmsd_svg(sample, cutoff_a=2.0)
    assert svg_cnn.count("<circle") == 2
    assert svg_rmsd.count("<circle") == 2
    assert "stroke-dasharray" in svg_rmsd
