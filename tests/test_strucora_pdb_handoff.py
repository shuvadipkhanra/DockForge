from __future__ import annotations

import hashlib
import io
import json
import zipfile

from fastapi.testclient import TestClient

from backend.main import app

HDR = {"X-Studio-Request": "review-project"}

SAMPLE_PDB = (
    "REMARK   2 RESOLUTION.    1.85 ANGSTROMS.\n"
    "ATOM      1  CA  ALA A   1       1.000   2.000   3.000  1.00 18.50           C\n"
    "HETATM    2  ZN   ZN A 401       2.200   2.100   3.100  1.00 12.00          ZN\n"
    "END\n"
)


def _client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def test_strucora_popout_and_clean_commit_consume() -> None:
    client = _client()

    page = client.get("/strucora-pdb")
    assert page.status_code == 200
    assert "Strucora" in page.text

    sess = client.post("/api/v1/receptor/strucora/session", headers=HDR, json={"project_id": "p1", "epoch": 2})
    assert sess.status_code == 200
    hid = sess.json()["handoff_id"]

    expected_sha = hashlib.sha256(SAMPLE_PDB.encode("utf-8")).hexdigest()
    commit = client.post(
        "/api/v1/receptor/strucora/commit",
        headers=HDR,
        json={
            "handoff_id": hid,
            "epoch": 2,
            "pdb_id": "4JX9",
            "filename": "4jx9_strucora.pdb",
            "pdb_text": SAMPLE_PDB,
            "sha256": expected_sha,
        },
    )
    assert commit.status_code == 200
    body = commit.json()
    assert body["sha256"] == expected_sha
    assert body["validation"]["disposition"] == "PASS"

    polled = client.get(f"/api/v1/receptor/strucora/session/{hid}?consume=1", headers=HDR)
    assert polled.status_code == 200
    assert polled.json()["status"] == "committed"
    assert polled.json()["payload"]["filename"] == "4jx9_strucora.pdb"

    consumed = client.get(f"/api/v1/receptor/strucora/session/{hid}", headers=HDR)
    assert consumed.status_code == 200
    assert consumed.json()["status"] == "consumed"
    assert consumed.json()["payload"] is None


def test_strucora_rejects_stale_epoch_and_checksum_mismatch() -> None:
    client = _client()

    hid_epoch = client.post("/api/v1/receptor/strucora/session", headers=HDR, json={"project_id": "p1", "epoch": 2}).json()["handoff_id"]
    stale = client.post(
        "/api/v1/receptor/strucora/commit",
        headers=HDR,
        json={
            "handoff_id": hid_epoch,
            "epoch": 1,
            "pdb_id": "4JX9",
            "filename": "4jx9_strucora.pdb",
            "pdb_text": SAMPLE_PDB,
        },
    )
    assert stale.status_code == 409
    snap_epoch = client.get(f"/api/v1/receptor/strucora/session/{hid_epoch}", headers=HDR)
    assert snap_epoch.status_code == 200
    assert snap_epoch.json()["status"] == "stale_epoch"

    hid_sha = client.post("/api/v1/receptor/strucora/session", headers=HDR, json={"project_id": "p1", "epoch": 1}).json()["handoff_id"]
    bad_sha = client.post(
        "/api/v1/receptor/strucora/commit",
        headers=HDR,
        json={
            "handoff_id": hid_sha,
            "epoch": 1,
            "pdb_id": "4JX9",
            "filename": "4jx9_strucora.pdb",
            "pdb_text": SAMPLE_PDB,
            "sha256": "0" * 64,
        },
    )
    assert bad_sha.status_code == 409
    snap_sha = client.get(f"/api/v1/receptor/strucora/session/{hid_sha}", headers=HDR)
    assert snap_sha.status_code == 200
    assert snap_sha.json()["status"] == "checksum_mismatch"


def test_report_bundle_includes_strucora_validation_exports() -> None:
    client = _client()
    sha = hashlib.sha256(SAMPLE_PDB.encode("utf-8")).hexdigest()

    res = client.post(
        "/api/v1/report/generate",
        headers=HDR,
        json={
            "project_name": "Strucora_Bundle_Check",
            "format": "bundle_zip",
            "include_prep_audit": True,
            "include_methods": True,
            "prep_audit": {
                "receptors": [
                    {
                        "out_name": "4jx9_strucora.pdb",
                        "strucora_validation": {
                            "pdb_id": "4JX9",
                            "disposition": "PASS",
                            "resolution_a": 1.85,
                            "chain_count": 1,
                            "atom_count": 1,
                            "altloc_atoms": 0,
                            "sha256": sha,
                        },
                        "stats": {"ph": 7.4, "protonation_method": "strucora_validated"},
                    }
                ],
                "ligands": [],
                "pocket_hetatms": [],
            },
            "rows": [{"rank": 1, "ligand": "LIG_A", "pose": 1, "affinity": -8.1}],
        },
    )
    assert res.status_code == 200

    with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
        names = set(zf.namelist())
        assert "tables/strucora_protein_validation.csv" in names
        assert "strucora_validation_report.json" in names
        report_json = json.loads(zf.read("strucora_validation_report.json").decode("utf-8"))
        assert report_json[0]["validation"]["pdb_id"] == "4JX9"
        assert report_json[0]["validation"]["sha256"] == sha
