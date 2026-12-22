from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.api import qc as qc_api

MINIMAL_REC = (
    "ATOM      1  N   ASP A 118      10.000  10.000  10.000  1.00 20.00           N\n"
    "ATOM      2  CA  ASP A 118      11.200  10.500  10.200  1.00 20.00           C\n"
    "ATOM      3  C   ASP A 118      12.300   9.600  10.600  1.00 20.00           C\n"
    "ATOM      4  O   ASP A 118      12.100   8.400  10.800  1.00 20.00           O\n"
    "ATOM      5  CB  ASP A 118      11.000  11.700  11.100  1.00 20.00           C\n"
    "ATOM      6  CG  ASP A 118      10.600  11.300  12.500  1.00 20.00           C\n"
    "ATOM      7  OD1 ASP A 118      10.200  10.100  12.800  1.00 20.00           O\n"
    "ATOM      8  OD2 ASP A 118      10.700  12.200  13.400  1.00 20.00           O\n"
    "END\n"
)

MINIMAL_LIG_SDF = (
    "lig1\n  DockForge\n\n"
    "  2  1  0  0  0  0  0  0  0  0999 V2000\n"
    "   10.2000   10.1000   15.6000 N   0  0  0  0  0  0  0  0  0  0  0  0\n"
    "   11.4000   10.6000   16.2000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
    "  1  2  1  0  0  0  0\n"
    "M  END\n$$$$\n"
)


def test_atomdock_explain_returns_503_when_unconfigured(monkeypatch):
    monkeypatch.setattr(qc_api, "_resolve_atomdock_python", lambda: None)
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    r = client.post(
        "/api/v1/qc/atomdock-explain",
        headers={"X-Studio-Request": "review-project"},
        json={
            "receptor_pdb": MINIMAL_REC,
            "ligand_data": MINIMAL_LIG_SDF,
            "ligand_ext": "sdf",
        },
    )
    assert r.status_code == 503


@pytest.mark.skipif(
    qc_api._resolve_atomdock_python() is None,
    reason="dock-exp AtomDockExplain environment not installed",
)
def test_atomdock_explain_live_minimal_complex():
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    r = client.post(
        "/api/v1/qc/atomdock-explain",
        headers={"X-Studio-Request": "review-project"},
        json={
            "receptor_pdb": MINIMAL_REC,
            "ligand_data": MINIMAL_LIG_SDF,
            "ligand_ext": "sdf",
            "pose_index": 1,
            "max_distance": 6.0,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine"] == "atomdockexplain"
    assert "summary" in body and "by_residue" in body and "by_ligand_atom" in body
    assert isinstance(body["by_residue"], list)
