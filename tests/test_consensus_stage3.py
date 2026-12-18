from fastapi.testclient import TestClient

from backend.engine.consensus import rank_consensus_poses
from backend.main import app


def _make_sdf_pose(coords: list[tuple[str, float, float, float]], name: str = "lig") -> str:
    lines = [
        name,
        "  test",
        "",
        f"{len(coords):3d}  0  0  0  0  0  0  0  0  0999 V2000",
    ]
    for elem, x, y, z in coords:
        lines.append(f"{x:10.4f}{y:10.4f}{z:10.4f} {elem:<3s} 0  0  0  0  0  0  0  0  0  0  0  0")
    lines.extend(["M  END", "$$$$", ""])
    return "\n".join(lines)


def test_consensus_tier1_when_gnina_and_vina_converge_within_2A():
    gnina_sdf = _make_sdf_pose([("C", 0.0, 0.0, 0.0), ("O", 1.5, 0.0, 0.0)]) + _make_sdf_pose(
        [("C", 10.0, 0.0, 0.0), ("O", 11.5, 0.0, 0.0)]
    )
    vina_sdf = _make_sdf_pose([("C", 0.4, 0.2, 0.0), ("O", 1.8, 0.1, 0.0)])
    rows = [
        {"Record": "1", "Name": "4jx9", "Engine": "gnina", "Affinity (kcal/mol)": "-5.8", "CNNscore": "0.91", "CNNaffinity": "4.2", "File": "gnina.sdf"},
        {"Record": "2", "Name": "4jx9", "Engine": "gnina", "Affinity (kcal/mol)": "-6.1", "CNNscore": "0.55", "CNNaffinity": "3.8", "File": "gnina.sdf"},
        {"Record": "1", "Name": "4jx9", "Engine": "vina", "Affinity (kcal/mol)": "-5.4", "File": "vina.sdf"},
    ]
    res = rank_consensus_poses(
        rows,
        [{"name": "gnina.sdf", "sdf_text": gnina_sdf}, {"name": "vina.sdf", "sdf_text": vina_sdf}],
    )
    rec = res["recommended"]
    assert res["multi_engine"] is True
    assert rec["tier"] == 1
    assert rec["engine"] == "gnina"
    assert rec["record"] == 1
    assert rec["partner_rmsd"] is not None and rec["partner_rmsd"] < 1.0


def test_consensus_stage0_demotes_positive_affinity_and_clashes():
    rows = [
        {"Record": "1", "Name": "ligA", "Engine": "vina", "Affinity (kcal/mol)": "2.5", "File": "vina.sdf"},
        {"Record": "2", "Name": "ligA", "Engine": "vina", "Affinity (kcal/mol)": "-4.9", "File": "vina.sdf"},
    ]
    res = rank_consensus_poses(rows, [])
    rec = res["recommended"]
    assert rec["record"] == 2
    assert rec["qc_pass"] is True
    assert res["rankings"][0]["qc_pass"] is False


def test_consensus_divergent_poses_flagged_tier3():
    gnina_sdf = _make_sdf_pose([("C", 0.0, 0.0, 0.0), ("O", 1.5, 0.0, 0.0)])
    vina_sdf = _make_sdf_pose([("C", 9.0, 9.0, 9.0), ("O", 10.5, 9.0, 9.0)])
    rows = [
        {"Record": "1", "Name": "ligB", "Engine": "gnina", "Affinity (kcal/mol)": "-5.0", "CNNscore": "0.40", "File": "g.sdf"},
        {"Record": "1", "Name": "ligB", "Engine": "vina", "Affinity (kcal/mol)": "-5.1", "File": "v.sdf"},
    ]
    res = rank_consensus_poses(rows, [{"name": "g.sdf", "sdf_text": gnina_sdf}, {"name": "v.sdf", "sdf_text": vina_sdf}])
    assert res["recommended"]["tier"] == 3
    assert res["recommended"]["partner_rmsd"] > 4.0


def test_consensus_api_endpoint():
    client = TestClient(app, base_url="http://127.0.0.1:8505")
    resp = client.post(
        "/api/v1/consensus/rank",
        headers={"X-Studio-Request": "review-project"},
        json={
            "rows": [
                {"Record": "1", "Name": "4jx9", "Engine": "vina", "Affinity (kcal/mol)": "-4.80", "File": "docked-vina.sdf"},
                {"Record": "2", "Name": "4jx9", "Engine": "vina", "Affinity (kcal/mol)": "-4.58", "File": "docked-vina.sdf"},
            ],
            "sdf_files": [],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["protocol_version"] == "consensus-v1"
    assert body["recommended"]["record"] == 1
    assert body["recommended"]["tier"] == 2
