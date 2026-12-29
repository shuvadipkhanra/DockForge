from __future__ import annotations

import csv
import io
import json
import zipfile

from fastapi.testclient import TestClient

from backend.api.posebusters_batch import POSEBUSTERS_CHECKS
from backend.api.report import generate_report, router as report_router
from backend.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000")
HDR = {"X-Studio-Request": "review-project"}


def _find_report_route() -> str:
    return "/api/v1/report/generate"


def _all_pass() -> dict[str, bool]:
    return {k: True for k in POSEBUSTERS_CHECKS}


def test_bundle_zip_includes_phase3_csvs_svgs_and_summary():
    report_url = _find_report_route()
    payload = {
        "format": "bundle_zip",
        "project_name": "Phase3 Bundle Verification",
        "include_3d": False,
        "include_2d": False,
        "include_plots": False,
        "include_prolif": False,
        "posebusters_batch_poses": [
            {
                "pose_id": "p1",
                "ligand_id": "KXY",
                "rank": 1,
                "affinity": -9.4,
                "cnn_score": 0.91,
                "rmsd": 1.1,
                "checks": _all_pass(),
            },
            {
                "pose_id": "p2",
                "ligand_id": "KXY",
                "rank": 2,
                "affinity": -8.1,
                "cnn_score": 0.68,
                "rmsd": 2.6,
                "checks": {**_all_pass(), "bond_lengths": False},
            },
        ],
        "enrichment_records": [
            {"ligand_id": f"act_{i}", "score": -10.0 + i * 0.1, "is_active": True} for i in range(4)
        ] + [
            {"ligand_id": f"dec_{i}", "score": -5.0 + i * 0.1, "is_active": False} for i in range(36)
        ],
        "ensemble_members": [
            {
                "receptor_id": "8A2D",
                "ligand_id": "KXY",
                "affinity": -9.6,
                "rmsd": 1.0,
                "pocket_clash_count": 0,
                "waters": [{"id": "A:HOH:201", "x": 10.0, "y": 10.0, "z": 10.0}],
            },
            {
                "receptor_id": "8A27",
                "ligand_id": "KXY",
                "affinity": -9.0,
                "rmsd": 1.4,
                "pocket_clash_count": 0,
                "waters": [{"id": "A:HOH:301", "x": 10.3, "y": 10.1, "z": 9.9}],
            },
        ],
    }

    resp = client.post(report_url, json=payload, headers=HDR)
    assert resp.status_code == 200, resp.text
    assert "application/zip" in resp.headers.get("content-type", "")

    with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
        names = set(zf.namelist())
        expected_tables = {
            "tables/posebusters_batch.csv",
            "tables/enrichment_summary.csv",
            "tables/ensemble_qc.csv",
            "tables/conserved_waters.csv",
            "tables/phase3_analytics_summary.json",
        }
        expected_svgs = {
            "figures/Fig9a_PoseBusters_Affinity_vs_CNN.svg",
            "figures/Fig9b_PoseBusters_Affinity_vs_RMSD.svg",
            "figures/Fig10_VS_Enrichment_ROC.svg",
            "figures/Fig11_Ensemble_QC.svg",
        }
        assert expected_tables.issubset(names), f"Missing tables: {expected_tables - names}"
        assert expected_svgs.issubset(names), f"Missing SVGs: {expected_svgs - names}"

        pb_rows = list(csv.DictReader(io.StringIO(zf.read("tables/posebusters_batch.csv").decode("utf-8"))))
        assert len(pb_rows) == 2
        assert pb_rows[0]["pb_overall"] == "PASS"
        assert pb_rows[1]["pb_overall"] == "FAIL"

        summary = json.loads(zf.read("tables/phase3_analytics_summary.json").decode("utf-8"))
        assert summary["posebusters_batch"]["pb_pass_count"] == 1
        assert summary["enrichment"]["roc_auc"] == 1.0
        assert summary["ensemble_qc"]["water_summary"]["conserved_count"] == 1

        for svg_name in expected_svgs:
            assert "<svg" in zf.read(svg_name).decode("utf-8")


def test_bundle_zip_backward_compatible_without_phase3_fields():
    report_url = _find_report_route()
    payload = {
        "format": "bundle_zip",
        "project_name": "Legacy Payload Check",
        "include_3d": False,
        "include_2d": False,
        "include_plots": False,
        "include_prolif": False,
        "rows": [{"ligand": "LIG1", "rank": 1, "affinity": -8.5, "cnn_score": 0.8}],
    }
    resp = client.post(report_url, json=payload, headers=HDR)
    assert resp.status_code == 200, resp.text
    with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
        names = set(zf.namelist())
        assert "tables/pose_scores.csv" in names
        assert "tables/posebusters_batch.csv" not in names
        assert "tables/enrichment_summary.csv" not in names
        assert "tables/ensemble_qc.csv" not in names
def _extract_pdf_text(raw: bytes) -> str:
    import base64
    import re
    import zlib

    parts: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, flags=re.DOTALL):
        chunk = m.group(1).strip()
        dec = chunk
        if chunk.endswith(b"~>"):
            try:
                dec = base64.a85decode(chunk, adobe=True)
            except Exception:
                pass
        try:
            dec = zlib.decompress(dec)
        except Exception:
            pass
        text = dec.decode("latin-1", errors="ignore")
        literals = [
            lit.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
            for lit in re.findall(r"\(((?:\\.|[^\\()])*)\)", text)
        ]
        parts.append(" ".join(literals))
    return " ".join(parts)


def test_pdf_includes_phase3_summary_table():
    report_url = _find_report_route()
    payload = {
        "format": "pdf",
        "project_name": "Phase3 PDF Verification",
        "include_3d": False,
        "include_2d": False,
        "include_plots": False,
        "include_prolif": False,
        "posebusters_batch_poses": [
            {"pose_id": "p1", "ligand_id": "KXY", "rank": 1, "affinity": -9.4, "cnn_score": 0.91, "rmsd": 1.1, "checks": _all_pass()},
            {"pose_id": "p2", "ligand_id": "KXY", "rank": 2, "affinity": -8.1, "cnn_score": 0.68, "rmsd": 2.6, "checks": {**_all_pass(), "bond_lengths": False}},
        ],
        "enrichment_records": [
            {"ligand_id": f"act_{i}", "score": -10.0 + i * 0.1, "is_active": True} for i in range(4)
        ] + [
            {"ligand_id": f"dec_{i}", "score": -5.0 + i * 0.1, "is_active": False} for i in range(36)
        ],
        "ensemble_members": [
            {"receptor_id": "8A2D", "ligand_id": "KXY", "affinity": -9.6, "rmsd": 1.0, "pocket_clash_count": 0, "waters": [{"id": "A:HOH:201", "x": 10.0, "y": 10.0, "z": 10.0}]},
            {"receptor_id": "8A27", "ligand_id": "KXY", "affinity": -9.0, "rmsd": 1.4, "pocket_clash_count": 0, "waters": [{"id": "A:HOH:301", "x": 10.3, "y": 10.1, "z": 9.9}]},
        ],
    }

    resp = client.post(report_url, json=payload, headers=HDR)
    assert resp.status_code == 200, resp.text
    assert "application/pdf" in resp.headers.get("content-type", "")
    assert resp.content.startswith(b"%PDF-")

    txt = _extract_pdf_text(resp.content)
    for expected in [
        "Phase 3 Analytical Validation Summary",
        "PoseBusters Batch",
        "ROC-AUC",
        "BEDROC(20)",
        "Conserved Waters",
        "CONSISTENT",
    ]:
        assert expected in txt, f"Missing '{expected}' in PDF text"


def test_pdf_omits_phase3_section_for_legacy_payload():
    report_url = _find_report_route()
    payload = {
        "format": "pdf",
        "project_name": "Legacy PDF Check",
        "include_3d": False,
        "include_2d": False,
        "include_plots": False,
        "include_prolif": False,
        "rows": [{"ligand": "LIG1", "rank": 1, "affinity": -8.5, "cnn_score": 0.8}],
    }
    resp = client.post(report_url, json=payload, headers=HDR)
    assert resp.status_code == 200, resp.text
    assert resp.content.startswith(b"%PDF-")
    txt = _extract_pdf_text(resp.content)
    assert "Phase 3 Analytical Validation Summary" not in txt
