"""Regression tests for DF-REPORT-01 (DockForge PDF Report Redesign) using inert fixtures."""
from __future__ import annotations

import base64
import io
from PIL import Image
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app, base_url='http://127.0.0.1:8000')
HEADERS = {'X-Studio-Request': 'review-project'}


def _make_inert_png_b64(width: int = 240, height: int = 160, pad: int = 60) -> str:
    """Create an inert test PNG with large white margins around a central colored box."""
    im = Image.new('RGB', (width, height), (255, 255, 255))
    for x in range(pad, width - pad):
        for y in range(pad, height - pad):
            im.putpixel((x, y), (19, 132, 119))
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode('ascii')


def _inert_payload(**overrides) -> dict:
    base = {
        'format': 'pdf',
        'project_name': 'Inert Demo Project',
        'project_id': 'demo-001',
        'mode': 'Docking project',
        'rank_metric': 'CNNscore',
        'notes': 'Prepared in /home/shuvadip/private_workspace/demo',
        'config': {'exhaustiveness': 8, 'num_modes': 9, 'autobox_add': 4},
        'rows': [
            {'rank': 1, 'ligand': 'demo_lig', 'pose': 'pose_1', 'affinity': -8.4, 'cnn_score': 0.812, 'cnn_affinity': 6.95, 'le': 0.34, 'rmsd': 1.12},
            {'rank': 2, 'ligand': 'demo_lig', 'pose': 'pose_2', 'affinity': -7.9, 'cnn_score': 0.741, 'cnn_affinity': 6.40, 'le': 0.32, 'rmsd': None},
        ],
        'files': [
            {'name': 'demo_receptor.pdb', 'role': 'receptor', 'size': 102400},
            {'name': 'demo_lig.sdf', 'role': 'ligand', 'size': 4096},
        ],
        'snapshot_3d_b64': _make_inert_png_b64(),
        'figure_2d_b64': _make_inert_png_b64(200, 140, 20),
    }
    base.update(overrides)
    return base


def test_legacy_report_payload_still_generates_valid_pdf():
    r = client.post('/api/v1/report/generate', headers=HEADERS, json=_inert_payload())
    assert r.status_code == 200
    assert r.headers['content-type'].startswith('application/pdf')
    assert r.content.startswith(b'%PDF-')
    assert len(r.content) > 2000


def test_report_themes_and_paper_formats():
    for theme in ('dockforge_amber', 'scientific_teal', 'monochrome'):
        for paper in ('A4', 'LETTER'):
            r = client.post(
                '/api/v1/report/generate',
                headers=HEADERS,
                json=_inert_payload(
                    theme=theme,
                    paper_size=paper,
                    include_cover=True,
                ),
            )
            assert r.status_code == 200, f'Failed for theme={theme}, paper={paper}: {r.text}'
            assert r.content.startswith(b'%PDF-')


def test_report_bundles_remain_working():
    for fmt in ('images_zip', 'bundle_zip'):
        r = client.post('/api/v1/report/generate', headers=HEADERS, json=_inert_payload(format=fmt))
        assert r.status_code == 200
        assert r.headers['content-type'].startswith('application/zip')
        assert r.content.startswith(b'PK')


def test_table_header_wcag_contrast_all_themes():
    from backend.api.report import REPORT_THEMES, wcag_contrast_ratio
    for tid, theme in REPORT_THEMES.items():
        ratio = wcag_contrast_ratio(theme['header_fg'], theme['header_bg'])
        assert ratio >= 4.5, f'Theme {tid} header contrast {ratio:.2f} < 4.5'


def test_3d_snapshot_whitespace_auto_trim():
    from backend.api.report import _decode_png_b64
    raw_b64 = _make_inert_png_b64(width=300, height=200, pad=80)
    trimmed = _decode_png_b64(raw_b64, auto_trim=True)
    assert trimmed is not None
    with Image.open(io.BytesIO(trimmed)) as im:
        assert im.width < 220 and im.height < 140, f'Expected trimmed dimensions, got {im.size}'


def test_privacy_redaction_and_report_id_header():
    r = client.post(
        '/api/v1/report/generate',
        headers=HEADERS,
        json=_inert_payload(
            include_notes=True,
            include_researcher_name=False,
            hide_internal_ids=True,
        ),
    )
    assert r.status_code == 200
    assert r.headers.get('x-dockforge-report-id', '').startswith('DF-RPT-')
    assert b'/home/shuvadip/' not in r.content
    import shutil, subprocess, tempfile
    if shutil.which('pdftotext'):
        with tempfile.NamedTemporaryFile(suffix='.pdf') as tf:
            tf.write(r.content)
            tf.flush()
            extracted = subprocess.run(['pdftotext', tf.name, '-'], capture_output=True, text=True, check=True).stdout
            assert '/home/shuvadip' not in extracted, f'Path leaked in extracted PDF text!'


def test_full_multimodule_report_pdf():
    r = client.post(
        '/api/v1/report/generate',
        headers=HEADERS,
        json=_inert_payload(
            pandamap_b64=_make_inert_png_b64(220, 160, 18),
            pandamap_caption='PandaMap Modern 2D (300 DPI, inert fixture).',
            superimpose_3d_b64=_make_inert_png_b64(240, 160, 50),
            enrichment_plot_b64=_make_inert_png_b64(220, 140, 15),
            input_qc_summary='Receptor OK · Ligand 3D OK',
            pose_qc={'status': 'PASS', 'clashes': 0, 'strain_kcal': 1.4, 'warnings': []},
            atomdock_explain={
                'summary': {'total_energy': -8.42, 'total_vdw': -6.10, 'total_electrostatic': -2.32},
                'by_residue': [
                    {'residue': 'LEU83.A', 'total_energy': -2.85, 'vdw': -1.90, 'electrostatic': -0.95},
                    {'residue': 'GLU81.A', 'total_energy': -1.72, 'vdw': -0.80, 'electrostatic': -0.92},
                ],
            },
            redock_bench={
                'summary': {'diagnosis': 'PASS', 'top1_rmsd': 0.94, 'best_rmsd': 0.72, 'success_rate_2a_pct': 80},
                'poses': [
                    {'rank': 1, 'label': 'Pose 1', 'rmsd_angstrom': 0.94},
                    {'rank': 2, 'label': 'Pose 2', 'rmsd_angstrom': 1.45},
                ],
            },
            redock_cal_rows=[['1', 'Baseline', '0.94 Å', '0.72 Å', '0', 'OK', '1.2 / 84%', '92%', 'PASS', 'Validated']],
            enrichment_metrics=['ROC-AUC: 0.91', 'EF1%: 12.4', 'BEDROC: 0.78'],
            consensus={'recommended': {'tier': 1, 'tier_label': 'High Confidence', 'compound': 'demo_lig', 'engine': 'gnina', 'record': 1, 'partner_rmsd': 0.88, 'rrf_score': 0.9421, 'qc_pass': True, 'rationale': ['Cross-engine RMSD < 2.0 Å']}},
            vsw_summary={'campaign_name': 'Inert VSW', 'status': 'succeeded', 'funnel': ['Stage 0: 50', 'HTVS: 25', 'XP: 5'], 'hits': [['1', 'demo_lig', 'PASS', 'XP', 'done', '-7.8', '-8.4', '-9.1', '0.89', '380 / 2.9']]},
        ),
    )
    assert r.status_code == 200, r.text
    assert r.content.startswith(b'%PDF-')
    assert len(r.content) > 50000


def test_multifigure_pandamap_report_pdf_and_zip():
    import base64
    import io
    import zipfile
    from PIL import Image

    def _png_b64(rgb: tuple[int, int, int]) -> str:
        buf = io.BytesIO()
        Image.new('RGB', (160, 100), rgb).save(buf, format='PNG')
        return base64.b64encode(buf.getvalue()).decode('ascii')

    client = TestClient(app, base_url='http://127.0.0.1:8000')
    headers = {'X-Studio-Request': 'review-project'}
    payload = {
        'format': 'pdf',
        'project_name': 'PandaMap Multi-Figure Test',
        'rows': [
            {'rank': 1, 'ligand': 'demo_lig', 'pose': 'pose_1', 'affinity': -8.4, 'cnn_score': 0.85, 'cnn_affinity': 7.1, 'le': 0.35, 'rmsd': 1.1},
        ],
        'include_pandamap': True,
        'pandamap_figures': [
            {'diagram': 'modern', 'label': 'Modern 2D', 'caption': 'PandaMap Modern 2D test caption.', 'data_base64': _png_b64((15, 118, 110))},
            {'diagram': 'atlas', 'label': 'Pocket Atlas Blueprint', 'caption': 'PandaMap Pocket Atlas test caption.', 'data_base64': _png_b64((152, 96, 33))},
        ],
    }
    r_pdf = client.post('/api/v1/report/generate', headers=headers, json=payload)
    assert r_pdf.status_code == 200 and r_pdf.content.startswith(b'%PDF')
    r_zip = client.post('/api/v1/report/generate', headers=headers, json={**payload, 'format': 'bundle_zip'})
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
        names = set(zf.namelist())
        assert any(n.endswith('Fig2b_PandaMap_01_modern.png') for n in names), names
        assert any(n.endswith('Fig2b_PandaMap_02_atlas.png') for n in names), names
