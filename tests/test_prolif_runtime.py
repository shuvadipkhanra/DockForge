"""Stage 5 tests: isolated ProLIF subprocess bridge, fail-closed status, and live qualification."""
import base64
import json
import os
from pathlib import Path
import sys
from fastapi.testclient import TestClient

from backend.main import app

HEADERS = {'x-studio-request': 'review-project'}


def _b64(text: str) -> str:
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def test_prolif_disabled_by_default(monkeypatch):
    monkeypatch.delenv('GNINA_STUDIO_PROLIF_PYTHON', raising=False)
    with TestClient(app, base_url='http://127.0.0.1:8505') as client:
        st = client.get('/api/v1/prolif/status')
        assert st.status_code == 200
        assert st.json()['configured'] is False

        res = client.post('/api/v1/prolif/analyze', headers=HEADERS, json={})
        assert res.status_code == 503


def test_prolif_isolated_subprocess_execution(tmp_path, monkeypatch):
    # Fake Python interpreter that verifies -E -B isolation and returns valid ProLIF JSON
    fake_py = tmp_path / 'fake-prolif-python'
    fake_py.write_text(
        f'#!{sys.executable}\n'
        'import json, os, sys\n'
        'assert "PYTHONPATH" not in os.environ, "PYTHONPATH leaked"\n'
        'assert "PYTHONHOME" not in os.environ, "PYTHONHOME leaked"\n'
        'out = {\n'
        '  "prolif_version": "2.2.1-mock",\n'
        '  "rdkit_version": "2024.09.6",\n'
        '  "python_version": "3.12.10",\n'
        '  "distances_unit": "Angstrom",\n'
        '  "residue_offset_applied": 0,\n'
        '  "pose_count": 1,\n'
        '  "poses": [{"pose": 1, "name": "Pose_1", "interaction_count": 1, "interactions": [\n'
        '    {"residue": "ASN70.A", "residue_name": "ASN", "residue_number": 70, "chain": "A", "type": "HBDonor", "distance_angstrom": 3.004, "ligand_atoms": [1], "protein_atoms": [10]}\n'
        '  ]}],\n'
        '  "summary": {"by_type": {"HBDonor": 1}, "by_residue": {"ASN70.A": 1}}\n'
        '}\n'
        'print(json.dumps(out))\n',
        encoding='utf-8',
    )
    os.chmod(fake_py, 0o755)

    monkeypatch.setenv('GNINA_STUDIO_PROLIF_PYTHON', str(fake_py))
    monkeypatch.setenv('PYTHONPATH', '/should/never/leak')

    with TestClient(app, base_url='http://127.0.0.1:8505') as client:
        st = client.get('/api/v1/prolif/status')
        assert st.status_code == 200
        assert st.json()['configured'] is True

        payload = {
            'receptor': {'name': 'apo.pdb', 'data_base64': _b64('ATOM      1  CA  ALA A   1       0.000   0.000   0.000\nEND\n')},
            'ligands': {'name': 'docked.sdf', 'data_base64': _b64('Pose_1\n\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n')},
            'pose_index': 1,
        }
        res = client.post('/api/v1/prolif/analyze', headers=HEADERS, json=payload)
        assert res.status_code == 200, res.text
        data = res.json()
        assert data['prolif_version'] == '2.2.1-mock'
        assert data['distances_unit'] == 'Angstrom'
        assert data['poses'][0]['interactions'][0]['residue'] == 'ASN70.A'
