"""Stage 4 tests: verified project-scoped docking output integration and checksum enforcement."""
import base64
import hashlib
import os
import time
from uuid import uuid4

from fastapi.testclient import TestClient

import engine_helpers as h
from backend.main import app

URL = '/api/v1/engine-jobs'
HEADERS = {'x-studio-request': 'review-project'}


def _save_minimal_project(client, pid, name='Stage4-Project'):
    body = {
        'id': pid,
        'name': name,
        'mode': 'Docking project',
        'notes': '',
        'config': {},
        'configNotes': '',
        'smiles': '',
        'library': [],
        'rankMetric': 'CNNscore',
        'ligMode': 'files',
        'files': [],
        'rows': [],
        'demo': False,
        'updated': 1,
    }
    res = client.put(f'/api/v1/projects/{pid}', headers=HEADERS, json=body)
    assert res.status_code in (200, 201), res.text


def test_verified_output_association_and_mismatch_rejection(tmp_path, monkeypatch):
    ws = tmp_path / 'ws'
    ws.mkdir()
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(ws))
    env = h.make_environment(bindir)

    sdf_payload = (
        "Pose1\n  RDKit          3D\n\n  1  0  0  0  0  0  0  0  0  0999 V2000\n"
        "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "M  END\n"
        ">  <minimizedAffinity>\n-6.33\n\n"
        ">  <CNNscore>\n0.9254\n\n"
        ">  <CNNaffinity>\n4.018\n\n"
        "$$$$\n"
    ).encode('utf-8')
    fake_script = (
        "#!/usr/bin/env python3\n"
        "import gzip, sys\n"
        "args = sys.argv[1:]\n"
        "opts = dict(zip(args[::2], args[1::2]))\n"
        'print("gnina v1.3.3 test", flush=True)\n'
        'with gzip.open(opts["-o"], "wb") as fh:\n'
        f"    fh.write({sdf_payload!r})\n"
    )
    binary = bindir / 'fake-gnina'
    binary.write_text(fake_script, encoding='utf-8')
    os.chmod(binary, 0o755)
    env['GNINA_STUDIO_GNINA_SHA256'] = hashlib.sha256(binary.read_bytes()).hexdigest()
    for k, v in env.items():
        monkeypatch.setenv(k, v)

    pid_owner = str(uuid4())
    pid_other = str(uuid4())

    with TestClient(app, base_url='http://127.0.0.1:8505') as client:
        _save_minimal_project(client, pid_owner)
        _save_minimal_project(client, pid_other, name='Other-Project')

        created = client.post(URL, headers=HEADERS, json=h.request_body('ok', project_id=pid_owner))
        assert created.status_code == 201, created.text
        jid = created.json()['id']

        for _ in range(100):
            rec = client.get(f'{URL}/{jid}').json()
            if rec['status'] in ('succeeded', 'failed'):
                break
            time.sleep(0.05)
        assert rec['status'] == 'succeeded', rec

        # 1. Verified request with matching saved project_id succeeds
        ok = client.get(f'{URL}/{jid}/output?project_id={pid_owner}')
        assert ok.status_code == 200, ok.text
        data = ok.json()
        assert data['association_verified'] is True
        assert data['project_id'] == pid_owner
        assert data['pose_count'] == 1
        assert base64.b64decode(data['sdf_base64']) == sdf_payload
        assert data['sdf_sha256'] == hashlib.sha256(sdf_payload).hexdigest()
        assert data['rows'][0]['CNNscore'] == '0.9254'

        # 2. Foreign project_id is rejected with 409
        foreign = client.get(f'{URL}/{jid}/output?project_id={pid_other}')
        assert foreign.status_code == 409

        # 3. Unsaved/nonexistent project_id fails even if job spec matched it
        ghost_pid = str(uuid4())
        created_ghost = client.post(URL, headers=HEADERS, json=h.request_body('ok', project_id=ghost_pid))
        assert created_ghost.status_code == 201
        gid = created_ghost.json()['id']
        for _ in range(100):
            grec = client.get(f'{URL}/{gid}').json()
            if grec['status'] in ('succeeded', 'failed'):
                break
            time.sleep(0.05)
        assert grec['status'] == 'succeeded'
        assert client.get(f'{URL}/{gid}/output?project_id={ghost_pid}').status_code == 404

        # 4. Tampered docked.sdf.gz fails checksum verification with 409
        out_path = ws / 'engine-jobs' / pid_owner / jid / 'output' / 'docked.sdf.gz'
        out_path.write_bytes(b'corrupted-bytes')
        tampered = client.get(f'{URL}/{jid}/output?project_id={pid_owner}')
        assert tampered.status_code == 409
