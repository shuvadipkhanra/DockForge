from __future__ import annotations

import math

from fastapi.testclient import TestClient

from backend.api.posebusters_batch import POSEBUSTERS_CHECKS
from backend.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000")
HDR = {"X-Studio-Request": "review-project"}


def _all_pass() -> dict[str, bool]:
    return {k: True for k in POSEBUSTERS_CHECKS}


def test_posebusters_batch_endpoint_json_and_csv():
    body = {
        "poses": [
            {"pose_id": "p1", "ligand_id": "KXY", "rank": 1, "affinity": -9.4, "cnn_score": 0.91, "rmsd": 1.1, "checks": _all_pass()},
            {"pose_id": "p2", "ligand_id": "KXY", "rank": 2, "affinity": -8.2, "cnn_score": 0.65, "rmsd": 2.7, "checks": {**_all_pass(), "bond_lengths": False}},
        ],
        "rmsd_cutoff_a": 2.0,
    }
    r = client.post("/api/v1/analytics/posebusters-batch", json=body, headers=HDR)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["metrics"]["pb_pass_count"] == 1
    assert data["metrics"]["top1_rmsd_success_rate"] == 1.0
    assert "<svg" in data["plots"]["affinity_vs_cnn_svg"]
    assert "<svg" in data["plots"]["affinity_vs_rmsd_svg"]

    r_csv = client.post("/api/v1/analytics/posebusters-batch", json={**body, "output_format": "csv"}, headers=HDR)
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.headers["content-type"]
    assert "pb_overall" in r_csv.text


def test_enrichment_endpoint_json_csv_and_svg():
    records = [{"ligand_id": f"a{i}", "score": -10.0 + i * 0.1, "is_active": True} for i in range(4)]
    records += [{"ligand_id": f"d{i}", "score": -5.0 + i * 0.1, "is_active": False} for i in range(36)]
    r = client.post("/api/v1/analytics/enrichment", json={"records": records}, headers=HDR)
    assert r.status_code == 200, r.text
    data = r.json()
    assert math.isclose(data["summary"]["roc_auc"], 1.0, abs_tol=1e-9)
    assert "<polyline" in data["plots"]["roc_svg"]

    r_svg = client.post("/api/v1/analytics/enrichment", json={"records": records, "output_format": "svg"}, headers=HDR)
    assert r_svg.status_code == 200
    assert "image/svg+xml" in r_svg.headers["content-type"]


def test_ensemble_qc_endpoint_json_csv_and_waters():
    members = [
        {"receptor_id": "8A2D", "ligand_id": "KXY", "affinity": -9.6, "rmsd": 1.0, "pocket_clash_count": 0, "waters": [{"id": "A:HOH:201", "x": 10.0, "y": 10.0, "z": 10.0}]},
        {"receptor_id": "8A27", "ligand_id": "KXY", "affinity": -9.0, "rmsd": 1.4, "pocket_clash_count": 0, "waters": [{"id": "A:HOH:301", "x": 10.3, "y": 10.1, "z": 9.9}]},
    ]
    r = client.post("/api/v1/analytics/ensemble-qc", json={"members": members}, headers=HDR)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["summary"]["water_summary"]["conserved_count"] == 1
    assert data["summary"]["ligand_consensus"][0]["consensus_status"] == "CONSISTENT"

    r_wat = client.post("/api/v1/analytics/ensemble-qc", json={"members": members, "output_format": "waters_csv"}, headers=HDR)
    assert r_wat.status_code == 200
    assert "CW1" in r_wat.text
