"""Tests for engine job log and parsed SDF output retrieval endpoints."""
import hashlib
import os
import time

from fastapi.testclient import TestClient
import pytest

import engine_helpers as h
from backend.main import app

URL = '/api/v1/engine-jobs'
HEADERS = {'x-studio-request': 'review-project'}
ZERO = '00000000-0000-4000-8000-000000000000'


def test_output_and_logs_on_succeeded_job(tmp_path, monkeypatch):
    ws = tmp_path / 'ws'
    ws.mkdir()
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(ws))
    env = h.make_environment(bindir)

    sdf_payload = (
        "Ligand_A\n  RDKit          3D\n\n  1  0  0  0  0  0  0  0  0  0999 V2000\n"
        "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "M  END\n"
        ">  <minimizedAffinity>\n-7.45\n\n"
        ">  <CNNscore>\n0.812\n\n"
        ">  <CNNaffinity>\n6.920\n\n"
        "$$$$\n"
    ).encode('utf-8')
    fake_script = (
        "#!/usr/bin/env python3\n"
        "import gzip, sys\n"
        "args = sys.argv[1:]\n"
        "opts = dict(zip(args[::2], args[1::2]))\n"
        'print("gnina v1.3.2 test", flush=True)\n'
        'print("warning msg", file=sys.stderr, flush=True)\n'
        'with gzip.open(opts["-o"], "wb") as fh:\n'
        f"    fh.write({sdf_payload!r})\n"
    )
    binary = bindir / 'fake-gnina'
    binary.write_text(fake_script, encoding='utf-8')
    os.chmod(binary, 0o755)
    env['GNINA_STUDIO_GNINA_SHA256'] = hashlib.sha256(binary.read_bytes()).hexdigest()
    for k, v in env.items():
        monkeypatch.setenv(k, v)

    with TestClient(app, base_url='http://127.0.0.1') as client:
        created = client.post(URL, headers=HEADERS, json=h.request_body('ok'))
        assert created.status_code == 201, created.text
        jid = created.json()['id']
        rec = None
        for _ in range(100):
            rec = client.get(f'{URL}/{jid}').json()
            if rec['status'] in ('succeeded', 'failed'):
                break
            time.sleep(0.05)
        assert rec['status'] == 'succeeded', rec

        out_res = client.get(f'{URL}/{jid}/output')
        assert out_res.status_code == 200, out_res.text
        out_json = out_res.json()
        assert out_json['pose_count'] == 1
        assert out_json['rows'][0]['Affinity (kcal/mol)'] == '-7.45'
        assert out_json['rows'][0]['CNNscore'] == '0.812'
        assert out_json['rows'][0]['CNNaffinity'] == '6.920'
        assert out_json['rows'][0]['Record'] == '1'

        stdout_res = client.get(f'{URL}/{jid}/logs/stdout')
        assert stdout_res.status_code == 200, stdout_res.text
        assert 'gnina v1.3.2 test' in stdout_res.json()['text']

        stderr_res = client.get(f'{URL}/{jid}/logs/stderr')
        assert stderr_res.status_code == 200, stderr_res.text
        assert 'warning msg' in stderr_res.json()['text']


def test_output_errors_and_invalid_stream(tmp_path, monkeypatch):
    ws = tmp_path / 'ws'
    ws.mkdir()
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(ws))
    for k, v in h.make_environment(bindir).items():
        monkeypatch.setenv(k, v)

    with TestClient(app, base_url='http://127.0.0.1') as client:
        assert client.get(f'{URL}/{ZERO}/output').status_code == 404
        assert client.get(f'{URL}/{ZERO}/logs/invalid').status_code == 422
        created = client.post(URL, headers=HEADERS, json=h.request_body('fail')).json()
        jid = created['id']
        rec = None
        for _ in range(100):
            rec = client.get(f'{URL}/{jid}').json()
            if rec['status'] in ('succeeded', 'failed'):
                break
            time.sleep(0.05)
        assert rec['status'] == 'failed', rec
        assert client.get(f'{URL}/{jid}/output').status_code == 409
