import os
import stat
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app

BASE = 'http://127.0.0.1:8505'
HEADERS = {'Content-Type': 'application/json', 'X-Studio-Request': 'review-project'}


def test_depict_disabled_when_runtime_unset():
    with patch.dict(os.environ, {'GNINA_STUDIO_PROLIF_PYTHON': ''}, clear=False):
        with TestClient(app, base_url=BASE) as client:
            r = client.post('/api/v1/depict/smiles', headers=HEADERS, json={'smiles': ['CCO']})
            assert r.status_code == 503


def test_depict_requires_studio_header():
    with TestClient(app, base_url=BASE) as client:
        r = client.post('/api/v1/depict/smiles', json={'smiles': ['CCO']})
        assert r.status_code == 403


def test_depict_rejects_oversized_batch(tmp_path):
    fake_py = tmp_path / 'fake_py.sh'
    fake_py.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    fake_py.chmod(fake_py.stat().st_mode | stat.S_IXUSR)
    with patch.dict(os.environ, {'GNINA_STUDIO_PROLIF_PYTHON': str(fake_py)}, clear=False):
        with TestClient(app, base_url=BASE) as client:
            r = client.post('/api/v1/depict/smiles', headers=HEADERS, json={'smiles': ['C'] * 25})
            assert r.status_code == 422


def test_depict_returns_svg_and_invalid_fallback(tmp_path):
    fake_py = tmp_path / 'fake_rdkit_py.py'
    fake_py.write_text(
        '#!/usr/bin/env python3\n'
        'import json, sys\n'
        'data = json.loads(sys.stdin.read())\n'
        'out = [\n'
        '    {"ok": True, "svg": "<svg xmlns=\\"http://www.w3.org/2000/svg\\"></svg>", "error": None}\n'
        '    if s == "CCO" else {"ok": False, "svg": None, "error": "Unrecognized SMILES"}\n'
        '    for s in data["smiles"]\n'
        ']\n'
        'sys.stdout.write(json.dumps({"items": out}))\n',
        encoding='utf-8',
    )
    fake_py.chmod(fake_py.stat().st_mode | stat.S_IXUSR)
    with patch.dict(os.environ, {'GNINA_STUDIO_PROLIF_PYTHON': str(fake_py)}, clear=False):
        with TestClient(app, base_url=BASE) as client:
            r = client.post('/api/v1/depict/smiles', headers=HEADERS, json={'smiles': ['CCO', 'bad']})
            assert r.status_code == 200
            items = r.json()['items']
            assert len(items) == 2
            assert items[0]['ok'] is True and '<svg' in items[0]['svg']
            assert items[1]['ok'] is False and items[1]['svg'] is None
