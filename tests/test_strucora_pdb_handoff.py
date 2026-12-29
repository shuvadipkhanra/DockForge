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


COVALENT_MANIFEST_PDB = (
    "REMARK   2 RESOLUTION.    1.60 ANGSTROMS.\n"
    "LINK         SG  CYS A 797                 C1  KY9 A1102     1555   1555  1.82\n"
    "ATOM      1  SG  CYS A 797       1.000   2.000   3.000  1.00 18.50           S\n"
    "HETATM    2  C1  KY9 A1102       2.800   2.000   3.000  1.00 20.00           C\n"
    "HETATM    3  ZN   ZN A 401       5.000   5.000   5.000  1.00 12.00          ZN\n"
    "HETATM    4  O1  EDO A 501       8.000   8.000   8.000  1.00 25.00           O\n"
    "HETATM    5  O   HOH A 601       9.000   9.000   9.000  1.00 30.00           O\n"
    "END\n"
)


def test_commit_includes_split_manifest_and_covalent_flag() -> None:
    client = _client()
    sess = client.post("/api/v1/receptor/strucora/session", headers=HDR, json={"project_id": "p_cov", "epoch": 3})
    assert sess.status_code == 200
    hid = sess.json()["handoff_id"]
    sha = hashlib.sha256(COVALENT_MANIFEST_PDB.encode("utf-8")).hexdigest()

    res = client.post(
        "/api/v1/receptor/strucora/commit",
        headers=HDR,
        json={
            "handoff_id": hid,
            "epoch": 3,
            "pdb_id": "8A27",
            "filename": "8a27_clean.pdb",
            "pdb_text": COVALENT_MANIFEST_PDB,
            "sha256": sha,
            "kept_chains": ["A"],
            "retained_metals": ["A:ZN:401"],
        },
    )
    assert res.status_code == 200
    manifest = res.json()["split_manifest"]
    assert manifest["source_pdb_id"] == "8A27"
    assert manifest["source_sha256"] == sha
    assert manifest["kept_chains"] == ["A"]
    assert manifest["retained_metals"] == ["A:ZN:401"]
    assert "A:KY9:1102" in manifest["extracted_ccls"]
    assert "A:EDO:501" in manifest["stripped_buffers_ions"]
    assert manifest["stripped_waters"] == 1
    assert manifest["altloc_policy"] == "primary_or_A"
    assert manifest["covalent_flag"] is True
    assert "A:KY9:1102" in manifest["covalent_ligands"]

    # Stale epoch 409 semantics remain untouched
    stale = client.post(
        "/api/v1/receptor/strucora/commit",
        headers=HDR,
        json={
            "handoff_id": hid,
            "epoch": 2,
            "pdb_id": "8A27",
            "filename": "8a27_clean.pdb",
            "pdb_text": COVALENT_MANIFEST_PDB,
            "sha256": sha,
        },
    )
    assert stale.status_code == 409


def test_commit_batch_manifest_defaults_metals_off_unless_selected() -> None:
    client = _client()
    sess = client.post("/api/v1/receptor/strucora/session", headers=HDR, json={"project_id": "p_batch_m", "epoch": 1})
    assert sess.status_code == 200
    hid = sess.json()["handoff_id"]
    sha = hashlib.sha256(SAMPLE_PDB.encode("utf-8")).hexdigest()

    res = client.post(
        "/api/v1/receptor/strucora/commit_batch",
        headers=HDR,
        json={
            "handoff_id": hid,
            "epoch": 1,
            "items": [
                {
                    "pdb_id": "4JX9",
                    "filename": "4jx9_strucora.pdb",
                    "pdb_text": SAMPLE_PDB,
                    "sha256": sha,
                    "kept_chains": ["A"],
                    "retained_metals": [],
                }
            ],
        },
    )
    assert res.status_code == 200
    manifests = res.json()["split_manifests"]
    assert len(manifests) == 1
    m = manifests[0]
    assert m["source_pdb_id"] == "4JX9"
    assert m["source_sha256"] == sha
    assert m["kept_chains"] == ["A"]
    assert m["retained_metals"] == []
    assert "A:ZN:401" in m["stripped_buffers_ions"]
    assert m["altloc_policy"] == "primary_or_A"
    assert m["covalent_flag"] is False


MULTI_CHAIN_MODEL_PDB = (
    "MODEL        1\n"
    "ATOM      1  CA  ALA A   1       1.000   2.000   3.000  1.00 18.50           C\n"
    "ATOM      2  CA  GLY B   1      10.000  10.000  10.000  1.00 19.00           C\n"
    "HETATM    3  C1  KY9 A1102       2.800   2.000   3.000  1.00 20.00           C\n"
    "HETATM    4  ZN   ZN A 401       5.000   5.000   5.000  1.00 12.00          ZN\n"
    "HETATM    5  O1  EDO A 501       8.000   8.000   8.000  1.00 25.00           O\n"
    "HETATM    6  O   HOH A 601       9.000   9.000   9.000  1.00 30.00           O\n"
    "ENDMDL\n"
    "MODEL        2\n"
    "ATOM      7  CA  ALA A   1      99.000  99.000  99.000  1.00 18.50           C\n"
    "ENDMDL\n"
    "END\n"
)


def test_maestro_split_routes_apo_and_ref_ligand() -> None:
    client = _client()
    sess = client.post("/api/v1/receptor/strucora/session", headers=HDR, json={"project_id": "p_maestro", "epoch": 1})
    assert sess.status_code == 200
    hid = sess.json()["handoff_id"]
    sha = hashlib.sha256(MULTI_CHAIN_MODEL_PDB.encode("utf-8")).hexdigest()

    res = client.post(
        "/api/v1/receptor/strucora/commit",
        headers=HDR,
        json={
            "handoff_id": hid,
            "epoch": 1,
            "pdb_id": "8A27",
            "filename": "8a27_strucora.pdb",
            "pdb_text": MULTI_CHAIN_MODEL_PDB,
            "sha256": sha,
            "kept_chains": ["A"],
            "retained_metals": ["A:ZN:401"],
            "retained_buffers": [],
            "keep_waters": False,
            "ref_ligand_id": "A:KY9:1102",
            "stage_ref_as_ligand": True,
        },
    )
    assert res.status_code == 200

    polled = client.get(f"/api/v1/receptor/strucora/session/{hid}?consume=1", headers=HDR)
    assert polled.status_code == 200
    pay = polled.json()["payload"]

    assert pay["apo_filename"] == "8a27_apo.pdb"
    assert pay["ref_ligand_filename"] == "8a27_ky9_ref.pdb"
    assert pay["stage_ref_as_ligand"] is True

    apo = pay["apo_pdb_text"]
    ref = pay["ref_ligand_pdb_text"]
    # Chain A kept, Chain B stripped, Model 2 (99.000) excluded
    assert "ALA A   1" in apo
    assert "GLY B   1" not in apo
    assert "99.000" not in apo
    # Metal ZN kept, EDO/HOH stripped, KY9 routed out of Apo into Ref Ligand
    assert "ZN A 401" in apo
    assert "EDO A 501" not in apo
    assert "HOH A 601" not in apo
    assert "KY9 A1102" not in apo
    assert "KY9 A1102" in ref


POCKET_AUDIT_PDB = (
    "CRYST1   50.100   60.200   70.300  90.00  90.00  90.00 P 21 21 21    4\n"
    "REMARK 470   LYS A  10    CG  CD  CE  NZ\n"
    "ATOM      1  CA ALYS A  10       1.000   2.000   3.000  0.50 14.00           C\n"
    "ATOM      2  CA  ALA A  20      30.000  30.000  30.000  1.00 40.00           C\n"
    "HETATM    3  C1  KY9 A1102       2.500   2.000   3.000  1.00 18.00           C\n"
    "HETATM    4  ZN   ZN A 401       4.000   2.000   3.000  1.00 12.00          ZN\n"
    "HETATM    5  MG   MG A 402      25.000  25.000  25.000  1.00 22.00          MG\n"
    "END\n"
)


def test_pocket_audit_and_cryst1_metrics() -> None:
    from backend.api.strucora_pdb import analyze_pdb_structure
    val = analyze_pdb_structure(
        POCKET_AUDIT_PDB,
        pdb_id="8A27",
        wwpdb_metrics={"ligand_density": {"A:KY9:1102": {"rscc": 0.942, "rsr": 0.118, "occupancy": 1.0}}},
    )
    pa = val["pocket_audit"]
    assert pa["primary_ligand"] == "A:KY9:1102"
    assert pa["pocket_residue_count"] == 1
    assert "A:LYS:10" in pa["pocket_residues"]
    assert "A:ALA:20" not in pa["pocket_residues"]
    assert "A:LYS:10" in pa["pocket_altloc_residues"]
    assert "A:LYS:10" in pa["pocket_missing_atom_residues"]
    assert pa["pocket_metals"] == ["A:ZN:401"]
    assert pa["pocket_mean_bfactor"] == 14.0
    assert pa["ligand_mean_bfactor"] == 18.0
    assert pa["ligand_density"]["A:KY9:1102"]["rscc"] == 0.942
    assert val["cryst1"]["space_group"] == "P 21 21 21"
