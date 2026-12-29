from __future__ import annotations

import csv
import io

from backend.api.ensemble_qc import (
    build_ensemble_qc_svg,
    cluster_conserved_waters,
    evaluate_ensemble_qc,
    extract_pocket_waters_from_pdb,
    render_conserved_waters_csv,
    render_ensemble_qc_csv,
)


def test_extract_pocket_waters_from_pdb():
    pdb = "\n".join(
        [
            "HETATM    1  O   HOH A 201      10.000  10.000  10.000  1.00 15.00           O",
            "HETATM    2  O   HOH A 202      12.500  10.000  10.000  1.00 18.00           O",
            "HETATM    3  O   HOH A 203      25.000  25.000  25.000  1.00 30.00           O",
            "HETATM    4  C1  KXY A 301      10.500  10.000  10.000  1.00 12.00           C",
        ]
    )
    waters = extract_pocket_waters_from_pdb(pdb, center=(10.0, 10.0, 10.0), radius_a=5.0)
    assert [w["id"] for w in waters] == ["A:HOH:201", "A:HOH:202"]


def test_conserved_water_clustering_across_three_receptors():
    member_waters = {
        "8A2D": [
            {"id": "A:HOH:201", "x": 10.0, "y": 10.0, "z": 10.0},
            {"id": "A:HOH:202", "x": 18.0, "y": 18.0, "z": 18.0},
        ],
        "8A27": [
            {"id": "A:HOH:301", "x": 10.4, "y": 10.2, "z": 9.9},
        ],
        "5HG8": [
            {"id": "A:HOH:401", "x": 10.1, "y": 9.8, "z": 10.3},
        ],
    }
    clusters = cluster_conserved_waters(member_waters, distance_cutoff_a=1.5, min_conservation_pct=50.0)
    assert len(clusters) == 2
    assert clusters[0]["member_count"] == 3
    assert clusters[0]["conservation_pct"] == 100.0
    assert clusters[0]["is_conserved"] is True
    assert clusters[1]["member_count"] == 1
    assert clusters[1]["is_conserved"] is False


def test_ensemble_qc_aggregation_and_exports():
    members = [
        {
            "receptor_id": "8A2D",
            "ligand_id": "KXY",
            "affinity_kcal_mol": -9.8,
            "cnn_score": 0.92,
            "rmsd_ref_a": 0.95,
            "pocket_rmsd_a": 0.0,
            "pocket_clash_count": 0,
            "waters": [{"id": "A:HOH:201", "x": 10.0, "y": 10.0, "z": 10.0}],
        },
        {
            "receptor_id": "8A27",
            "ligand_id": "KXY",
            "affinity_kcal_mol": -9.1,
            "cnn_score": 0.85,
            "rmsd_ref_a": 1.45,
            "pocket_rmsd_a": 0.42,
            "pocket_clash_count": 0,
            "waters": [{"id": "A:HOH:301", "x": 10.3, "y": 10.1, "z": 9.9}],
        },
        {
            "receptor_id": "5HG8",
            "ligand_id": "KXY",
            "affinity_kcal_mol": -7.9,
            "cnn_score": 0.61,
            "rmsd_ref_a": 2.65,
            "pocket_rmsd_a": 1.15,
            "pocket_clash_count": 2,
            "waters": [{"id": "A:HOH:401", "x": 10.2, "y": 9.9, "z": 10.1}],
        },
    ]

    summary = evaluate_ensemble_qc(members, rmsd_cutoff_a=2.0)
    assert summary["n_members"] == 3
    assert summary["n_receptors"] == 3
    assert summary["n_ligands"] == 1
    assert summary["clash_summary"]["clash_free_count"] == 2
    assert summary["clash_summary"]["total_clashes"] == 2
    assert summary["water_summary"]["conserved_count"] == 1

    cons = summary["ligand_consensus"][0]
    assert cons["best_receptor"] == "8A2D"
    assert cons["consensus_status"] == "CLASH_RISK"

    ens_rows = list(csv.DictReader(io.StringIO(render_ensemble_qc_csv(summary))))
    assert len(ens_rows) == 3
    wat_rows = list(csv.DictReader(io.StringIO(render_conserved_waters_csv(summary))))
    assert len(wat_rows) == 1 and wat_rows[0]["is_conserved"] == "TRUE"

    svg = build_ensemble_qc_svg(summary)
    assert "<svg" in svg and "Conserved Waters: 1" in svg
    assert "No ensemble affinity records available" in build_ensemble_qc_svg({"members": []})
