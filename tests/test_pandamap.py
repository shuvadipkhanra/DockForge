"""Tests for the isolated PandaMap publication-figure API."""
import base64
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app, base_url='http://127.0.0.1:8000')
HEADERS = {'X-Studio-Request': 'review-project'}


def test_pandamap_status_unconfigured(monkeypatch):
    monkeypatch.delenv('GNINA_STUDIO_PANDAMAP_BIN', raising=False)
    monkeypatch.delenv('GNINA_STUDIO_PROLIF_PYTHON', raising=False)
    r = client.get('/api/v1/pandamap/status')
    assert r.status_code == 200
    data = r.json()
    assert data['configured'] is False
    assert data['available'] is False


def test_pandamap_render_disabled_returns_503(monkeypatch):
    monkeypatch.delenv('GNINA_STUDIO_PANDAMAP_BIN', raising=False)
    monkeypatch.delenv('GNINA_STUDIO_PROLIF_PYTHON', raising=False)
    r = client.post('/api/v1/pandamap/render', headers=HEADERS, json={})
    assert r.status_code == 503


def test_pandamap_render_validation(monkeypatch):
    fake_bin = Path('/bin/true')
    monkeypatch.setenv('GNINA_STUDIO_PANDAMAP_BIN', str(fake_bin))

    r = client.post(
        '/api/v1/pandamap/render',
        headers=HEADERS,
        json={'diagram': 'nonexistent'},
    )
    assert r.status_code == 422

    r2 = client.post(
        '/api/v1/pandamap/render',
        headers=HEADERS,
        json={
            'receptor': {'name': '../escape.pdb', 'data_base64': base64.b64encode(b'ATOM').decode()},
            'ligands': {'name': 'lig.sdf', 'data_base64': base64.b64encode(b'M  END').decode()},
        },
    )
    assert r2.status_code == 422


def test_pandamap_render_success_mocked(monkeypatch):
    fake_bin = Path('/bin/true')
    monkeypatch.setenv('GNINA_STUDIO_PANDAMAP_BIN', str(fake_bin))
    fake_png = b'\x89PNG\r\n\x1a\nFAKEPNGDATA'

    def fake_run(*args, **kwargs):
        return {
            'engine': 'PandaMap',
            'diagram': kwargs['diagram'],
            'color_scheme': kwargs['color_scheme'],
            'pocket_contour': True,
            'journal': None,
            'pose_index': kwargs['pose_index'],
            'dpi': kwargs['dpi'],
            'format': 'png',
            'mime_type': 'image/png',
            'filename': 'pandamap_modern_pose1.png',
            'size_bytes': len(fake_png),
            'image_base64': base64.b64encode(fake_png).decode('ascii'),
            'caption': None,
        }

    with patch('backend.api.pandamap._run_pandamap', side_effect=fake_run):
        r = client.post(
            '/api/v1/pandamap/render',
            headers=HEADERS,
            json={
                'receptor': {'name': 'apo.pdb', 'data_base64': base64.b64encode(b'ATOM  1').decode()},
                'ligands': {'name': 'docked.sdf', 'data_base64': base64.b64encode(b'M  END').decode()},
                'pose_index': 1,
                'diagram': 'modern',
                'color_scheme': 'publication',
                'pocket_contour': True,
                'dpi': 300,
                'format': 'png',
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body['engine'] == 'PandaMap'
    assert body['mime_type'] == 'image/png'
    assert base64.b64decode(body['image_base64']) == fake_png
