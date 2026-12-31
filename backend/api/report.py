"""DockForge Professional Scientific Report Generator (DF-REPORT-01).

Generates branded PDF reports, 500 DPI figure archives, and complete bundles
while preserving recorded scientific values without modifying underlying data.
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import io
import json
from pathlib import Path
import re
import os
import secrets
import shutil
import subprocess
import tempfile
import math
import zipfile
from backend.api.enrichment import (
    build_roc_svg,
    evaluate_virtual_screening,
    render_enrichment_summary_csv,
)
from backend.api.ensemble_qc import (
    build_ensemble_qc_svg,
    evaluate_ensemble_qc,
    render_conserved_waters_csv,
    render_ensemble_qc_csv,
)
from backend.api.posebusters_batch import (
    POSEBUSTERS_CHECKS,
    build_affinity_vs_cnn_svg,
    build_affinity_vs_rmsd_svg,
    compute_batch_metrics,
    normalize_pose_rows,
    render_posebusters_batch_csv,
)
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.auth import get_current_user, is_auth_enabled
from backend.config import APP_VERSION

router = APIRouter(tags=['Docking reports'])

ROOT_DIR = Path(__file__).resolve().parents[2]
LOGO_PRIMARY_PATH = ROOT_DIR / 'frontend' / 'assets' / 'logo-primary.png'
LOGO_SECONDARY_PATH = ROOT_DIR / 'frontend' / 'assets' / 'logo-secondary.png'

REPORT_SCHEMA_VERSION = '2.0'
MAX_IMAGE_B64_CHARS = 12_000_000
MAX_ROWS = 2000
MAX_PDF_ROWS = 60
PLOT_DPI = 500

# Shared DockForge Design System
PALETTE = {
    'forge_amber': '#986021',
    'scientific_teal': '#138477',
    'graphite': '#222C35',
    'ivory': '#FFF4DF',
    'white': '#FFFFFF',
    'secondary_text': '#68737E',
    'table_border': '#DCE2E6',
    'alternate_row': '#F5F7F8',
    'success': '#17623E',
    'warning': '#986021',
    'error': '#994747',
}

REPORT_THEMES: dict[str, dict[str, str]] = {
    'dockforge_amber': {
        'name': 'DockForge Amber',
        'primary': '#986021',
        'secondary': '#138477',
        'accent_tint': '#FFF4DF',
        'header_bg': '#222C35',
        'header_fg': '#FFFFFF',
    },
    'scientific_teal': {
        'name': 'Scientific Teal',
        'primary': '#138477',
        'secondary': '#986021',
        'accent_tint': '#EAF4F2',
        'header_bg': '#222C35',
        'header_fg': '#FFFFFF',
    },
    'monochrome': {
        'name': 'Monochrome',
        'primary': '#222C35',
        'secondary': '#68737E',
        'accent_tint': '#F5F7F8',
        'header_bg': '#222C35',
        'header_fg': '#FFFFFF',
    },
}

DEFAULT_LIMITATIONS_NOTICE = (
    'This report presents recorded project information and computational outputs. '
    'Scientific accuracy and experimental validity have not been independently established.'
)

# Register embedded Unicode sans-serif fonts if available locally
_FONT_REG = 'Helvetica'
_FONT_BOLD = 'Helvetica-Bold'
_FONT_ITALIC = 'Helvetica-Oblique'
_FONT_PATHS = [
    (
        'DFSans',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        'DFSans-Bold',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
        'DFSans-Oblique',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf',
    ),
    (
        'DFSans',
        '/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf',
        'DFSans-Bold',
        '/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf',
        'DFSans-Oblique',
        '/usr/share/fonts/truetype/liberation2/LiberationSans-Italic.ttf',
    ),
]
for _r_name, _r_path, _b_name, _b_path, _i_name, _i_path in _FONT_PATHS:
    if Path(_r_path).is_file() and Path(_b_path).is_file():
        try:
            pdfmetrics.registerFont(TTFont(_r_name, _r_path))
            pdfmetrics.registerFont(TTFont(_b_name, _b_path))
            _FONT_REG = _r_name
            _FONT_BOLD = _b_name
            if Path(_i_path).is_file():
                pdfmetrics.registerFont(TTFont(_i_name, _i_path))
                _FONT_ITALIC = _i_name
            else:
                _FONT_ITALIC = _r_name
            break
        except Exception:
            pass


def wcag_contrast_ratio(hex_fg: str, hex_bg: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two #RRGGBB hex colors."""
    def _lum(h: str) -> float:
        h = h.lstrip('#')
        rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    l1, l2 = _lum(hex_fg), _lum(hex_bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


class ReportRequest(BaseModel):
    format: str = Field(default='pdf', pattern='^(pdf|images_zip|bundle_zip)$')
    project_name: str = Field(default='Untitled Docking Project', max_length=160)
    project_id: str = Field(default='', max_length=80)
    mode: str = Field(default='Docking project', max_length=60)
    rank_metric: str = Field(default='CNNscore', max_length=40)
    notes: str = Field(default='', max_length=8000)
    config_notes: str = Field(default='', max_length=4000)
    config: dict[str, Any] = Field(default_factory=dict)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    files: list[dict[str, Any]] = Field(default_factory=list)
    prolif: dict[str, Any] | None = None
    snapshot_3d_b64: str | None = None
    figure_2d_b64: str | None = None
    ifp_matrix_b64: str | None = None
    pandamap_b64: str | None = None
    pandamap_caption: str = Field(default='', max_length=4000)
    pandamap_figures: list[dict[str, Any]] = Field(default_factory=list)
    superimpose_3d_b64: str | None = None
    use_pymol_superimpose: bool = False
    pymol_receptor_data: str | None = None
    pymol_receptor_ext: str = Field(default='pdb', max_length=12)
    pymol_ligand_data: str | None = None
    pymol_ligand_ext: str = Field(default='sdf', max_length=12)
    pymol_reference_data: str | None = None
    pymol_reference_ext: str = Field(default='sdf', max_length=12)
    enrichment_plot_b64: str | None = None
    pose_qc: dict[str, Any] | None = None
    provenance: dict[str, Any] | None = None
    input_qc_summary: str = Field(default='', max_length=2000)
    atomdock_explain: dict[str, Any] | None = None
    redock_bench: dict[str, Any] | None = None
    redock_cal_rows: list[list[str]] = Field(default_factory=list)
    enrichment_metrics: list[str] = Field(default_factory=list)
    consensus: dict[str, Any] | None = None
    vsw_summary: dict[str, Any] | None = None

    # Legacy & section toggles
    include_overview: bool = True
    include_summary: bool = True
    include_3d: bool = True
    include_2d: bool = True
    include_results: bool = True
    include_plots: bool = True
    include_prolif: bool = True
    include_config: bool = True
    include_manifest: bool = True
    include_glossary: bool = True
    include_notes: bool = False
    include_pandamap: bool = True
    include_superimpose: bool = True
    include_qc: bool = True
    include_atomdock: bool = True
    include_calibration: bool = True
    include_consensus: bool = True
    include_screening: bool = True
    include_prep_audit: bool = True
    include_methods: bool = True
    prep_audit: dict[str, Any] | None = None

    # Phase 3 analytical payloads (optional, strictly backward-compatible)
    include_phase3_analytics: bool = True
    posebusters_batch_poses: list[dict[str, Any]] = Field(default_factory=list)
    posebusters_rmsd_cutoff_a: float = Field(default=2.0, gt=0.0, le=20.0)
    enrichment_records: list[dict[str, Any]] = Field(default_factory=list)
    enrichment_lower_is_better: bool = True
    ensemble_members: list[dict[str, Any]] = Field(default_factory=list)
    ensemble_rmsd_cutoff_a: float = Field(default=2.0, gt=0.0, le=20.0)
    ensemble_water_cutoff_a: float = Field(default=1.5, gt=0.0, le=10.0)
    ensemble_water_min_pct: float = Field(default=50.0, ge=0.0, le=100.0)

    # DF-REPORT-01 Appearance & Layout options
    report_title: str = Field(default='Project Report', max_length=140)
    theme: str = Field(default='dockforge_amber', pattern='^(dockforge_amber|scientific_teal|monochrome)$')
    paper_size: str = Field(default='A4', pattern='^(A4|LETTER)$')
    orientation: str = Field(default='portrait', pattern='^(portrait|landscape)$')
    include_cover: bool = False
    show_logo: bool = True
    font_scale: float = Field(default=1.0, ge=0.85, le=1.2)
    margin_mm: float = Field(default=16.0, ge=12.0, le=25.0)

    # Figure presentation options
    figure_size: str = Field(default='standard', pattern='^(compact|standard|large)$')
    show_captions: bool = True

    # Metadata & Privacy controls
    researcher_name: str = Field(default='', max_length=120)
    institution: str = Field(default='', max_length=160)
    department: str = Field(default='', max_length=160)
    contact_info: str = Field(default='', max_length=160)
    include_researcher_name: bool = True
    include_institution: bool = True
    include_contact: bool = False
    hide_internal_ids: bool = True

    # v1.3.0 Publication PDF upgrades (optional, strictly backward-compatible)
    molecule_scope: str = Field(default='all', max_length=32)
    include_admet: bool = True
    admet_summary: dict[str, Any] | None = None
    admet_rows: list[dict[str, Any]] = Field(default_factory=list)
    admet_figure_b64: str | None = None
    include_key_contacts: bool = True
    key_contacts_summary: dict[str, Any] | None = None
    publication_figures: list[dict[str, Any]] = Field(default_factory=list)


def _safe_slug(name: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', (name or 'dockforge_report').strip()).strip('._-')
    return (cleaned or 'dockforge_report')[:64]


def _redact_paths(text: str) -> str:
    """Strip absolute local filesystem paths from user-facing report strings."""
    if not text:
        return ''
    redacted = re.sub(r'(?:/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+)(?:[/\\][^\s,;)\]]*)?', '[local path redacted]', text)
    return redacted


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s or s in ('—', '-', 'N/A', 'nan', 'NaN'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _pick_key(row: dict[str, Any], candidates: tuple[str, ...]) -> Any:
    lower_map = {str(k).lower(): v for k, v in row.items()}
    for c in candidates:
        if c in row and row[c] not in (None, ''):
            return row[c]
        if c.lower() in lower_map and lower_map[c.lower()] not in (None, ''):
            return lower_map[c.lower()]
    return None


def _decode_png_b64(data_url_or_b64: str | None, *, auto_trim: bool = False) -> bytes | None:
    if not data_url_or_b64 or len(data_url_or_b64) > MAX_IMAGE_B64_CHARS:
        return None
    raw_b64 = data_url_or_b64.split(',', 1)[1] if ',' in data_url_or_b64 else data_url_or_b64
    try:
        raw = base64.b64decode(raw_b64, validate=False)
    except Exception:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            if im.mode in ('RGBA', 'LA'):
                bg = Image.new('RGB', im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                rgb = bg
            else:
                rgb = im.convert('RGB')
            if auto_trim and rgb.width > 64 and rgb.height > 64:
                # Trim excessive uniform outer canvas margins without altering molecular content
                corner_px = rgb.getpixel((0, 0))
                bg_img = Image.new('RGB', rgb.size, corner_px)
                diff = ImageChops.difference(rgb, bg_img)
                bbox = diff.getbbox()
                if bbox:
                    bw = bbox[2] - bbox[0]
                    bh = bbox[3] - bbox[1]
                    if bw >= 32 and bh >= 32 and (bw < rgb.width * 0.92 or bh < rgb.height * 0.92):
                        rgb = ImageOps.expand(rgb.crop(bbox), border=14, fill=(255, 255, 255))
            out = io.BytesIO()
            rgb.save(out, format='PNG', optimize=True)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError):
        return None


def _normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    norm: list[dict[str, Any]] = []
    for idx, r in enumerate(rows[:MAX_ROWS], start=1):
        if not isinstance(r, dict):
            continue
        ligand = str(_pick_key(r, ('ligand', 'compound', 'name', 'file', 'title')) or f'Pose {idx}')
        pose = str(_pick_key(r, ('pose', 'pose_index', 'mode', 'id')) or idx)
        aff = _to_float(_pick_key(r, ('affinity', 'vina_affinity', 'minimizedAffinity', 'score', 'binding_affinity')))
        cnn_s = _to_float(_pick_key(r, ('cnn_score', 'CNNscore', 'cnnscore')))
        cnn_a = _to_float(_pick_key(r, ('cnn_affinity', 'CNNaffinity', 'cnnaffinity')))
        le = _to_float(_pick_key(r, ('le', 'LE', 'ligand_efficiency')))
        rmsd = _to_float(_pick_key(r, ('rmsd', 'ref_rmsd', 'RMSD', 'rmsd_ref')))
        engine = str(_pick_key(r, ('engine', 'source')) or 'GNINA')
        norm.append({
            'rank': idx,
            'ligand': ligand,
            'pose': pose,
            'affinity': aff,
            'cnn_score': cnn_s,
            'cnn_affinity': cnn_a,
            'le': le,
            'rmsd': rmsd,
            'engine': engine,
        })
    return norm


def _extract_prolif_contacts(prolif: dict[str, Any] | None) -> list[dict[str, str]]:
    if not isinstance(prolif, dict):
        return []
    contacts: list[dict[str, str]] = []
    poses = prolif.get('poses')
    if isinstance(poses, list):
        for p in poses:
            if not isinstance(p, dict):
                continue
            p_idx = str(p.get('pose') or p.get('pose_index') or '1')
            for item in (p.get('interactions') or p.get('contacts') or []):
                if not isinstance(item, dict):
                    continue
                res = str(item.get('residue') or item.get('protein_residue') or item.get('res') or '—')
                itype = str(item.get('interaction') or item.get('type') or item.get('kind') or 'Contact')
                dist = _to_float(item.get('distance_angstrom') if item.get('distance_angstrom') is not None else item.get('distance'))
                contacts.append({
                    'pose': p_idx,
                    'residue': res,
                    'interaction': itype,
                    'distance': f'{dist:.2f}' if dist is not None else '—',
                })
    return contacts


def _style_ax(ax) -> None:
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('#68737E')
    ax.spines['bottom'].set_color('#68737E')
    ax.grid(True, linestyle='--', alpha=0.35, color='#CBD5E1')
    ax.set_axisbelow(True)


def _make_pose_profile_plot(rows: list[dict[str, Any]], primary_hex: str, secondary_hex: str) -> bytes | None:
    top = rows[:20]
    affs = [r['affinity'] for r in top if r['affinity'] is not None]
    if not affs:
        return None
    fig, ax1 = plt.subplots(figsize=(7.2, 3.6), dpi=PLOT_DPI)
    xs = list(range(1, len(top) + 1))
    y_aff = [r['affinity'] if r['affinity'] is not None else 0.0 for r in top]
    bars = ax1.bar(xs, y_aff, color=secondary_hex, alpha=0.88, width=0.62, label='Empirical Affinity (kcal/mol)')
    ax1.set_xlabel('Ranked Pose Index', fontsize=9, fontweight='bold', color='#222C35')
    ax1.set_ylabel('Binding Affinity (kcal/mol)', fontsize=9, fontweight='bold', color=secondary_hex)
    ax1.tick_params(axis='y', labelcolor=secondary_hex, labelsize=8)
    ax1.tick_params(axis='x', labelsize=8)
    ax1.set_xticks(xs)
    _style_ax(ax1)

    has_cnn = any(r['cnn_score'] is not None for r in top)
    if has_cnn:
        ax2 = ax1.twinx()
        y_cnn = [r['cnn_score'] if r['cnn_score'] is not None else float('nan') for r in top]
        ax2.plot(xs, y_cnn, color=primary_hex, marker='o', linewidth=1.8, markersize=4.5, label='CNNscore')
        ax2.set_ylabel('GNINA CNNscore (0–1)', fontsize=9, fontweight='bold', color=primary_hex)
        ax2.set_ylim(0, 1.05)
        ax2.tick_params(axis='y', labelcolor=primary_hex, labelsize=8)
        ax2.spines['top'].set_visible(False)

    ax1.set_title('Recorded Top-Pose Affinity & CNNscore Profile', fontsize=10.5, fontweight='bold', color='#222C35', pad=10)
    min_aff = min(y_aff) if y_aff else -1.0
    if min_aff < 0:
        ax1.set_ylim(min_aff * 1.14, 0.2)
    for b, val in zip(bars, y_aff):
        if val != 0.0 and len(top) <= 12:
            y_pos = val + 0.28 if val < 0 else val - 0.28
            va_mode = 'bottom' if val < 0 else 'top'
            ax1.text(b.get_x() + b.get_width() / 2, y_pos, f'{val:.2f}', ha='center', va=va_mode, fontsize=7.0, color='#FFFFFF', fontweight='bold')
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white')
    plt.close(fig)
    return buf.getvalue()


def _make_score_landscape_plot(rows: list[dict[str, Any]], primary_hex: str, secondary_hex: str) -> bytes | None:
    pts = [(r['affinity'], r['cnn_score'], r['rank']) for r in rows if r['affinity'] is not None and r['cnn_score'] is not None]
    if len(pts) < 2:
        return None
    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=PLOT_DPI)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ranks = [p[2] for p in pts]
    sc = ax.scatter(xs, ys, c=ranks, cmap='viridis_r', s=46, edgecolors='#222C35', linewidths=0.5, alpha=0.92)
    ax.scatter([xs[0]], [ys[0]], s=110, facecolors='none', edgecolors=primary_hex, linewidths=2.0, label='Top Ranked Pose')
    cbar = fig.colorbar(sc, ax=ax, pad=0.02)
    cbar.set_label('Pose Rank', fontsize=8)
    cbar.ax.tick_params(labelsize=7.5)
    ax.set_xlabel('Empirical Affinity (kcal/mol) — lower is stronger', fontsize=9, fontweight='bold', color='#222C35')
    ax.set_ylabel('GNINA CNNscore — higher is stronger', fontsize=9, fontweight='bold', color='#222C35')
    ax.set_title('Recorded Docking Score Landscape (Affinity vs. CNNscore)', fontsize=10.5, fontweight='bold', color='#222C35', pad=10)
    ax.legend(frameon=True, facecolor='white', edgecolor='#DCE2E6', fontsize=8, loc='best')
    _style_ax(ax)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white')
    plt.close(fig)
    return buf.getvalue()


def _make_prolif_chart(contacts: list[dict[str, str]], secondary_hex: str) -> bytes | None:
    if not contacts:
        return None
    counts: dict[str, int] = {}
    for c in contacts:
        k = c['interaction']
        counts[k] = counts.get(k, 0) + 1
    items = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    labels = [k for k, _ in items][::-1]
    vals = [v for _, v in items][::-1]
    fig, ax = plt.subplots(figsize=(6.4, 3.2), dpi=PLOT_DPI)
    bars = ax.barh(labels, vals, color=secondary_hex, height=0.58)
    ax.set_xlabel('Recorded Contact Count', fontsize=9, fontweight='bold', color='#222C35')
    ax.set_title('ProLIF Protein–Ligand Interaction Distribution', fontsize=10.5, fontweight='bold', color='#222C35', pad=9)
    ax.tick_params(labelsize=8)
    _style_ax(ax)
    for b, v in zip(bars, vals):
        ax.text(v + 0.12, b.get_y() + b.get_height() / 2, str(v), va='center', fontsize=8, fontweight='bold', color='#222C35')
    ax.set_xlim(0, max(vals) * 1.18 + 0.5)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white', bbox_inches='tight', pad_inches=0.14)
    plt.close(fig)
    return buf.getvalue()


def _ade_res_label(item: dict[str, Any]) -> str:
    for k in ('residue', 'residue_id', 'res_id', 'label', 'res', 'name', 'id'):
        v = item.get(k)
        if v not in (None, ''):
            return str(v)
    rname = item.get('residue_name') or item.get('res_name') or item.get('resname') or ''
    rnum = item.get('residue_number') if item.get('residue_number') is not None else (
        item.get('res_num') if item.get('res_num') is not None else (
            item.get('resnum') if item.get('resnum') is not None else item.get('resseq')
        )
    )
    chain = item.get('chain') or item.get('chain_id') or ''
    if rname or rnum is not None:
        base = f"{rname}{rnum if rnum is not None else ''}"
        return f"{base}.{chain}" if chain else base
    return '—'


def _ade_comp(item: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        if k in item and item[k] is not None:
            v = _to_float(item[k])
            if v is not None:
                return v
    return None


def _make_atomdock_chart(ade: dict[str, Any] | None, primary_hex: str, secondary_hex: str) -> bytes | None:
    if not isinstance(ade, dict):
        return None
    res_list = ade.get('by_residue')
    if not isinstance(res_list, list) or not res_list:
        return None
    parsed = []
    for item in res_list:
        if not isinstance(item, dict):
            continue
        label = _ade_res_label(item)
        e = _ade_comp(item, ('total_energy', 'energy', 'total', 'delta_e'))
        if e is not None and abs(e) >= 0.005:
            parsed.append((label, e))
    if not parsed:
        return None
    parsed.sort(key=lambda x: abs(x[1]), reverse=True)
    top = parsed[:12][::-1]
    labels = [x[0] for x in top]
    vals = [x[1] for x in top]
    y_pos = list(range(len(top)))
    bar_colors = [secondary_hex if v < 0 else '#994747' for v in vals]
    fig, ax = plt.subplots(figsize=(6.8, max(2.6, 0.34 * len(top) + 1.2)), dpi=PLOT_DPI)
    bars = ax.barh(y_pos, vals, color=bar_colors, height=0.6)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels)
    ax.axvline(0.0, color='#222C35', linewidth=0.8)
    ax.set_xlabel('Per-Residue Energy Contribution ΔE (kcal/mol)', fontsize=9, fontweight='bold', color='#222C35')
    ax.set_title('AtomDockExplain Top Pocket Residue Contributions (500 DPI)', fontsize=10.5, fontweight='bold', color='#222C35', pad=9)
    ax.tick_params(labelsize=8)
    _style_ax(ax)
    lo_x = min(min(vals), 0.0)
    hi_x = max(max(vals), 0.0)
    span = max(hi_x - lo_x, 0.5)
    ax.set_xlim(lo_x - span * 0.24, hi_x + span * 0.24)
    for b, v in zip(bars, vals):
        offset = -span * 0.025 if v < 0 else span * 0.025
        ha = 'right' if v < 0 else 'left'
        ax.text(v + offset, b.get_y() + b.get_height() / 2, f'{v:+.2f}', va='center', ha=ha, fontsize=7.5, fontweight='bold', color='#222C35')
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white', bbox_inches='tight', pad_inches=0.14)
    plt.close(fig)
    return buf.getvalue()


def _make_redock_rmsd_chart(bench: dict[str, Any] | None, primary_hex: str, secondary_hex: str) -> bytes | None:
    if not isinstance(bench, dict):
        return None
    poses = bench.get('poses')
    if not isinstance(poses, list) or not poses:
        return None
    pts = []
    for idx, item in enumerate(poses[:20], start=1):
        if not isinstance(item, dict):
            continue
        rmsd = _to_float(item.get('rmsd_angstrom') if 'rmsd_angstrom' in item else item.get('rmsd'))
        if rmsd is not None:
            pts.append((str(item.get('label') or f'P{idx}'), rmsd))
    if not pts:
        return None
    labels = [x[0] for x in pts]
    vals = [x[1] for x in pts]
    bar_colors = [secondary_hex if v <= 2.0 else primary_hex for v in vals]
    fig, ax = plt.subplots(figsize=(6.8, 3.3), dpi=PLOT_DPI)
    xs = list(range(len(pts)))
    ax.bar(xs, vals, color=bar_colors, width=0.6)
    ax.axhline(2.0, color='#17623E', linestyle='--', linewidth=1.2, label='2.0 Å Strict Cutoff')
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, rotation=35, ha='right', fontsize=7.5)
    ax.set_ylabel('Heavy-Atom RMSD (Å)', fontsize=9, fontweight='bold', color='#222C35')
    ax.set_title('Re-Docking Validation Bench — Pose RMSD vs. Crystal Reference', fontsize=10.5, fontweight='bold', color='#222C35', pad=9)
    ax.legend(frameon=True, facecolor='white', edgecolor='#DCE2E6', fontsize=8)
    _style_ax(ax)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white')
    plt.close(fig)
    return buf.getvalue()


def _find_pymol_bin() -> str | None:
    env_bin = (os.environ.get('DOCKFORGE_PYMOL_BIN') or '').strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    for cand in (shutil.which('pymol'), '/usr/local/bin/pymol', '/usr/bin/pymol'):
        if cand and Path(cand).is_file():
            return cand
    return None


def _safe_ext(ext: str, default: str) -> str:
    clean = re.sub(r'[^a-z0-9]', '', (ext or '').lower())
    return clean if clean in ('pdb', 'cif', 'mmcif', 'pdbqt', 'sdf', 'mol', 'mol2') else default


def _render_pymol_superimpose(req: ReportRequest) -> bytes | None:
    """Render a 300 DPI headless PyMOL ray-traced 3D superimpose PNG (reference cyan + docked amber)."""
    pymol_bin = _find_pymol_bin()
    if not pymol_bin or not req.pymol_ligand_data or not req.pymol_reference_data:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix='df_pymol_') as td_str:
            td = Path(td_str)
            lig_path = td / f"docked.{_safe_ext(req.pymol_ligand_ext, 'sdf')}"
            ref_path = td / f"reference.{_safe_ext(req.pymol_reference_ext, 'sdf')}"
            lig_path.write_text(req.pymol_ligand_data, encoding='utf-8')
            ref_path.write_text(req.pymol_reference_data, encoding='utf-8')

            lines = [
                'bg_color white',
                'set all_states, off',
                'set ray_trace_mode, 1',
                'set ray_shadows, 0',
                'set antialias, 2',
                'set stick_radius, 0.18',
            ]
            if req.pymol_receptor_data:
                rec_path = td / f"receptor.{_safe_ext(req.pymol_receptor_ext, 'pdb')}"
                rec_path.write_text(req.pymol_receptor_data, encoding='utf-8')
                lines += [
                    f'load {rec_path}, receptor',
                    'hide everything, receptor',
                    'show cartoon, receptor',
                    'color gray85, receptor',
                    'set cartoon_transparency, 0.35, receptor',
                ]
            lines += [
                f'load {ref_path}, reference',
                f'load {lig_path}, docked',
                'show sticks, reference',
                'show sticks, docked',
                'color cyan, reference and elem C',
                'color tv_orange, docked and elem C',
                'util.cnc reference',
                'util.cnc docked',
            ]
            if req.pymol_receptor_data:
                lines += [
                    'select pocket, byres (receptor within 4.5 of (docked or reference))',
                    'show lines, pocket',
                    'color gray60, pocket and elem C',
                    'distance hbonds, docked, receptor, 3.3, mode=2',
                    'hide labels, hbonds',
                    'color tv_yellow, hbonds',
                ]
            out_png = td / 'superimpose.png'
            lines += [
                'zoom (docked or reference), 4.5',
                'orient (docked or reference)',
                f'png {out_png}, width=1200, height=900, dpi=300, ray=1',
                'quit',
            ]
            pml_path = td / 'render.pml'
            pml_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

            proc = subprocess.run(
                [pymol_bin, '-cq', str(pml_path)],
                capture_output=True,
                text=True,
                timeout=25,
            )
            if proc.returncode != 0 or not out_png.is_file() or out_png.stat().st_size < 1000:
                return None
            b64 = base64.b64encode(out_png.read_bytes()).decode('ascii')
            return _decode_png_b64(b64, auto_trim=True)
    except Exception:
        return None


def _rl_image_fit(png_bytes: bytes, max_w_mm: float = 166, max_h_mm: float = 95) -> RLImage:
    with Image.open(io.BytesIO(png_bytes)) as im:
        iw, ih = im.size
    ratio = min((max_w_mm * mm) / max(iw, 1), (max_h_mm * mm) / max(ih, 1))
    img = RLImage(io.BytesIO(png_bytes), width=iw * ratio, height=ih * ratio)
    img.hAlign = 'CENTER'
    return img


def _fit_logo_dims(path: Path, max_w: float, max_h: float) -> tuple[float, float]:
    try:
        with Image.open(path) as im:
            iw, ih = im.size
        if iw > 0 and ih > 0:
            scale = min(max_w / float(iw), max_h / float(ih))
            return iw * scale, ih * scale
    except Exception:
        pass
    return max_w, max_h


class _NumberedCanvas(rl_canvas.Canvas):
    """Two-pass ReportLab canvas for exact 'Page X of Y' footers and branded headers."""

    def __init__(self, *args, chrome_ctx: dict[str, Any] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._chrome_ctx = chrome_ctx or {}

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(total_pages)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int):
        ctx = self._chrome_ctx
        w, h = self._pagesize
        m_lr = ctx['margin_lr']
        primary = ctx['c_primary']
        graphite = ctx['c_graphite']
        muted = ctx['c_muted']
        border = ctx['c_border']
        page_num = self._pageNumber
        is_cover = bool(ctx.get('include_cover')) and page_num == 1

        self.saveState()
        # Compact header on subsequent pages (or non-cover pages > 1)
        if page_num > 1:
            hdr_y = h - 13 * mm
            self.setStrokeColor(primary)
            self.setLineWidth(1.2)
            self.line(m_lr, hdr_y - 2.5 * mm, w - m_lr, hdr_y - 2.5 * mm)
            logo_drawn = False
            text_x = m_lr
            if ctx.get('show_logo') and LOGO_PRIMARY_PATH.is_file():
                try:
                    lw, lh = _fit_logo_dims(LOGO_PRIMARY_PATH, 26.0 * mm, 6.0 * mm)
                    self.drawImage(
                        str(LOGO_PRIMARY_PATH),
                        m_lr,
                        hdr_y - 1.3 * mm,
                        width=lw,
                        height=lh,
                        preserveAspectRatio=True,
                        mask='auto',
                    )
                    text_x = m_lr + lw + 2.5 * mm
                    logo_drawn = True
                except Exception:
                    pass
            self.setFont(_FONT_BOLD, 8)
            self.setFillColor(graphite)
            hdr_label = f"·  {ctx['project_name'][:52]}" if logo_drawn else f"DockForge  ·  {ctx['project_name'][:54]}"
            self.drawString(text_x, hdr_y, hdr_label)
            self.setFont(_FONT_REG, 7.5)
            self.setFillColor(muted)
            self.drawRightString(w - m_lr, hdr_y, f"{ctx['report_id']}  ·  v{APP_VERSION}")

        # Footer on all non-cover pages
        if not is_cover:
            ftr_y = 12 * mm
            self.setStrokeColor(border)
            self.setLineWidth(0.6)
            self.line(m_lr, ftr_y + 3.2 * mm, w - m_lr, ftr_y + 3.2 * mm)
            self.setFont(_FONT_REG, 7.5)
            self.setFillColor(muted)
            left_parts = [ctx['report_id'], ctx['generated_utc'], 'Validation: Not independently established']
            self.drawString(m_lr, ftr_y, '  |  '.join(left_parts))
            self.drawRightString(w - m_lr, ftr_y, f'Page {page_num} of {total_pages}')
        self.restoreState()



def _fill_blank_cells(rows):
    out = []
    for r_i, row in enumerate(rows):
        if r_i == 0:
            out.append(row)
        else:
            out.append(['-' if (c is None or (isinstance(c, str) and not c.strip())) else c for c in row])
    return out



def _make_prep_pka_plot(prep_audit: dict[str, Any] | None, primary_hex: str, secondary_hex: str) -> bytes | None:
    """Diverging lollipop plot of PROPKA predicted pKa vs model pKa around Target pH."""
    if not isinstance(prep_audit, dict):
        return None
    recs = prep_audit.get('receptors') or []
    pka_rows: list[dict[str, Any]] = []
    target_ph = 7.4
    for r in recs:
        if not isinstance(r, dict):
            continue
        st = r.get('stats') if isinstance(r.get('stats'), dict) else r
        if st.get('ph') is not None:
            try:
                target_ph = float(st.get('ph'))
            except Exception:
                pass
        rows = st.get('propka_residues') or []
        if isinstance(rows, list) and rows:
            pka_rows = [x for x in rows if isinstance(x, dict) and x.get('pka') is not None and x.get('model_pka') is not None]
            break
    if not pka_rows:
        return None
    # Prefer pocket residues first, then largest |delta_pka|
    pocket_only = [x for x in pka_rows if x.get('in_pocket') is True]
    chosen = pocket_only if len(pocket_only) >= 3 else pka_rows
    chosen = sorted(chosen, key=lambda x: abs(float(x.get('delta_pka') or 0.0)), reverse=True)[:16]
    chosen.reverse()

    fig, ax = plt.subplots(figsize=(6.8, max(3.0, 0.28 * len(chosen) + 1.1)), dpi=300)
    y_pos = list(range(len(chosen)))
    labels = [f"{x.get('residue', '?')} [{x.get('assigned_state', '')}]" for x in chosen]
    pkas = [float(x['pka']) for x in chosen]
    models = [float(x['model_pka']) for x in chosen]

    ax.axvline(target_ph, color=primary_hex, linestyle='--', linewidth=1.2, alpha=0.85, label=f'Target pH ({target_ph:.1f})')
    for y, m, p in zip(y_pos, models, pkas):
        ax.plot([m, p], [y, y], color='#94A3B8', linewidth=1.4, zorder=2)
    ax.scatter(models, y_pos, color='#94A3B8', s=28, zorder=3, label='Model intrinsic pKa')
    ax.scatter(pkas, y_pos, color=secondary_hex, s=42, zorder=4, label='PROPKA microenvironment pKa')
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=7.5)
    ax.set_xlabel('pKa', fontsize=8.5, fontweight='bold')
    ax.set_title('Receptor Microenvironment pKa Shifts (PROPKA)', fontsize=9.5, fontweight='bold', pad=8)
    ax.legend(frameon=False, fontsize=7.2, loc='lower right')
    _style_ax(ax)
    fig.tight_layout()
    out = io.BytesIO()
    fig.savefig(out, format='png', dpi=300)
    plt.close(fig)
    return out.getvalue()


def _make_pocket_hetatm_plot(prep_audit: dict[str, Any] | None, primary_hex: str, secondary_hex: str) -> bytes | None:
    """Pocket HETATM & Water Map: min distance to pocket (A) vs crystallographic B-factor (A^2)."""
    if not isinstance(prep_audit, dict):
        return None
    items = prep_audit.get('pocket_hetatms') or []
    pts = [
        it for it in items
        if isinstance(it, dict) and it.get('min_dist') is not None and it.get('mean_bfactor') is not None
    ]
    if not pts:
        return None

    fig, ax = plt.subplots(figsize=(6.4, 3.4), dpi=300)
    # Shaded conserved-water zone (<= 5 A, B <= 30 A^2)
    ax.axvspan(0, 5.0, ymin=0, ymax=1, color='#DCFCE7', alpha=0.25, zorder=0)
    ax.axhline(30.0, color='#15803D', linestyle=':', linewidth=0.9, alpha=0.7)
    ax.axvline(5.0, color='#15803D', linestyle=':', linewidth=0.9, alpha=0.7)

    markers = {'metal': 'D', 'cofactor': 's', 'water': 'o', 'buffer': 'x', 'other': '^'}
    for retained, color, lbl_prefix in ((True, secondary_hex, 'Retained'), (False, '#94A3B8', 'Stripped')):
        sub = [p for p in pts if bool(p.get('retained', p.get('default_keep'))) == retained]
        if not sub:
            continue
        for cat in sorted({str(p.get('category', 'other')) for p in sub}):
            csub = [p for p in sub if str(p.get('category', 'other')) == cat]
            xs = [float(p['min_dist']) for p in csub]
            ys = [float(p['mean_bfactor']) for p in csub]
            ax.scatter(xs, ys, c=color, marker=markers.get(cat, 'o'), s=42, alpha=0.9,
                       label=f'{lbl_prefix} {cat} (n={len(csub)})', zorder=3)
            for p in csub:
                if retained or cat in ('metal', 'cofactor'):
                    ax.annotate(str(p.get('id', '')), (float(p['min_dist']), float(p['mean_bfactor'])),
                                fontsize=6.5, xytext=(4, 3), textcoords='offset points', color='#1E293B')

    ax.set_xlabel('Minimum Distance to Binding Pocket (Å)', fontsize=8.5, fontweight='bold')
    ax.set_ylabel('Mean Crystallographic B-Factor (Å²)', fontsize=8.5, fontweight='bold')
    ax.set_title('Binding-Site Cofactor, Metal & Water Retention Audit', fontsize=9.5, fontweight='bold', pad=8)
    ax.legend(frameon=False, fontsize=7.0, ncol=2, loc='upper right')
    _style_ax(ax)
    fig.tight_layout()
    out = io.BytesIO()
    fig.savefig(out, format='png', dpi=300)
    plt.close(fig)
    return out.getvalue()


def _make_ligand_charge_plot(prep_audit: dict[str, Any] | None, primary_hex: str, secondary_hex: str) -> bytes | None:
    """Bar chart of formal net charge states across prepared ligands at target pH."""
    if not isinstance(prep_audit, dict):
        return None
    ligs = prep_audit.get('ligands') or []
    charges: list[int] = []
    target_ph = 7.4
    for l in ligs:
        if not isinstance(l, dict):
            continue
        st = l.get('stats') if isinstance(l.get('stats'), dict) else l
        if st.get('ph') is not None:
            try:
                target_ph = float(st.get('ph'))
            except Exception:
                pass
        fc = st.get('formal_charges')
        if isinstance(fc, list):
            for c in fc:
                try:
                    charges.append(int(c))
                except Exception:
                    pass
    if not charges:
        return None

    from collections import Counter
    cnt = Counter(charges)
    xs = sorted(cnt.keys())
    ys = [cnt[k] for k in xs]
    labels = [f'{k:+d}' if k != 0 else '0 (neutral)' for k in xs]

    fig, ax = plt.subplots(figsize=(5.8, 3.0), dpi=300)
    bar_colors = [primary_hex if k == 0 else secondary_hex for k in xs]
    bars = ax.bar(labels, ys, color=bar_colors, width=0.55, edgecolor='#1E293B', linewidth=0.5)
    for b, v in zip(bars, ys):
        ax.text(b.get_x() + b.get_width() / 2.0, v + max(ys) * 0.03, str(v), ha='center', va='bottom', fontsize=8, fontweight='bold')
    ax.set_xlabel(f'Formal Net Charge at pH {target_ph:.1f}', fontsize=8.5, fontweight='bold')
    ax.set_ylabel('Prepared Ligands (n)', fontsize=8.5, fontweight='bold')
    ax.set_title('Ligand Ionization State Distribution', fontsize=9.5, fontweight='bold', pad=8)
    ax.set_ylim(0, max(ys) * 1.2 + 0.5)
    _style_ax(ax)
    fig.tight_layout()
    out = io.BytesIO()
    fig.savefig(out, format='png', dpi=300)
    plt.close(fig)
    return out.getvalue()


def _attach_prep_figures(req: ReportRequest, figures: dict[str, bytes]) -> None:
    if not req.include_prep_audit or not isinstance(req.prep_audit, dict):
        return
    theme = REPORT_THEMES.get(req.theme, REPORT_THEMES['dockforge_amber'])
    p_hex, s_hex = theme['primary'], theme['secondary']
    for fname, fn in (
        ('prep_propka_pka_shifts.png', _make_prep_pka_plot),
        ('prep_pocket_hetatms_map.png', _make_pocket_hetatm_plot),
        ('prep_ligand_charge_dist.png', _make_ligand_charge_plot),
    ):
        if fname not in figures:
            try:
                img = fn(req.prep_audit, p_hex, s_hex)
                if img:
                    figures[fname] = img
            except Exception:
                pass


def _build_methods_paragraph(req: ReportRequest, rows: list[dict[str, Any]]) -> str:
    """Auto-generate a concise, citation-ready Methods & Reproducibility paragraph."""
    pa = req.prep_audit if isinstance(req.prep_audit, dict) else {}
    recs = pa.get('receptors') or []
    ligs = pa.get('ligands') or []
    hets = pa.get('pocket_hetatms') or []
    cfg = req.config if isinstance(req.config, dict) else {}

    parts: list[str] = []
    # 1. Receptor prep
    if recs:
        r0 = recs[0]
        st = r0.get('stats') if isinstance(r0.get('stats'), dict) else r0
        ph = st.get('ph', 7.4)
        meth = st.get('protonation_method', 'PDB2PQR/PROPKA')
        hb, ha = st.get('hydrogens_before'), st.get('hydrogens_after')
        h_note = f' (explicit hydrogens {hb} -> {ha})' if (hb is not None and ha is not None) else ''
        retained_hets = [h.get('id') for h in hets if isinstance(h, dict) and h.get('retained')]
        het_note = f' Retained binding-site heteroatoms: {", ".join(retained_hets[:10])}.' if retained_hets else ''
        parts.append(
            f'Receptor coordinates were prepared in DockForge v2.2 with structural repair (PDBFixer) and '
            f'microenvironment-aware protonation at pH {ph} via {meth}{h_note}.{het_note}'
        )
    # 2. Ligand prep
    if ligs:
        l0 = ligs[0]
        st = l0.get('stats') if isinstance(l0.get('stats'), dict) else l0
        ph = st.get('ph', 7.4)
        meth = st.get('protonation_method', 'OpenBabel')
        n_mol = sum(int((x.get('stats') or x).get('molecules_prepared') or 1) for x in ligs if isinstance(x, dict))
        minimized = any((x.get('stats') or x).get('minimized') for x in ligs if isinstance(x, dict))
        min_note = ' and MMFF94s force-field geometry minimization' if minimized else ''
        parts.append(
            f'Ligand structures (n = {n_mol}) were standardized, desalted, protonated at pH {ph} ({meth}), '
            f'and prepared with RDKit ETKDGv3 3D conformer generation{min_note}.'
        )
    # 3. Docking setup
    engine = str(cfg.get('engine') or cfg.get('docking_engine') or 'GNINA').upper()
    exh = cfg.get('exhaustiveness') or (pa.get('search_box') or {}).get('exhaustiveness') or '8'
    seed = cfg.get('seed') or 'recorded'
    sb = pa.get('search_box') if isinstance(pa.get('search_box'), dict) else {}
    if sb.get('center') and sb.get('size'):
        c = sb['center']
        s = sb['size']
        vol = sb.get('volume')
        vol_s = f' (volume {vol:.0f} A^3)' if isinstance(vol, (int, float)) else ''
        box_note = f' centered at ({c[0]:.2f}, {c[1]:.2f}, {c[2]:.2f}) A with dimensions {s[0]:.1f} x {s[1]:.1f} x {s[2]:.1f} A{vol_s}'
    else:
        box_note = ' using the project-defined binding-site search box'
    parts.append(
        f'Molecular docking was executed with {engine}{box_note}, exhaustiveness = {exh}, and random seed = {seed}, '
        f'yielding {len(rows)} ranked pose(s).'
    )
    # 4. QC & validation
    parts.append(
        'Docked poses were validated against full PoseBusters physical-validity criteria (8/8 checks: bond lengths, '
        'bond angles, internal clashes, aromatic ring and double-bond planarity, tetrahedral chirality, CIP R/S & E/Z '
        'stereochemistry preservation, and scaled 0.8x vdW protein-ligand volume overlap <= 7.5%) alongside '
        'symmetry-corrected Pose x Pose RMSD clustering and protein-ligand interaction profiling.'
    )
    return ' '.join(parts)


def _prep_audit_csv_bundles(prep_audit: dict[str, Any] | None) -> dict[str, bytes]:
    """Build Supplementary Information CSV files from prep_audit metadata."""
    out: dict[str, bytes] = {}
    if not isinstance(prep_audit, dict):
        return out
    # 1. Pocket HETATMs CSV
    hets = [h for h in (prep_audit.get('pocket_hetatms') or []) if isinstance(h, dict)]
    if hets:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(['ID', 'Resname', 'Chain', 'Resseq', 'Category', 'Min_Dist_A', 'Mean_Bfactor_A2', 'Conserved_Water', 'Action'])
        for h in hets:
            w.writerow([
                h.get('id', ''), h.get('resname', ''), h.get('chain', ''), h.get('resseq', ''),
                h.get('category', ''), h.get('min_dist', ''), h.get('mean_bfactor', ''),
                'Yes' if h.get('conserved_water') else 'No',
                'Retained' if h.get('retained', h.get('default_keep')) else 'Stripped',
            ])
        out['tables/pocket_hetatms_audit.csv'] = buf.getvalue().encode('utf-8')
    # 2. PROPKA pKa CSV
    pka_rows = []
    for r in (prep_audit.get('receptors') or []):
        st = r.get('stats') if isinstance(r, dict) and isinstance(r.get('stats'), dict) else (r if isinstance(r, dict) else {})
        for row in (st.get('propka_residues') or []):
            if isinstance(row, dict):
                pka_rows.append((r.get('out_name') or r.get('name') or 'receptor', st.get('ph', 7.4), row))
    if pka_rows:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(['Receptor', 'Target_pH', 'Residue', 'PROPKA_pKa', 'Model_pKa', 'Delta_pKa', 'In_Pocket_8A', 'Assigned_State'])
        for rname, ph, row in pka_rows:
            w.writerow([
                rname, ph, row.get('residue', ''), row.get('pka', ''), row.get('model_pka', ''),
                row.get('delta_pka', ''), row.get('in_pocket', ''), row.get('assigned_state', ''),
            ])
        out['tables/propka_pka_audit.csv'] = buf.getvalue().encode('utf-8')
    # 3. Ligand Prep CSV
    lig_rows = []
    for l in (prep_audit.get('ligands') or []):
        st = l.get('stats') if isinstance(l, dict) and isinstance(l.get('stats'), dict) else (l if isinstance(l, dict) else {})
        recs = st.get('ligand_records') or []
        if recs:
            for rec in recs:
                if isinstance(rec, dict):
                    lig_rows.append((l.get('out_name') or l.get('name') or 'ligand', st.get('ph', 7.4), st.get('protonation_method', ''), rec))
    if lig_rows:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(['File', 'Name', 'Target_pH', 'Method', 'Net_Charge', 'Heavy_Atoms', 'Hydrogens', 'MW', 'cLogP', 'TPSA', 'HBD', 'HBA', 'RotBonds', 'Prepared_SMILES'])
        for fname, ph, meth, rec in lig_rows:
            w.writerow([
                fname, rec.get('name', ''), ph, meth, rec.get('net_charge', ''),
                rec.get('heavy_atoms', ''), rec.get('hydrogens', ''),
                rec.get('mw', ''), rec.get('clogp', ''), rec.get('tpsa', ''),
                rec.get('hbd', ''), rec.get('hba', ''), rec.get('rotatable_bonds', ''),
                rec.get('smiles', ''),
            ])
        out['tables/ligand_prep_audit.csv'] = buf.getvalue().encode('utf-8')
    sv_rows = []
    for r in (prep_audit.get('receptors') or []):
        if isinstance(r, dict) and isinstance(r.get('strucora_validation'), dict):
            sv_rows.append((r.get('out_name') or r.get('name') or 'receptor', r['strucora_validation']))
    if sv_rows:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(['Receptor', 'PDB_ID', 'Disposition', 'Resolution_A', 'R_Free', 'Clashscore', 'Rama_Outliers_Pct', 'Missing_Residues', 'Chains', 'ATOM_Count', 'Altloc_Atoms', 'SHA256'])
        for rname, sv in sv_rows:
            w.writerow([rname, sv.get('pdb_id',''), sv.get('disposition',''), sv.get('resolution_a',''), (sv.get('wwpdb') or {}).get('r_free',''), (sv.get('wwpdb') or {}).get('clashscore',''), (sv.get('wwpdb') or {}).get('rama_outliers_pct',''), sv.get('missing_residues_count',''), sv.get('chain_count',''), sv.get('atom_count',''), sv.get('altloc_atoms',''), sv.get('sha256','')])
        out['tables/strucora_protein_validation.csv'] = buf.getvalue().encode('utf-8')
        out['strucora_validation_report.json'] = (json.dumps([{'receptor': n, 'validation': v} for n, v in sv_rows], indent=2) + '\n').encode('utf-8')
    return out


def _build_pdf(
    req: ReportRequest,
    user_display: str,
    rows: list[dict[str, Any]],
    contacts: list[dict[str, str]],
    figures: dict[str, bytes],
    report_id: str,
) -> bytes:
    _attach_prep_figures(req, figures)
    buf = io.BytesIO()
    generated_utc = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')

    theme = REPORT_THEMES.get(req.theme, REPORT_THEMES['dockforge_amber'])
    c_primary = colors.HexColor(theme['primary'])
    c_secondary = colors.HexColor(theme['secondary'])
    c_tint = colors.HexColor(theme['accent_tint'])
    c_graphite = colors.HexColor(PALETTE['graphite'])
    c_muted = colors.HexColor(PALETTE['secondary_text'])
    c_border = colors.HexColor(PALETTE['table_border'])
    c_alt = colors.HexColor(PALETTE['alternate_row'])
    c_hdr_bg = colors.HexColor(theme['header_bg'])
    c_hdr_fg = colors.HexColor(theme['header_fg'])

    base_size = LETTER if req.paper_size == 'LETTER' else A4
    pagesize = landscape(base_size) if req.orientation == 'landscape' else base_size
    page_w, page_h = pagesize
    m_lr = req.margin_mm * mm
    m_tb = 18 * mm
    content_w = page_w - 2 * m_lr
    content_w_mm = content_w / mm

    fig_scale_map = {'compact': 0.72, 'standard': 0.92, 'large': 1.0}
    fig_h_map = {'compact': 68.0, 'standard': 88.0, 'large': 108.0}
    fig_max_w = content_w_mm * fig_scale_map[req.figure_size]
    fig_max_h = fig_h_map[req.figure_size]

    fs = req.font_scale
    styles = getSampleStyleSheet()
    st_title = ParagraphStyle('DFTitle', parent=styles['Heading1'], fontName=_FONT_BOLD, fontSize=20 * fs, leading=24 * fs, textColor=c_graphite, spaceAfter=2)
    st_sub = ParagraphStyle('DFSub', parent=styles['Normal'], fontName=_FONT_REG, fontSize=9.5 * fs, leading=13 * fs, textColor=c_muted, spaceAfter=4)
    st_h2 = ParagraphStyle('DFH2', parent=styles['Heading2'], fontName=_FONT_BOLD, fontSize=12.5 * fs, leading=16 * fs, textColor=c_primary, spaceBefore=10, spaceAfter=4, keepWithNext=True)
    st_body = ParagraphStyle('DFBody', parent=styles['Normal'], fontName=_FONT_REG, fontSize=9.5 * fs, leading=13.5 * fs, textColor=c_graphite)
    st_cap = ParagraphStyle('DFCap', parent=styles['Normal'], fontName=_FONT_ITALIC, fontSize=8.5 * fs, leading=11.5 * fs, textColor=c_muted, alignment=1, spaceBefore=3, spaceAfter=8)
    st_cell = ParagraphStyle('DFCell', parent=styles['Normal'], fontName=_FONT_REG, fontSize=8.5 * fs, leading=11 * fs, textColor=c_graphite)
    st_cell_b = ParagraphStyle('DFCellB', parent=st_cell, fontName=_FONT_BOLD)
    st_cell_r = ParagraphStyle('DFCellR', parent=st_cell, alignment=2)
    st_th = ParagraphStyle('DFTh', parent=st_cell, fontName=_FONT_BOLD, textColor=c_hdr_fg)
    st_th_r = ParagraphStyle('DFThR', parent=st_th, alignment=2)
    st_notice = ParagraphStyle('DFNotice', parent=st_body, fontSize=8.8 * fs, leading=12.5 * fs, textColor=c_graphite)

    def P(text: Any, style=st_cell) -> Paragraph:
        val = '—' if text is None or str(text).strip() == '' else str(text)
        return Paragraph(xml_escape(val), style)

    def TH(text: str, right: bool = False) -> Paragraph:
        return Paragraph(xml_escape(text), st_th_r if right else st_th)

    researcher_label = (req.researcher_name.strip() or user_display) if req.include_researcher_name else 'Omitted by privacy setting'
    institution_label = (req.institution.strip() or 'Not recorded') if req.include_institution else 'Omitted by privacy setting'
    dept_label = req.department.strip() or 'Not recorded'
    contact_label = (req.contact_info.strip() or 'Not recorded') if req.include_contact else ''

    doc = SimpleDocTemplate(
        buf,
        pagesize=pagesize,
        leftMargin=m_lr,
        rightMargin=m_lr,
        topMargin=m_tb + 4 * mm,
        bottomMargin=m_tb,
        title=f'{req.report_title} — {req.project_name}',
        author=researcher_label,
    )

    chrome_ctx = {
        'margin_lr': m_lr,
        'c_primary': c_primary,
        'c_graphite': c_graphite,
        'c_muted': c_muted,
        'c_border': c_border,
        'project_name': req.project_name,
        'report_id': report_id,
        'generated_utc': generated_utc,
        'show_logo': req.show_logo,
        'include_cover': req.include_cover,
    }

    story: list[Any] = []
    fig_counter = 0

    def add_figure(img_bytes: bytes, caption_text: str):
        nonlocal fig_counter
        fig_counter += 1
        items: list[Any] = [_rl_image_fit(img_bytes, max_w_mm=fig_max_w, max_h_mm=fig_max_h)]
        if req.show_captions:
            items.append(Paragraph(f'<b>Figure {fig_counter}.</b> {xml_escape(caption_text)}', st_cap))
        else:
            items.append(Spacer(1, 3 * mm))
        story.append(KeepTogether(items))

    # Optional Cover Page
    if req.include_cover:
        story.append(Spacer(1, 22 * mm))
        cov_logo_shown = False
        if req.show_logo and LOGO_PRIMARY_PATH.is_file():
            try:
                lw, lh = _fit_logo_dims(LOGO_PRIMARY_PATH, 68 * mm, 16 * mm)
                logo = RLImage(str(LOGO_PRIMARY_PATH), width=lw, height=lh)
                logo.hAlign = 'LEFT'
                story.append(logo)
                story.append(Spacer(1, 4 * mm))
                cov_logo_shown = True
            except Exception:
                pass
        story.append(Paragraph('Molecular Research Workspace' if cov_logo_shown else 'DockForge · Molecular Research Workspace', st_sub))
        story.append(Paragraph(xml_escape(req.report_title), st_title))
        story.append(Paragraph(xml_escape(req.project_name), ParagraphStyle('DFCoverProj', parent=st_h2, fontSize=14 * fs, spaceBefore=4, spaceAfter=14)))
        cover_meta = [
            [P('Report Identifier', st_cell_b), P(report_id)],
            [P('Researcher', st_cell_b), P(researcher_label)],
            [P('Institution', st_cell_b), P(institution_label)],
            [P('Generated (UTC)', st_cell_b), P(generated_utc)],
            [P('Application Version', st_cell_b), P(f'DockForge v{APP_VERSION} (Schema {REPORT_SCHEMA_VERSION})')],
            [P('Validation Status', st_cell_b), P('Not independently established')],
        ]
        t_cov = Table(_fill_blank_cells(cover_meta), colWidths=[content_w * 0.30, content_w * 0.70])
        t_cov.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), c_alt),
            ('GRID', (0, 0), (-1, -1), 0.5, c_border),
            ('PADDING', (0, 0), (-1, -1), 6),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(t_cov)
        story.append(PageBreak())

    # First-page Branded Header
    if not req.include_cover:
        hdr_left: list[Any] = []
        if req.show_logo and LOGO_PRIMARY_PATH.is_file():
            try:
                lw, lh = _fit_logo_dims(LOGO_PRIMARY_PATH, 48 * mm, 11.5 * mm)
                logo = RLImage(str(LOGO_PRIMARY_PATH), width=lw, height=lh)
                logo.hAlign = 'LEFT'
                hdr_left.append(logo)
            except Exception:
                hdr_left.append(Paragraph('<b>DockForge</b>', st_title))
        else:
            hdr_left.append(Paragraph('<b>DockForge</b>', st_title))
        hdr_left.append(Paragraph('Molecular Research Workspace', st_sub))

        hdr_right = [
            Paragraph(f'<b>{xml_escape(req.report_title)}</b>', ParagraphStyle('DFHdrR1', parent=st_body, fontName=_FONT_BOLD, fontSize=11 * fs, alignment=2)),
            Paragraph(xml_escape(req.project_name), ParagraphStyle('DFHdrR2', parent=st_body, fontSize=9.5 * fs, textColor=c_primary, alignment=2)),
            Paragraph(f'{xml_escape(report_id)}  ·  {generated_utc}  ·  v{APP_VERSION}', ParagraphStyle('DFHdrR3', parent=st_sub, fontSize=8 * fs, alignment=2)),
        ]
        t_hdr = Table([[hdr_left, hdr_right]], colWidths=[content_w * 0.45, content_w * 0.55])
        t_hdr.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LINEBELOW', (0, 0), (-1, 0), 1.8, c_primary),
        ]))
        story.append(t_hdr)
        story.append(Spacer(1, 5 * mm))

    sec_idx = 0

    def next_sec(title: str) -> Paragraph:
        nonlocal sec_idx
        sec_idx += 1
        return Paragraph(f'{sec_idx:02d}. {xml_escape(title)}', st_h2)

    # Project Overview & Executive Summary
    if req.include_overview or req.include_summary:
        story.append(next_sec('Project Overview & Recorded Summary'))
        top_row = rows[0] if rows else None
        rec_names = ', '.join(Path(str(f.get('name', ''))).name for f in req.files if str(f.get('role', '')).lower() == 'receptor' and f.get('name')) or 'Not recorded'
        lig_names = ', '.join(Path(str(f.get('name', ''))).name for f in req.files if str(f.get('role', '')).lower() in ('ligand', 'ligands') and f.get('name')) or 'Not recorded'
        ref_names = ', '.join(Path(str(f.get('name', ''))).name for f in req.files if str(f.get('role', '')).lower() == 'reference' and f.get('name')) or 'Not recorded'

        summary_rows = [
            [P('Researcher', st_cell_b), P(researcher_label), P('Report Identifier', st_cell_b), P(report_id)],
            [P('Institution / Dept.', st_cell_b), P(f'{institution_label} / {dept_label}' if req.department.strip() else institution_label), P('Total Scored Poses', st_cell_b), P(len(rows))],
            [P('Receptor File(s)', st_cell_b), P(rec_names[:65]), P('Ranking Metric', st_cell_b), P(req.rank_metric)],
            [P('Ligand / Pose File(s)', st_cell_b), P(lig_names[:65]), P('Best Affinity (kcal/mol)', st_cell_b),
             P(f"{min(r['affinity'] for r in rows if r['affinity'] is not None):.2f}" if any(r['affinity'] is not None for r in rows) else 'Not recorded')],
            [P('Reference Ligand', st_cell_b), P(ref_names[:65]), P('Best CNNscore / CNNaff', st_cell_b),
             P(f"{top_row['cnn_score']:.3f} / {top_row['cnn_affinity']:.2f}" if top_row and top_row['cnn_score'] is not None and top_row['cnn_affinity'] is not None
               else (f"{top_row['cnn_score']:.3f}" if top_row and top_row['cnn_score'] is not None else 'Not recorded'))],
        ]
        if contact_label:
            summary_rows.append([P('Contact', st_cell_b), P(contact_label), P('Workspace Mode', st_cell_b), P(req.mode)])
        t_sum = Table(_fill_blank_cells(summary_rows), colWidths=[content_w * 0.20, content_w * 0.32, content_w * 0.23, content_w * 0.25])
        t_sum.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), c_alt),
            ('BACKGROUND', (2, 0), (2, -1), c_alt),
            ('GRID', (0, 0), (-1, -1), 0.5, c_border),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('PADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(t_sum)
        story.append(Spacer(1, 4 * mm))

    if 'Fig1_3D_Binding_Mode.png' in figures:
        add_figure(figures['Fig1_3D_Binding_Mode.png'], 'Recorded 3D binding-site snapshot captured from the DockForge Mol* viewer.')

    if 'Fig1b_PyMOL_Superimpose.png' in figures:
        add_figure(figures['Fig1b_PyMOL_Superimpose.png'], '300 DPI PyMOL ray-traced 3D pose superimposition (co-crystallized reference in cyan; docked pose in amber; coordinates as supplied).')

    if 'Fig1b_3D_Superimpose.png' in figures:
        add_figure(figures['Fig1b_3D_Superimpose.png'], 'Recorded 3D pose superimposition snapshot (Mol* reference/partner overlay; coordinates as supplied).')

    if 'Fig2_2D_Diagram.png' in figures:
        add_figure(figures['Fig2_2D_Diagram.png'], 'Recorded 2D interaction diagram exported from DockForge (computational contacts; not experimentally verified).')

    pm_multi_keys = [k for k in figures if k.startswith('Fig2b_PandaMap_') and k != 'Fig2b_PandaMap_Diagram.png']
    if pm_multi_keys:
        sec_start = len(story)
        if len(pm_multi_keys) > 1:
            story.append(next_sec('PandaMap Publication Figures'))
        pm_meta = {
            f"Fig2b_PandaMap_{idx:02d}_{re.sub(r'[^A-Za-z0-9_-]+', '_', str(item.get('diagram') or f'fig{idx}')).strip('_') or f'fig{idx}'}.png": item
            for idx, item in enumerate(req.pandamap_figures[:12], start=1)
            if isinstance(item, dict)
        }
        for idx_k, k in enumerate(pm_multi_keys):
            meta = pm_meta.get(k) or {}
            cap = str(meta.get('caption') or '').strip()
            if not cap:
                lbl = re.sub(r'\s+diagram$', '', str(meta.get('label') or meta.get('diagram') or 'Publication').strip(), flags=re.I)
                cap = f'PandaMap {lbl} interaction diagram (separate cutoff model from ProLIF).'
            add_figure(figures[k], cap)
            if idx_k == 0 and len(pm_multi_keys) > 1 and len(story) > sec_start:
                grouped = story[sec_start:]
                del story[sec_start:]
                story.append(KeepTogether(grouped))
    elif 'Fig2b_PandaMap_Diagram.png' in figures:
        pm_cap = req.pandamap_caption.strip() or 'Publication-grade 2D/pocket interaction diagram rendered via PandaMap (separate cutoff model from ProLIF).'
        add_figure(figures['Fig2b_PandaMap_Diagram.png'], pm_cap)

    # Recorded Results Table (REPORT-DEFECT-01 fixed: high-contrast white bold header on Graphite)
    if req.include_results:
        story.append(next_sec('Recorded Pose Ranking & Affinity Table'))
        if rows:
            hdr = [
                TH('#', right=True),
                TH('Ligand / Pose'),
                TH('Affinity\n(kcal/mol)', right=True),
                TH('CNNscore', right=True),
                TH('CNNaff', right=True),
                TH('LE', right=True),
                TH('Ref RMSD\n(Å)', right=True),
            ]
            pose_data = [hdr]
            if rows and rows[0].get('rmsd') is None and isinstance(req.pose_qc, dict):
                _qrmsd = req.pose_qc.get('rmsd')
                if isinstance(_qrmsd, dict):
                    rows[0]['rmsd'] = _to_float(_qrmsd.get('rmsd') if 'rmsd' in _qrmsd else _qrmsd.get('rmsd_angstrom'))
            for r in rows[:MAX_PDF_ROWS]:
                pose_data.append([
                    P(r['rank'], st_cell_r),
                    P(f"{r['ligand']} ({r['pose']})" if r['pose'] and f"({r['pose']})" not in r['ligand'] else r['ligand']),
                    P(f"{r['affinity']:.2f}" if r['affinity'] is not None else '—', st_cell_r),
                    P(f"{r['cnn_score']:.3f}" if r['cnn_score'] is not None else '—', st_cell_r),
                    P(f"{r['cnn_affinity']:.2f}" if r['cnn_affinity'] is not None else '—', st_cell_r),
                    P(f"{r['le']:.3f}" if r['le'] is not None else '—', st_cell_r),
                    P(f"{r['rmsd']:.2f}" if r['rmsd'] is not None else '—', st_cell_r),
                ])
            col_w = [content_w * f for f in (0.06, 0.36, 0.13, 0.12, 0.11, 0.10, 0.12)]
            t_poses = Table(_fill_blank_cells(pose_data), colWidths=col_w, repeatRows=1)
            t_poses.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('BACKGROUND', (0, 1), (-1, 1), c_tint),
                ('ROWBACKGROUNDS', (0, 2), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.5, c_border),
                ('PADDING', (0, 0), (-1, -1), 4.5),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ]))
            story.append(t_poses)
            note_txt = 'Note: "—" indicates a value was not recorded in the source dataset; missing values are not inferred.'
            if len(rows) > MAX_PDF_ROWS:
                note_txt += f' Showing top {MAX_PDF_ROWS} of {len(rows)} poses (complete CSV included in bundle).'
            story.append(Paragraph(note_txt, st_cap))
        else:
            story.append(Paragraph('No scored pose rows are currently recorded in this project.', st_body))

    if 'Fig3_Pose_Profile.png' in figures:
        add_figure(figures['Fig3_Pose_Profile.png'], 'Recorded empirical affinity (kcal/mol) and CNNscore across ranked docking poses (500 DPI).')

    if 'Fig4_Score_Landscape.png' in figures:
        add_figure(figures['Fig4_Score_Landscape.png'], 'Recorded docking score landscape comparing empirical affinity against CNNscore (500 DPI).')

    # ProLIF Interactions
    if req.include_prolif and contacts:
        story.append(next_sec('Recorded Protein–Ligand Interaction Profile (ProLIF)'))
        c_hdr = [TH('Residue'), TH('Interaction Type'), TH('Distance (Å)', right=True), TH('Pose', right=True)]
        c_data = [c_hdr] + [[P(c['residue']), P(c['interaction']), P(c['distance'], st_cell_r), P(c['pose'], st_cell_r)] for c in contacts[:40]]
        t_c = Table(_fill_blank_cells(c_data), colWidths=[content_w * 0.28, content_w * 0.38, content_w * 0.18, content_w * 0.16], repeatRows=1)
        t_c.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
            ('GRID', (0, 0), (-1, -1), 0.5, c_border),
            ('PADDING', (0, 0), (-1, -1), 4.5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(t_c)
        if 'Fig5_ProLIF_Interactions.png' in figures:
            story.append(Spacer(1, 3 * mm))
            add_figure(figures['Fig5_ProLIF_Interactions.png'], 'Distribution of recorded protein–ligand interaction types detected by ProLIF (500 DPI).')
        ifp_mat_png = _decode_png_b64(req.ifp_matrix_b64) if req.ifp_matrix_b64 else None
        if ifp_mat_png:
            figures['Fig5b_MultiPose_IFP_Matrix.png'] = ifp_mat_png
            story.append(Spacer(1, 3 * mm))
            add_figure(ifp_mat_png, 'Multi-pose ProLIF interaction fingerprint (IFP) matrix comparing residue contacts and docking scores across ranked poses.')

    # Pose QC & Pre-Docking Input QC
    if req.include_qc and (req.pose_qc or req.input_qc_summary.strip()):
        qc_block: list[Any] = [next_sec('Pose & Input Quality Control (QC)')]
        if req.input_qc_summary.strip():
            in_txt = re.sub(r'^\s*pre[\s\-\u2013\u2014]*docking(?:\s+input)?\s+qc\s*[:\-\u2013\u2014]?\s*', '', req.input_qc_summary.strip(), flags=re.I)
            qc_block.append(Paragraph(f'<b>Pre-Docking Input QC:</b> {xml_escape(_redact_paths(in_txt))}', st_body))
            qc_block.append(Spacer(1, 2.5 * mm))
        if isinstance(req.pose_qc, dict) and req.pose_qc:
            qc_rows = [[TH('Pose QC Metric'), TH('Exact Recorded Value / Details')]]

            def _fmt_qc_dict(key: str, d: dict[str, Any]) -> tuple[str, str]:
                kl = key.lower()
                if kl == 'clashes':
                    cnt = d.get('clash_count', d.get('count', 0))
                    md = _to_float(d.get('min_distance'))
                    wp = d.get('worst_pair')
                    parts = [f'{cnt} steric clash(es)']
                    if md is not None:
                        parts.append(f'min distance {md:.2f} Å')
                    if wp:
                        parts.append(f'closest pair: {wp}')
                    if d.get('status'):
                        parts.append(f'[{str(d["status"]).upper()}]')
                    return 'Steric Clashes', ' · '.join(parts)
                if kl == 'rmsd':
                    rv = _to_float(d.get('rmsd') if 'rmsd' in d else (d.get('rmsd_angstrom') if 'rmsd_angstrom' in d else d.get('value')))
                    parts = [f'{rv:.2f} Å' if rv is not None else '—']
                    if d.get('method'):
                        parts.append(str(d['method']))
                    if d.get('status'):
                        parts.append(f'[{str(d["status"]).upper()}]')
                    return 'Reference Ligand RMSD', ' · '.join(parts)
                if kl == 'ifp_recovery':
                    pct = _to_float(d.get('recovery_pct') if 'recovery_pct' in d else (d.get('pct') if 'pct' in d else d.get('percent')))
                    tan = _to_float(d.get('tanimoto') if 'tanimoto' in d else d.get('tanimoto_similarity'))
                    parts = []
                    if pct is not None:
                        parts.append(f'{pct:.0f}% native contacts recovered')
                    if tan is not None:
                        parts.append(f'Tanimoto {tan:.2f}')
                    if d.get('matched') is not None and d.get('total') is not None:
                        parts.append(f'({d["matched"]}/{d["total"]})')
                    if d.get('status'):
                        parts.append(f'[{str(d["status"]).upper()}]')
                    return 'Native IFP Recovery', ' · '.join(parts) or str(d)
                if kl == 'geometry':
                    st = str(d.get('status') or 'recorded').upper()
                    passed = d.get('passed') if d.get('passed') is not None else d.get('checks_passed')
                    total = d.get('total') if d.get('total') is not None else d.get('checks_total')
                    parts = [st]
                    if passed is not None and total is not None:
                        pb_tag = 'PoseBusters ' if int(total) >= 6 else ''
                        parts.append(f'({pb_tag}{passed}/{total} checks passed)')
                    issues = d.get('issues')
                    if isinstance(issues, list) and issues:
                        parts.append('— ' + '; '.join(str(x) for x in issues[:4]))
                    elif d.get('summary') or d.get('message'):
                        parts.append(str(d.get('summary') or d.get('message')))
                    elif total is not None and int(total) >= 6:
                        parts.append('· Bonds, angles, clashes, rings, sp² double bonds & chirality')
                    return 'Internal Pose Geometry (PoseBusters)', ' '.join(parts)
                if kl == 'strain':
                    sv = _to_float(d.get('strain_kcal') if 'strain_kcal' in d else (d.get('energy_kcal') if 'energy_kcal' in d else (d.get('delta_e') if 'delta_e' in d else d.get('value'))))
                    gsv = _to_float(d.get('global_strain_kcal'))
                    rrmsd = _to_float(d.get('relaxation_rmsd_angstrom'))
                    pbr = _to_float(d.get('pb_energy_ratio'))
                    ff = d.get('forcefield') or d.get('force_field') or d.get('method')
                    tether = _to_float(d.get('tether_angstrom'))
                    parts = [f'ΔE_local = {sv:.2f} kcal/mol' if sv is not None else '—']
                    if gsv is not None:
                        parts.append(f'ΔE_global (ETKDGv3) = {gsv:.2f} kcal/mol')
                    if rrmsd is not None:
                        parts.append(f'Relax RMSD {rrmsd:.3f} Å')
                    if pbr is not None:
                        parts.append(f'PB ratio {pbr:.2f}')
                    if ff:
                        ff_str = f'{ff} ({tether:.2f} Å tether)' if tether is not None else str(ff)
                        parts.append(ff_str)
                    if d.get('status'):
                        parts.append(f'[{str(d["status"]).upper()}]')
                    return 'Ligand Conformational Strain', ' · '.join(parts)
                if kl == 'buried_sasa':
                    bp = _to_float(d.get('buried_pct') if 'buried_pct' in d else d.get('pct'))
                    ba = _to_float(d.get('buried_sasa_a2') if 'buried_sasa_a2' in d else (d.get('buried_area') if 'buried_area' in d else d.get('delta_sasa')))
                    parts = []
                    if bp is not None:
                        parts.append(f'{bp:.0f}% buried')
                    if ba is not None:
                        parts.append(f'{ba:.1f} Å²')
                    if d.get('status'):
                        parts.append(f'[{str(d["status"]).upper()}]')
                    return 'Buried Surface Area (SASA)', ' · '.join(parts) or str(d)
                vals = [f'{sk.replace("_", " ")}: {sv}' for sk, sv in d.items() if sv not in (None, '', [], {}) and not isinstance(sv, (dict, list))]
                return key.replace('_', ' ').title(), ' · '.join(vals) if vals else '—'

            skip_keys = {'ok', 'details', 'checks', 'warnings', 'issues', 'raw'}
            for k, v in req.pose_qc.items():
                if k in skip_keys or v is None:
                    continue
                if isinstance(v, dict):
                    lbl, txt = _fmt_qc_dict(str(k), v)
                    qc_rows.append([P(lbl, st_cell_b), P(_redact_paths(txt))])
                elif not isinstance(v, list):
                    qc_rows.append([P(str(k).replace('_', ' ').title(), st_cell_b), P(_redact_paths(str(v)))])
            checks = req.pose_qc.get('checks')
            if isinstance(checks, list):
                for ch in checks[:15]:
                    if isinstance(ch, dict):
                        cname = ch.get('name') or ch.get('check') or ch.get('metric') or 'Check'
                        cval = ch.get('message') or ch.get('detail') or ch.get('status') or ch.get('value') or '—'
                        qc_rows.append([P(str(cname), st_cell_b), P(_redact_paths(str(cval)))])
            warns = req.pose_qc.get('warnings') or req.pose_qc.get('issues')
            if isinstance(warns, list) and warns:
                qc_rows.append([P('Recorded Warnings', st_cell_b), P('; '.join(_redact_paths(str(w)) for w in warns[:8]))])
            if len(qc_rows) > 1:
                t_qc = Table(_fill_blank_cells(qc_rows), colWidths=[content_w * 0.34, content_w * 0.66], repeatRows=1)
                t_qc.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                    ('GRID', (0, 0), (-1, -1), 0.5, c_border),
                    ('PADDING', (0, 0), (-1, -1), 4.5),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ]))
                qc_block.append(t_qc)
        story.append(KeepTogether(qc_block))

    # AtomDockExplain Per-Residue Energy Attribution
    if req.include_atomdock and isinstance(req.atomdock_explain, dict) and (req.atomdock_explain.get('by_residue') or req.atomdock_explain.get('summary')):
        story.append(next_sec('AtomDockExplain — Per-Residue Energy Attribution'))
        ade_sum = req.atomdock_explain.get('summary') or {}
        if isinstance(ade_sum, dict) and ade_sum:
            tot_e = _to_float(ade_sum.get('total_energy'))
            vdw_e = _to_float(ade_sum.get('total_vdw'))
            el_e = _to_float(ade_sum.get('total_electrostatic'))
            hb_e = _to_float(ade_sum.get('total_hbond'))
            pills = []
            if tot_e is not None:
                pills.append(f'Total ΔE: {tot_e:+.2f} kcal/mol')
            if vdw_e is not None:
                pills.append(f'vdW: {vdw_e:+.2f}')
            if el_e is not None:
                pills.append(f'Electrostatic: {el_e:+.2f}')
            if hb_e is not None:
                pills.append(f'H-Bond: {hb_e:+.2f}')
            if pills:
                story.append(Paragraph('<b>Recorded Energy Summary:</b> ' + xml_escape('  ·  '.join(pills)), st_body))
                story.append(Spacer(1, 2.5 * mm))
        res_list = req.atomdock_explain.get('by_residue') or []
        if isinstance(res_list, list) and res_list:
            ade_rows = [[TH('Residue'), TH('Total ΔE', right=True), TH('vdW', right=True), TH('Electrostatic', right=True), TH('H-Bond / Other', right=True)]]
            nonzero_res = [
                it for it in res_list
                if isinstance(it, dict) and abs(_ade_comp(it, ('total_energy', 'energy', 'total', 'delta_e')) or 0.0) >= 0.005
            ] or [it for it in res_list if isinstance(it, dict)]
            for item in nonzero_res[:15]:
                e_tot = _ade_comp(item, ('total_energy', 'energy', 'total', 'delta_e'))
                e_vdw = _ade_comp(item, ('vdw', 'vdw_energy', 'total_vdw', 'e_vdw'))
                e_el = _ade_comp(item, ('electrostatic', 'elec', 'electrostatic_energy', 'elec_energy', 'total_electrostatic', 'e_elec'))
                e_hb = _ade_comp(item, ('hbond', 'hbond_energy', 'total_hbond', 'e_hbond', 'hydrophobic', 'hydrophobic_energy', 'other'))
                ade_rows.append([
                    P(_ade_res_label(item), st_cell_b),
                    P(f'{e_tot:+.2f}' if e_tot is not None else '—', st_cell_r),
                    P(f'{e_vdw:+.2f}' if e_vdw is not None else '—', st_cell_r),
                    P(f'{e_el:+.2f}' if e_el is not None else '—', st_cell_r),
                    P(f'{e_hb:+.2f}' if e_hb is not None else '—', st_cell_r),
                ])
            t_ade = Table(_fill_blank_cells(ade_rows), colWidths=[content_w * 0.28, content_w * 0.18, content_w * 0.18, content_w * 0.18, content_w * 0.18], repeatRows=1)
            t_ade.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.5, c_border),
                ('PADDING', (0, 0), (-1, -1), 4.5),
            ]))
            story.append(t_ade)
        if 'Fig6_AtomDock_Explain.png' in figures:
            story.append(Spacer(1, 3 * mm))
            add_figure(figures['Fig6_AtomDock_Explain.png'], 'Recorded AtomDockExplain per-residue energy attribution profile (500 DPI).')

    # Re-Docking Calibration & Enrichment
    if req.include_calibration and (req.redock_bench or req.redock_cal_rows or req.enrichment_metrics or 'Fig8_Enrichment_Curve.png' in figures):
        story.append(next_sec('Re-Docking Calibration & Enrichment Validation'))
        if isinstance(req.redock_bench, dict) and req.redock_bench.get('summary'):
            rs = req.redock_bench['summary']
            t1 = _to_float(rs.get('top1_rmsd'))
            best = _to_float(rs.get('best_rmsd'))
            r2 = rs.get('success_rate_2a_pct')
            diag = str(rs.get('diagnosis') or 'Recorded')
            rec_txt = str(rs.get('recommendation') or '')
            story.append(Paragraph(
                f'<b>Re-Docking Bench [{xml_escape(diag)}]:</b> '
                f'Top-1 RMSD: {f"{t1:.2f} Å" if t1 is not None else "—"}  ·  '
                f'Best-of-N RMSD: {f"{best:.2f} Å" if best is not None else "—"}  ·  '
                f'≤2.0 Å Hit Rate: {xml_escape(str(r2) + "%" if r2 is not None else "—")}'
                + (f'<br/><i>{xml_escape(rec_txt)}</i>' if rec_txt else ''),
                st_body,
            ))
            story.append(Spacer(1, 2.5 * mm))
        if req.redock_cal_rows:
            cal_hdr = [TH('Rung'), TH('Protocol'), TH('Top-1', right=True), TH('Best', right=True), TH('Clashes'), TH('PLIF'), TH('Diagnosis'), TH('Verdict')]
            cal_data = [cal_hdr]
            for row in req.redock_cal_rows[:10]:
                # Source table has 10 cols: Rung, Protocol, Top-1, Best, Clashes, Chirality, Strain, PLIF, Diagnosis, Verdict
                padded = list(row) + ['—'] * max(0, 10 - len(row))
                cal_data.append([
                    P(padded[0], st_cell_b), P(padded[1]), P(padded[2], st_cell_r), P(padded[3], st_cell_r),
                    P(padded[4]), P(padded[7]), P(padded[8]), P(padded[9], st_cell_b),
                ])
            t_cal = Table(_fill_blank_cells(cal_data), colWidths=[content_w * f for f in (0.10, 0.21, 0.10, 0.10, 0.11, 0.09, 0.17, 0.12)], repeatRows=1)
            t_cal.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.5, c_border),
                ('PADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(t_cal)
            story.append(Spacer(1, 3 * mm))
        if 'Fig7_Calibration_RMSD.png' in figures:
            add_figure(figures['Fig7_Calibration_RMSD.png'], 'Recorded re-docking heavy-atom RMSD against the co-crystallized reference ligand (500 DPI).')
        if req.enrichment_metrics and 'Fig8_Enrichment_Curve.png' in figures:
            fig_counter += 1
            enr_img = _rl_image_fit(figures['Fig8_Enrichment_Curve.png'], max_w_mm=fig_max_w, max_h_mm=fig_max_h)
            enr_block = [
                Paragraph('<b>Recorded Enrichment Metrics:</b> ' + xml_escape('  ·  '.join(req.enrichment_metrics[:10])), st_body),
                Spacer(1, 2 * mm),
                enr_img,
            ]
            if req.show_captions:
                enr_block.append(Paragraph(f'<b>Figure {fig_counter}.</b> Recorded active/decoy enrichment or affinity correlation plot exported from the Calibration panel.', st_cap))
            else:
                enr_block.append(Spacer(1, 3 * mm))
            story.append(KeepTogether(enr_block))
        else:
            if req.enrichment_metrics:
                story.append(Paragraph('<b>Recorded Enrichment Metrics:</b> ' + xml_escape('  ·  '.join(req.enrichment_metrics[:10])), st_body))
                story.append(Spacer(1, 2 * mm))
            if 'Fig8_Enrichment_Curve.png' in figures:
                add_figure(figures['Fig8_Enrichment_Curve.png'], 'Recorded active/decoy enrichment or affinity correlation plot exported from the Calibration panel.')

    # Multi-Engine Consensus Recommendation
    if req.include_consensus and isinstance(req.consensus, dict) and isinstance(req.consensus.get('recommended'), dict):
        story.append(next_sec('Multi-Engine Consensus Recommendation'))
        rec = req.consensus['recommended']
        c_rows = [
            [TH('Consensus Parameter'), TH('Recorded Value')],
            [P('Confidence Tier', st_cell_b), P(f"Tier {rec.get('tier', '—')} ({rec.get('tier_label', 'Recorded')})")],
            [P('Recommended Pose', st_cell_b), P(f"{rec.get('compound', '—')} ({str(rec.get('engine', '')).upper()} #{rec.get('record', '—')})")],
            [P('Cross-Engine RMSD (Å)', st_cell_b), P(f"{_to_float(rec.get('partner_rmsd')):.2f}" if _to_float(rec.get('partner_rmsd')) is not None else '—')],
            [P('RRF Consensus Score', st_cell_b), P(f"{_to_float(rec.get('rrf_score')):.4f}" if _to_float(rec.get('rrf_score')) is not None else '—')],
            [P('Stage 0 QC Status', st_cell_b), P('PASS' if rec.get('qc_pass') else 'WARNING / NOT VERIFIED')],
        ]
        t_con = Table(_fill_blank_cells(c_rows), colWidths=[content_w * 0.34, content_w * 0.66], repeatRows=1)
        t_con.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
            ('GRID', (0, 0), (-1, -1), 0.5, c_border),
            ('PADDING', (0, 0), (-1, -1), 4.5),
        ]))
        story.append(t_con)
        rationale = rec.get('rationale')
        if isinstance(rationale, list) and rationale:
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph('<b>Recorded Rationale:</b> ' + xml_escape(' · '.join(str(x) for x in rationale[:6])), st_body))

    # Virtual Screening (VSW) Summary
    if req.include_screening and isinstance(req.vsw_summary, dict) and (req.vsw_summary.get('hits') or req.vsw_summary.get('funnel')):
        story.append(next_sec('Virtual Screening (VSW) Funnel & Top Hits'))
        cname = str(req.vsw_summary.get('campaign_name') or 'VSW Campaign')
        cstatus = str(req.vsw_summary.get('status') or 'recorded')
        funnel_txt = '  →  '.join(str(x) for x in (req.vsw_summary.get('funnel') or [])[:6])
        story.append(Paragraph(f'<b>Campaign:</b> {xml_escape(cname)} ({xml_escape(cstatus)})' + (f'<br/><b>Funnel:</b> {xml_escape(funnel_txt)}' if funnel_txt else ''), st_body))
        hits = req.vsw_summary.get('hits') or []
        if isinstance(hits, list) and hits:
            story.append(Spacer(1, 2.5 * mm))
            v_rows = [[TH('#', right=True), TH('Ligand'), TH('Stage'), TH('Status'), TH('Tier 1', right=True), TH('Tier 2', right=True), TH('Tier 3', right=True), TH('CNN', right=True)]]
            for h in hits[:15]:
                padded = list(h) + ['—'] * max(0, 10 - len(h))
                v_rows.append([P(padded[0], st_cell_r), P(padded[1]), P(padded[3]), P(padded[4]), P(padded[5], st_cell_r), P(padded[6], st_cell_r), P(padded[7], st_cell_r), P(padded[8], st_cell_r)])
            t_vsw = Table(_fill_blank_cells(v_rows), colWidths=[content_w * f for f in (0.06, 0.26, 0.12, 0.12, 0.11, 0.11, 0.11, 0.11)], repeatRows=1)
            t_vsw.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.5, c_border),
                ('PADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(t_vsw)

        # Recorded Configuration
    if req.include_config:
        story.append(next_sec('Recorded Project Configuration'))
        cfg_items = [(k, v) for k, v in (req.config or {}).items() if v not in (None, '', [], {})]
        if cfg_items:
            cfg_data = [[TH('Parameter'), TH('Recorded Value'), TH('Parameter'), TH('Recorded Value')]]
            def _fmt_cfg_val(v: Any) -> str:
                if isinstance(v, bool):
                    return 'Yes' if v else 'No'
                sv = str(v).strip()
                if sv.lower() == 'true':
                    return 'Yes'
                if sv.lower() == 'false':
                    return 'No'
                return _redact_paths(sv)
            for i in range(0, len(cfg_items), 2):
                k1, v1 = cfg_items[i]
                k2, v2 = cfg_items[i + 1] if i + 1 < len(cfg_items) else ('', '')
                cfg_data.append([P(k1, st_cell_b), P(_fmt_cfg_val(v1)), P(k2, st_cell_b) if k2 else P(''), P(_fmt_cfg_val(v2)) if k2 else P('')])
            t_cfg = Table(_fill_blank_cells(cfg_data), colWidths=[content_w * 0.24, content_w * 0.26, content_w * 0.24, content_w * 0.26], repeatRows=1)
            t_cfg.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.5, c_border),
                ('PADDING', (0, 0), (-1, -1), 4.5),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ]))
            story.append(t_cfg)
        else:
            story.append(Paragraph('No explicit run configuration parameters were recorded for this project.', st_body))

    # Researcher Notes (opt-in for privacy)
    if req.include_notes and (req.notes.strip() or req.config_notes.strip()):
        story.append(next_sec('Researcher-Authored Notes'))
        combined_notes = '  |  '.join(_redact_paths(x) for x in (req.notes.strip(), req.config_notes.strip()) if x)
        story.append(Paragraph(xml_escape(combined_notes), st_body))

    # File Manifest
    if req.include_manifest and isinstance(req.provenance, dict) and req.provenance:
        _pv = req.provenance
        _pv_rows = [
            [TH('FAIR Provenance Field'), TH('Recorded Value')],
            [P('Schema', st_cell_b), P(str(_pv.get('schema') or 'dockforge.provenance/v2.0'))],
        ]
        if _pv.get('job_id'):
            _pv_rows.append([P('Engine Job ID', st_cell_b), P(str(_pv['job_id']))])
        if _pv.get('engine'):
            _pv_rows.append([P('Engine / Mode', st_cell_b), P(f"{_pv.get('engine')} ({_pv.get('run_mode') or 'dock'})")])
        if _pv.get('generated_utc'):
            _pv_rows.append([P('Generated (UTC)', st_cell_b), P(str(_pv['generated_utc']))])
        _outs = _pv.get('outputs') if isinstance(_pv.get('outputs'), dict) else {}
        if _outs.get('archive_sha256'):
            _pv_rows.append([P('Output Archive SHA-256', st_cell_b), P(str(_outs['archive_sha256']))])
        _sw = _pv.get('software_versions') if isinstance(_pv.get('software_versions'), dict) else {}
        if _sw:
            _sw_str = ' · '.join(f'{k}: {v}' for k, v in list(_sw.items())[:8] if v)
            if _sw_str:
                _pv_rows.append([P('Software Versions', st_cell_b), P(_sw_str)])
        story.append(next_sec('FAIR Provenance Manifest (v2.0)'))
        _pt = Table(_fill_blank_cells(_pv_rows), colWidths=[content_w * 0.30, content_w * 0.70], repeatRows=1)
        _pt.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
            ('GRID', (0, 0), (-1, -1), 0.5, c_border),
            ('PADDING', (0, 0), (-1, -1), 4.5),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(_pt)
        story.append(Spacer(1, 8))

    if req.include_manifest and req.files:
        story.append(next_sec('Project File Manifest'))
        f_hdr = [TH('Role'), TH('Filename'), TH('Recorded Size', right=True)]
        f_data = [f_hdr]
        for f in req.files[:50]:
            sz = f.get('size')
            sz_str = (f'{sz/1048576:.2f} MB' if sz >= 1048576 else (f'{sz/1024:.1f} KB' if sz >= 1024 else f'{int(sz):,} B')) if isinstance(sz, (int, float)) else '—'
            f_data.append([P(f.get('role', '—')), P(Path(str(f.get('name', '—'))).name), P(sz_str, st_cell_r)])
        t_f = Table(_fill_blank_cells(f_data), colWidths=[content_w * 0.20, content_w * 0.60, content_w * 0.20], repeatRows=1)
        t_f.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
            ('GRID', (0, 0), (-1, -1), 0.5, c_border),
            ('PADDING', (0, 0), (-1, -1), 4.5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(t_f)

    # Abbreviation Glossary
    if req.include_glossary:
        story.append(next_sec('Abbreviation Glossary'))
        g_rows = [
            [TH('Term'), TH('Recorded Meaning')],
            [P('Affinity (kcal/mol)', st_cell_b), P('Empirical binding energy estimate; more negative values indicate stronger predicted binding.')],
            [P('CNNscore / CNNaff', st_cell_b), P('GNINA convolutional neural network pose probability (0–1) and predicted affinity (pK).')],
            [P('LE', st_cell_b), P('Ligand efficiency (affinity normalized by heavy-atom count), where recorded.')],
            [P('Ref RMSD (Å)', st_cell_b), P('Root-mean-square deviation relative to a reference ligand pose, where recorded.')],
        ]
        if req.include_prolif and contacts:
            g_rows.append([P('ProLIF', st_cell_b), P('Protein–Ligand Interaction Fingerprint used to classify geometric contacts (H-bonds, hydrophobic, π-stacking).')])
        if req.include_atomdock and req.atomdock_explain:
            g_rows.append([P('AtomDockExplain (ΔE)', st_cell_b), P('Per-residue interaction energy decomposition (vdW, electrostatic, H-bond) in kcal/mol.')])
        if req.include_calibration and (req.redock_bench or req.enrichment_metrics):
            g_rows.append([P('ROC-AUC / EF1% / BEDROC', st_cell_b), P('Active/decoy enrichment metrics measuring overall ranking (ROC-AUC) and early hit recovery (EF1%, BEDROC).')])
        if req.include_consensus and req.consensus:
            g_rows.append([P('RRF Consensus', st_cell_b), P('Reciprocal Rank Fusion score combining rankings across multiple docking engines (e.g., GNINA and Vina).')])
        if req.include_screening and req.vsw_summary:
            g_rows.append([P('VSW (HTVS / SP / XP)', st_cell_b), P('Multi-tier Virtual Screening Workflow progressing from fast triage to high-precision docking.')])
        t_g = Table(_fill_blank_cells(g_rows), colWidths=[content_w * 0.24, content_w * 0.76], repeatRows=1)
        t_g.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
            ('GRID', (0, 0), (-1, -1), 0.5, c_border),
            ('PADDING', (0, 0), (-1, -1), 4.5),
        ]))
        story.append(t_g)


    # Structure Preparation & Protonation Audit Section
    if req.include_prep_audit and isinstance(req.prep_audit, dict):
        _pa = req.prep_audit
        _recs = [r for r in (_pa.get('receptors') or []) if isinstance(r, dict)]
        _ligs = [l for l in (_pa.get('ligands') or []) if isinstance(l, dict)]
        _hets = [h for h in (_pa.get('pocket_hetatms') or []) if isinstance(h, dict)]
        if _recs or _ligs or _hets:
            story.append(next_sec('Structure Preparation and Protonation Audit'))
            prep_rows = [['Structure', 'Role', 'Target pH', 'Method', 'Atom / H Delta', 'Key Structural Changes']]
            for r in _recs[:6]:
                st = r.get('stats') if isinstance(r.get('stats'), dict) else r
                ion = st.get('ionizable_summary') if isinstance(st.get('ionizable_summary'), dict) else {}
                ion_txt = f"HIS(HIP:{ion.get('HIP',0)}/HID:{ion.get('HID',0)}/HIE:{ion.get('HIE',0)})" if ion else ''
                prep_rows.append([
                    xml_escape(str(r.get('out_name') or r.get('name') or 'Receptor'))[:28],
                    'Receptor',
                    str(st.get('ph', 7.4)),
                    xml_escape(str(st.get('protonation_method', 'pdb2pqr'))),
                    f"H: {st.get('hydrogens_before', '?')} -> {st.get('hydrogens_after', '?')}",
                    xml_escape(f"Repaired {st.get('repaired_atoms', 0)} atoms; {ion_txt}".strip('; ')),
                ])
            for l in _ligs[:8]:
                st = l.get('stats') if isinstance(l.get('stats'), dict) else l
                fcs = st.get('formal_charges') or []
                fc_str = ', '.join(f'{int(c):+d}' for c in fcs[:5]) + ('...' if len(fcs) > 5 else '') if isinstance(fcs, list) and fcs else '0'
                prep_rows.append([
                    xml_escape(str(l.get('out_name') or l.get('name') or 'Ligand'))[:28],
                    'Ligand',
                    str(st.get('ph', 7.4)),
                    xml_escape(str(st.get('protonation_method', 'openbabel'))),
                    f"Heavy: {st.get('heavy_atoms', '?')}, H: {st.get('hydrogens', '?')}",
                    xml_escape(f"n={st.get('molecules_prepared', 1)}; Net Q: [{fc_str}]; Minimized: {st.get('minimized', 0)}"),
                ])
            if len(prep_rows) > 1:
                t_prep = Table(_fill_blank_cells(prep_rows), repeatRows=1)
                t_prep.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                    ('TEXTCOLOR', (0, 0), (-1, 0), c_hdr_fg),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, -1), 7.5),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                    ('GRID', (0, 0), (-1, -1), 0.4, c_border),
                    ('PADDING', (0, 0), (-1, -1), 4),
                ]))
                story.append(t_prep)
                story.append(Spacer(1, 6))

            if _hets:
                het_rows = [['HETATM ID', 'Class', 'Dist (Å)', 'B-Factor (Å²)', 'Action']]
                for h in _hets[:18]:
                    het_rows.append([
                        xml_escape(str(h.get('id', ''))),
                        xml_escape(str(h.get('category', '')) + (' ★' if h.get('conserved_water') else '')),
                        f"{float(h['min_dist']):.2f}" if h.get('min_dist') is not None else '-',
                        f"{float(h['mean_bfactor']):.1f}" if h.get('mean_bfactor') is not None else '-',
                        'Retained' if h.get('retained', h.get('default_keep')) else 'Stripped',
                    ])
                t_het = Table(_fill_blank_cells(het_rows), repeatRows=1)
                t_het.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                    ('TEXTCOLOR', (0, 0), (-1, 0), c_hdr_fg),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, -1), 7.5),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                    ('GRID', (0, 0), (-1, -1), 0.4, c_border),
                    ('PADDING', (0, 0), (-1, -1), 3.5),
                ]))
                story.append(t_het)
                story.append(Spacer(1, 6))

            for fig_key, cap in (
                ('prep_propka_pka_shifts.png', 'PROPKA microenvironment pKa shifts relative to intrinsic model pKa and target pH.'),
                ('prep_pocket_hetatms_map.png', 'Binding-site cofactor, metal, and water map (distance vs. crystallographic B-factor).'),
                ('prep_ligand_charge_dist.png', 'Formal net charge-state distribution of prepared ligands at target pH.'),
            ):
                if fig_key in figures and figures[fig_key]:
                    story.append(_rl_image_fit(figures[fig_key], max_w_mm=min(164, content_w_mm), max_h_mm=84))
                    if req.show_captions:
                        story.append(Paragraph(f'<i>{xml_escape(cap)}</i>', ParagraphStyle('PrepCap', fontName='Helvetica-Oblique', fontSize=7.5, textColor=c_muted, spaceAfter=6)))

    # Phase 3 Analytical Validation Summary (PoseBusters Batch, VS Enrichment, Ensemble QC)
    _, _, _p3_pdf_summary = _build_phase3_bundle_artifacts(req)
    if _p3_pdf_summary:
        def _p3_pct(val: Any, already_pct: bool = False) -> str:
            if val is None or isinstance(val, bool):
                return 'NA'
            try:
                f = float(val)
            except (TypeError, ValueError):
                return 'NA'
            if not math.isfinite(f):
                return 'NA'
            return f'{f:.1f}%' if already_pct else f'{f * 100.0:.1f}%'

        def _p3_num(val: Any, digits: int = 3) -> str:
            if val is None or isinstance(val, bool):
                return 'NA'
            try:
                f = float(val)
            except (TypeError, ValueError):
                return 'NA'
            return f'{f:.{digits}f}' if math.isfinite(f) else 'NA'

        story.append(next_sec('Phase 3 Analytical Validation Summary'))
        p3_rows = [['Module', 'Metric', 'Value', 'Context / Notes']]

        pb = _p3_pdf_summary.get('posebusters_batch')
        if isinstance(pb, dict):
            p3_rows.append([
                'PoseBusters Batch',
                'Overall Pass Rate',
                _p3_pct(pb.get('pb_pass_rate')),
                f"{pb.get('pb_pass_count', 0)}/{pb.get('pb_evaluated_count', 0)} evaluated ({pb.get('total_poses', 0)} poses)",
            ])
            if pb.get('top1_rmsd_success_rate') is not None or pb.get('top3_rmsd_success_rate') is not None:
                p3_rows.append([
                    'PoseBusters Batch',
                    f'Top-1 / Top-3 RMSD (<= {req.posebusters_rmsd_cutoff_a:.1f} A)',
                    f"{_p3_pct(pb.get('top1_rmsd_success_rate'))} / {_p3_pct(pb.get('top3_rmsd_success_rate'))}",
                    f"n={pb.get('rmsd_evaluated_count', 0)} poses with reference RMSD",
                ])
            if pb.get('affinity_cnn_pearson_r') is not None or pb.get('affinity_rmsd_spearman_rho') is not None:
                p3_rows.append([
                    'PoseBusters Batch',
                    'Affinity-CNN r / Affinity-RMSD rho',
                    f"{_p3_num(pb.get('affinity_cnn_pearson_r'), 2)} / {_p3_num(pb.get('affinity_rmsd_spearman_rho'), 2)}",
                    f"Affinity-CNN pairs={pb.get('affinity_cnn_pairs', 0)}",
                ])

        enr = _p3_pdf_summary.get('enrichment')
        if isinstance(enr, dict):
            bed = enr.get('bedroc') or {}
            efs = enr.get('enrichment_factors') or {}
            p3_rows.append([
                'VS Enrichment',
                'ROC-AUC (tie-aware)',
                _p3_num(enr.get('roc_auc'), 3),
                f"n={enr.get('n_total', 0)} ({enr.get('n_actives', 0)} actives, {enr.get('n_decoys', 0)} decoys)",
            ])
            p3_rows.append([
                'VS Enrichment',
                'BEDROC(20) / BEDROC(80.5)',
                f"{_p3_num(bed.get('bedroc_20'), 3)} / {_p3_num(bed.get('bedroc_80.5'), 3)}",
                'Truchon & Bayly (2007) early recognition',
            ])
            ef1 = (efs.get('ef_1pct') or {}).get('ef')
            ef5 = (efs.get('ef_5pct') or {}).get('ef')
            ef10 = (efs.get('ef_10pct') or {}).get('ef')
            p3_rows.append([
                'VS Enrichment',
                'EF1% / EF5% / EF10%',
                f"{_p3_num(ef1, 2)} / {_p3_num(ef5, 2)} / {_p3_num(ef10, 2)}",
                'Early enrichment factors vs. random baseline',
            ])

        ens = _p3_pdf_summary.get('ensemble_qc')
        if isinstance(ens, dict):
            clash = ens.get('clash_summary') or {}
            wat = ens.get('water_summary') or {}
            p3_rows.append([
                'Ensemble QC',
                'Clash-Free Rate',
                _p3_pct(clash.get('clash_free_pct'), already_pct=True),
                f"{clash.get('clash_free_count', 0)}/{clash.get('evaluated', 0)} members ({ens.get('n_receptors', 0)} receptors, {ens.get('n_ligands', 0)} ligands)",
            ])
            if ens.get('pose_rmsd_within_cutoff_pct') is not None:
                p3_rows.append([
                    'Ensemble QC',
                    f"Pose RMSD <= {ens.get('rmsd_cutoff_a', 2.0):.1f} A",
                    _p3_pct(ens.get('pose_rmsd_within_cutoff_pct'), already_pct=True),
                    f"Mean affinity: {_p3_num((ens.get('affinity_stats') or {}).get('mean'), 2)} kcal/mol",
                ])
            p3_rows.append([
                'Ensemble QC',
                'Conserved Waters',
                f"{wat.get('conserved_count', 0)} / {wat.get('total_clusters', 0)}",
                f"Cutoff {wat.get('distance_cutoff_a', 1.5)} A, >= {wat.get('min_conservation_pct', 50.0)}% across {wat.get('receptors_with_waters', 0)} receptors",
            ])

        if len(p3_rows) > 1:
            t_p3 = Table(
                _fill_blank_cells(p3_rows),
                colWidths=[content_w * 0.21, content_w * 0.28, content_w * 0.19, content_w * 0.32],
                repeatRows=1,
            )
            t_p3.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('TEXTCOLOR', (0, 0), (-1, 0), c_hdr_fg),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 7.5),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.4, c_border),
                ('PADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(t_p3)
            story.append(Spacer(1, 6))

        lig_cons = (ens or {}).get('ligand_consensus') if isinstance(ens, dict) else None
        if isinstance(lig_cons, list) and lig_cons:
            cons_rows = [['Ligand', 'Receptors', 'Best Receptor', 'Best Aff. (kcal/mol)', 'Mean RMSD (A)', 'Consensus']]
            for lc in lig_cons[:15]:
                cons_rows.append([
                    xml_escape(str(lc.get('ligand_id', ''))[:24]),
                    str(lc.get('receptor_count', 0)),
                    xml_escape(str(lc.get('best_receptor') or 'NA')[:20]),
                    _p3_num(lc.get('best_affinity_kcal_mol'), 2),
                    _p3_num(lc.get('mean_rmsd_a'), 2),
                    xml_escape(str(lc.get('consensus_status') or 'NA')),
                ])
            t_cons = Table(
                _fill_blank_cells(cons_rows),
                colWidths=[content_w * 0.20, content_w * 0.12, content_w * 0.18, content_w * 0.18, content_w * 0.15, content_w * 0.17],
                repeatRows=1,
            )
            t_cons.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('TEXTCOLOR', (0, 0), (-1, 0), c_hdr_fg),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 7.5),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.4, c_border),
                ('PADDING', (0, 0), (-1, -1), 3.5),
            ]))
            story.append(t_cons)
            story.append(Spacer(1, 6))

    # Auto-Generated Methods & Reproducibility Paragraph
    if req.include_methods:
        _meth_text = _build_methods_paragraph(req, rows)
        meth_box = Table(
            [[Paragraph(f'<b>Manuscript-Ready Methods Summary:</b><br/>{xml_escape(_meth_text)}',
                        ParagraphStyle('MethTxt', fontName='Helvetica', fontSize=8.0, leading=11.0, textColor=c_graphite))]],
            colWidths=[content_w],
        )
        meth_box.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
            ('BOX', (0, 0), (-1, -1), 0.6, c_border),
            ('LINEBEFORE', (0, 0), (0, -1), 3.0, c_secondary),
            ('PADDING', (0, 0), (-1, -1), 7),
        ]))
        story.append(KeepTogether([next_sec('Reproducibility and Methods Summary'), meth_box]))
        story.append(Spacer(1, 6))

    # ADMET & Physicochemical Profiling (3-panel Radar/BOILED-Egg/Cohort + Table)
    def _decode_png_b64(val: Any) -> bytes | None:
        if not val or not isinstance(val, str):
            return None
        raw_s = val.split(',', 1)[1] if ',' in val else val
        try:
            b = base64.b64decode(raw_s)
            return b if len(b) > 16 else None
        except Exception:
            return None

    if req.include_admet and (req.admet_summary or req.admet_rows or req.admet_figure_b64):
        story.append(next_sec('ADMET and Physicochemical Profiling'))
        if isinstance(req.admet_summary, dict) and req.admet_summary:
            sm = req.admet_summary
            kpi_rows = [
                ['Profiled Compounds', 'High HIA (GI)', 'BBB-Permeant', 'Ro5 + PAINS Clean', 'Molecule Scope'],
                [
                    str(sm.get('n_profiled', len(req.admet_rows))),
                    str(sm.get('n_hia_high', 'NA')),
                    str(sm.get('n_bbb', 'NA')),
                    str(sm.get('n_ro5_pains_clean', 'NA')),
                    str(req.molecule_scope or 'all'),
                ],
            ]
            t_kpi = Table(_fill_blank_cells(kpi_rows), repeatRows=1)
            t_kpi.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('TEXTCOLOR', (0, 0), (-1, 0), c_hdr_fg),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 7.8),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 0.4, c_border),
                ('PADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(t_kpi)
            story.append(Spacer(1, 6))

        admet_png = _decode_png_b64(req.admet_figure_b64)
        if admet_png:
            story.append(_rl_image_fit(admet_png, max_w_mm=min(168, content_w_mm), max_h_mm=88))
            if req.show_captions:
                story.append(Paragraph(
                    '<i>ADMET 3-panel summary: physicochemical radar, Daina &amp; Zoete BOILED-Egg (HIA/BBB), and cohort filter pass rates.</i>',
                    ParagraphStyle('AdmetCap', fontName='Helvetica-Oblique', fontSize=7.5, textColor=c_muted, spaceAfter=6),
                ))

        if req.admet_rows:
            ad_tbl = [['Ligand', 'MW', 'cLogP', 'TPSA', 'QED', 'HIA', 'BBB', 'PAINS']]
            for r in req.admet_rows[:20]:
                if not isinstance(r, dict):
                    continue
                ad_tbl.append([
                    str(r.get('Ligand') or r.get('ligand') or r.get('name') or 'NA')[:26],
                    str(r.get('MW') or r.get('mw') or 'NA'),
                    str(r.get('cLogP') or r.get('clogp') or r.get('LogP') or 'NA'),
                    str(r.get('TPSA') or r.get('tpsa') or 'NA'),
                    str(r.get('QED') or r.get('qed') or 'NA'),
                    str(r.get('HIA') or r.get('hia') or 'NA'),
                    str(r.get('BBB') or r.get('bbb') or 'NA'),
                    str(r.get('PAINS') or r.get('pains') or '0'),
                ])
            if len(ad_tbl) > 1:
                t_ad = Table(_fill_blank_cells(ad_tbl), repeatRows=1)
                t_ad.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                    ('TEXTCOLOR', (0, 0), (-1, 0), c_hdr_fg),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, -1), 7.2),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                    ('GRID', (0, 0), (-1, -1), 0.4, c_border),
                    ('PADDING', (0, 0), (-1, -1), 3.2),
                ]))
                story.append(t_ad)
                story.append(Spacer(1, 6))

    # Key-Residue Contact Tagging Summary (RDKit contact tagging)
    if req.include_key_contacts and isinstance(req.key_contacts_summary, dict) and req.key_contacts_summary:
        kc = req.key_contacts_summary
        res_counts = kc.get('residue_counts') or {}
        if res_counts or kc.get('tagged_poses'):
            story.append(next_sec('Key-Residue Contact Tagging Summary'))
            kc_rows = [['Key Residue', 'Contacted Poses', 'Hit Rate', 'Cutoff / Notes']]
            total_p = int(kc.get('total_poses') or len(req.rows) or 0)
            cutoff = kc.get('cutoff_a')
            cutoff_txt = f'<= {cutoff} A' if cutoff is not None else 'RDKit heavy-atom contact'
            if isinstance(res_counts, dict) and res_counts:
                for res_id, cnt in sorted(res_counts.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))[:25]:
                    pct_s = f'{(100.0 * int(cnt) / total_p):.1f}%' if total_p > 0 else 'NA'
                    kc_rows.append([str(res_id), str(cnt), pct_s, cutoff_txt])
            else:
                kc_rows.append(['Tagged Poses', str(kc.get('tagged_poses', 0)), 'NA', cutoff_txt])
            t_kc = Table(_fill_blank_cells(kc_rows), repeatRows=1)
            t_kc.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), c_hdr_bg),
                ('TEXTCOLOR', (0, 0), (-1, 0), c_hdr_fg),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 7.5),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, c_alt]),
                ('GRID', (0, 0), (-1, -1), 0.4, c_border),
                ('PADDING', (0, 0), (-1, -1), 3.5),
            ]))
            story.append(t_kc)
            story.append(Spacer(1, 6))

    # 600-DPI Okabe-Ito Publication Analytics Figures
    if req.include_plots and req.publication_figures:
        embedded_pub = []
        for idx_f, fig in enumerate(req.publication_figures[:8], start=1):
            if not isinstance(fig, dict):
                continue
            png_b = _decode_png_b64(fig.get('png_b64'))
            if not png_b:
                continue
            cap_txt = str(fig.get('caption') or fig.get('name') or f'Publication Figure {idx_f}')
            embedded_pub.append((png_b, cap_txt))
        if embedded_pub:
            story.append(next_sec(f'Publication Analytics Figures (600 DPI · Scope: {req.molecule_scope})'))
            for png_b, cap_txt in embedded_pub:
                story.append(_rl_image_fit(png_b, max_w_mm=min(168, content_w_mm), max_h_mm=94))
                if req.show_captions:
                    story.append(Paragraph(
                        f'<i>{xml_escape(cap_txt)}</i>',
                        ParagraphStyle('PubFigCap', fontName='Helvetica-Oblique', fontSize=7.5, textColor=c_muted, spaceAfter=6),
                    ))

    # Mandatory Validation & Limitations Section (cannot be disabled)
    lim_box = Table(
        [[Paragraph(
            f'<b>Validation Status:</b> Not independently established.<br/>'
            f'{xml_escape(DEFAULT_LIMITATIONS_NOTICE)}<br/>'
            f'Recorded scores, interaction diagrams, and configuration entries reflect stored project files as supplied '
            f'and do not constitute experimental confirmation or publication-readiness certification.',
            st_notice,
        )]],
        colWidths=[content_w],
    )
    lim_box.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), c_tint),
        ('BOX', (0, 0), (-1, -1), 0.8, c_primary),
        ('LINEBEFORE', (0, 0), (0, -1), 3.0, c_primary),
        ('PADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(KeepTogether([next_sec('Validation and Limitations'), lim_box]))

    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(*args, chrome_ctx=chrome_ctx, **kwargs),
    )
    return buf.getvalue()


def _rows_to_csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Rank', 'Ligand', 'Pose', 'Affinity_kcal_mol', 'CNNscore', 'CNNaffinity', 'LE', 'Ref_RMSD_A', 'Engine'])
    for r in rows:
        w.writerow([
            r['rank'], r['ligand'], r['pose'],
            '' if r['affinity'] is None else r['affinity'],
            '' if r['cnn_score'] is None else r['cnn_score'],
            '' if r['cnn_affinity'] is None else r['cnn_affinity'],
            '' if r['le'] is None else r['le'],
            '' if r['rmsd'] is None else r['rmsd'],
            r['engine'],
        ])
    return buf.getvalue().encode('utf-8')


def _contacts_to_csv_bytes(contacts: list[dict[str, str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Residue', 'Interaction', 'Distance_A', 'Pose'])
    for c in contacts:
        w.writerow([c['residue'], c['interaction'], c['distance'], c['pose']])
    return buf.getvalue().encode('utf-8')


def _build_phase3_bundle_artifacts(
    req: ReportRequest,
) -> tuple[dict[str, bytes], dict[str, bytes], dict[str, Any]]:
    """Build Phase 3 CSV tables, vector SVG plots, and JSON summary for ZIP bundles.

    Kept strictly separate from ReportLab raster `figures` (PNG bytes) so PDF
    generation never attempts to decode SVG markup with PIL.
    """
    tables: dict[str, bytes] = {}
    svgs: dict[str, bytes] = {}
    summary: dict[str, Any] = {}

    if not req.include_phase3_analytics:
        return tables, svgs, summary

    # 1. Phase 3.7: Per-Pose PoseBusters Batch CSV & Score Plots
    pb_poses = list(req.posebusters_batch_poses) if req.posebusters_batch_poses else []
    if not pb_poses and req.rows:
        has_pb = any(
            isinstance(r, dict)
            and (
                isinstance(r.get("posebusters"), dict)
                or isinstance(r.get("checks"), dict)
                or any(k in r for k in POSEBUSTERS_CHECKS)
            )
            for r in req.rows
        )
        if has_pb:
            pb_poses = [r for r in req.rows if isinstance(r, dict)]

    if pb_poses:
        pb_rows = normalize_pose_rows(pb_poses)
        pb_metrics = compute_batch_metrics(pb_rows, rmsd_cutoff_a=req.posebusters_rmsd_cutoff_a)
        tables["tables/posebusters_batch.csv"] = render_posebusters_batch_csv(pb_poses).encode("utf-8")
        svgs["Fig9a_PoseBusters_Affinity_vs_CNN.svg"] = build_affinity_vs_cnn_svg(pb_poses).encode("utf-8")
        svgs["Fig9b_PoseBusters_Affinity_vs_RMSD.svg"] = build_affinity_vs_rmsd_svg(
            pb_poses, cutoff_a=req.posebusters_rmsd_cutoff_a
        ).encode("utf-8")
        summary["posebusters_batch"] = pb_metrics

    # 2. Phase 3.11: Virtual Screening Enrichment (ROC-AUC, BEDROC, EF)
    if req.enrichment_records:
        enr_summary = evaluate_virtual_screening(
            req.enrichment_records,
            lower_is_better=req.enrichment_lower_is_better,
        )
        tables["tables/enrichment_summary.csv"] = render_enrichment_summary_csv(enr_summary).encode("utf-8")
        svgs["Fig10_VS_Enrichment_ROC.svg"] = build_roc_svg(enr_summary).encode("utf-8")
        summary["enrichment"] = {
            k: v for k, v in enr_summary.items() if k != "roc_curve"
        }

    # 3. Phase 3.9: Ensemble / Cross-Docking QC & Conserved Waters
    if req.ensemble_members:
        ens_summary = evaluate_ensemble_qc(
            req.ensemble_members,
            rmsd_cutoff_a=req.ensemble_rmsd_cutoff_a,
            water_distance_cutoff_a=req.ensemble_water_cutoff_a,
            min_water_conservation_pct=req.ensemble_water_min_pct,
        )
        tables["tables/ensemble_qc.csv"] = render_ensemble_qc_csv(ens_summary).encode("utf-8")
        tables["tables/conserved_waters.csv"] = render_conserved_waters_csv(ens_summary).encode("utf-8")
        svgs["Fig11_Ensemble_QC.svg"] = build_ensemble_qc_svg(ens_summary).encode("utf-8")
        summary["ensemble_qc"] = {
            k: v for k, v in ens_summary.items() if k not in {"members", "conserved_waters"}
        }

    return tables, svgs, summary


@router.post('/report/generate', response_class=Response)
def generate_report(req: ReportRequest, request: Request):
    if not request.headers.get('x-studio-request'):
        raise HTTPException(403, 'Missing required X-Studio-Request header')
    user = get_current_user()
    if is_auth_enabled() and user is None:
        raise HTTPException(401, 'Authentication required')

    if user is not None:
        user_display = user.display_name if req.hide_internal_ids else f'{user.display_name} (@{user.user_id})'
    else:
        user_display = 'Local Workspace'

    report_id = f"DF-RPT-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d')}-{secrets.token_hex(2).upper()}"
    theme = REPORT_THEMES.get(req.theme, REPORT_THEMES['dockforge_amber'])
    rows = _normalize_rows(req.rows)
    contacts = _extract_prolif_contacts(req.prolif) if req.include_prolif else []

    figures: dict[str, bytes] = {}
    if req.include_3d and req.snapshot_3d_b64:
        img3d = _decode_png_b64(req.snapshot_3d_b64, auto_trim=True)
        if img3d:
            figures['Fig1_3D_Binding_Mode.png'] = img3d
    if req.include_2d and req.figure_2d_b64:
        img2d = _decode_png_b64(req.figure_2d_b64, auto_trim=False)
        if img2d:
            figures['Fig2_2D_Diagram.png'] = img2d
    if req.include_superimpose:
        pymol_img = _render_pymol_superimpose(req) if req.use_pymol_superimpose else None
        if pymol_img:
            figures['Fig1b_PyMOL_Superimpose.png'] = pymol_img
        elif req.superimpose_3d_b64:
            img_sup = _decode_png_b64(req.superimpose_3d_b64, auto_trim=True)
            if img_sup:
                figures['Fig1b_3D_Superimpose.png'] = img_sup
    if req.include_pandamap:
        pm_loaded = 0
        if req.pandamap_figures:
            for idx, item in enumerate(req.pandamap_figures[:12], start=1):
                if not isinstance(item, dict):
                    continue
                raw_b64 = item.get('data_base64') or item.get('dataUri') or item.get('image_base64')
                img_pm = _decode_png_b64(raw_b64, auto_trim=False) if isinstance(raw_b64, str) else None
                if img_pm:
                    safe_diag = re.sub(r'[^A-Za-z0-9_-]+', '_', str(item.get('diagram') or f'fig{idx}')).strip('_') or f'fig{idx}'
                    figures[f'Fig2b_PandaMap_{idx:02d}_{safe_diag}.png'] = img_pm
                    pm_loaded += 1
        if pm_loaded == 0 and req.pandamap_b64:
            img_pm = _decode_png_b64(req.pandamap_b64, auto_trim=False)
            if img_pm:
                figures['Fig2b_PandaMap_Diagram.png'] = img_pm
    if req.include_plots:
        p1 = _make_pose_profile_plot(rows, theme['primary'], theme['secondary'])
        if p1:
            figures['Fig3_Pose_Profile.png'] = p1
        p2 = _make_score_landscape_plot(rows, theme['primary'], theme['secondary'])
        if p2:
            figures['Fig4_Score_Landscape.png'] = p2
    if req.include_prolif and contacts:
        p3 = _make_prolif_chart(contacts, theme['secondary'])
        if p3:
            figures['Fig5_ProLIF_Interactions.png'] = p3
    if req.include_atomdock and req.include_plots and req.atomdock_explain:
        p6 = _make_atomdock_chart(req.atomdock_explain, theme['primary'], theme['secondary'])
        if p6:
            figures['Fig6_AtomDock_Explain.png'] = p6
    if req.include_calibration and req.include_plots and req.redock_bench:
        p7 = _make_redock_rmsd_chart(req.redock_bench, theme['primary'], theme['secondary'])
        if p7:
            figures['Fig7_Calibration_RMSD.png'] = p7
    if req.include_calibration and req.enrichment_plot_b64:
        img_enr = _decode_png_b64(req.enrichment_plot_b64, auto_trim=False)
        if img_enr:
            figures['Fig8_Enrichment_Curve.png'] = img_enr

    slug = _safe_slug(req.project_name)
    headers_base = {
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'X-DockForge-Report-Id': report_id,
    }

    if req.format == 'pdf':
        pdf_bytes = _build_pdf(req, user_display, rows, contacts, figures, report_id)
        return Response(
            pdf_bytes,
            media_type='application/pdf',
            headers={**headers_base, 'Content-Disposition': f'attachment; filename="{slug}_DockForge_Report.pdf"'},
        )

    _attach_prep_figures(req, figures)
    p3_tables, p3_svgs, p3_summary = _build_phase3_bundle_artifacts(req)
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, fbytes in figures.items():
            zf.writestr(f'figures/{fname}', fbytes)
        for fname, svg_bytes in p3_svgs.items():
            zf.writestr(f'figures/{fname}', svg_bytes)
        if req.format == 'bundle_zip':
            pdf_bytes = _build_pdf(req, user_display, rows, contacts, figures, report_id)
            zf.writestr(f'{slug}_DockForge_Report.pdf', pdf_bytes)
            for csv_path, csv_bytes in _prep_audit_csv_bundles(req.prep_audit).items():
                zf.writestr(csv_path, csv_bytes)
            for csv_path, csv_bytes in p3_tables.items():
                zf.writestr(csv_path, csv_bytes)
            if p3_summary:
                zf.writestr('tables/phase3_analytics_summary.json', json.dumps(p3_summary, indent=2).encode('utf-8'))
            if req.include_methods:
                zf.writestr('methods_reproducibility.txt', _build_methods_paragraph(req, rows) + '\n')
            if isinstance(req.provenance, dict) and req.provenance:
                zf.writestr(f'{slug}_provenance.json', json.dumps(req.provenance, indent=2) + '\n')
            if rows:
                zf.writestr('tables/pose_scores.csv', _rows_to_csv_bytes(rows))
            if contacts:
                zf.writestr('tables/prolif_interactions.csv', _contacts_to_csv_bytes(contacts))
            if req.include_atomdock and isinstance(req.atomdock_explain, dict) and req.atomdock_explain.get('by_residue'):
                abuf = io.StringIO()
                aw = csv.writer(abuf)
                aw.writerow(['Residue', 'Total_dE', 'vdW', 'Electrostatic', 'HBond_Other'])
                for item in req.atomdock_explain['by_residue']:
                    if isinstance(item, dict):
                        aw.writerow([item.get('residue', ''), item.get('total_energy', item.get('energy', '')), item.get('vdw', ''), item.get('electrostatic', item.get('elec', '')), item.get('hbond', item.get('other', ''))])
                zf.writestr('tables/atomdock_explain.csv', abuf.getvalue().encode('utf-8'))
            if req.include_calibration and isinstance(req.redock_bench, dict) and req.redock_bench.get('poses'):
                rbuf = io.StringIO()
                rw = csv.writer(rbuf)
                rw.writerow(['Rank', 'Label', 'RMSD_A'])
                for item in req.redock_bench['poses']:
                    if isinstance(item, dict):
                        rw.writerow([item.get('rank', ''), item.get('label', ''), item.get('rmsd_angstrom', item.get('rmsd', ''))])
                zf.writestr('tables/redock_calibration.csv', rbuf.getvalue().encode('utf-8'))
            zf.writestr(
                'tables/run_config.json',
                json.dumps({
                    'report_id': report_id,
                    'report_schema_version': REPORT_SCHEMA_VERSION,
                    'project_name': req.project_name,
                    'project_id': '' if req.hide_internal_ids else req.project_id,
                    'mode': req.mode,
                    'rank_metric': req.rank_metric,
                    'researcher': user_display if req.include_researcher_name else None,
                    'config': req.config,
                    'notes': _redact_paths(req.notes) if req.include_notes else '',
                }, indent=2).encode('utf-8'),
            )
    suffix = 'Figures_500DPI.zip' if req.format == 'images_zip' else 'Complete_Report_Bundle.zip'
    return Response(
        zbuf.getvalue(),
        media_type='application/zip',
        headers={**headers_base, 'Content-Disposition': f'attachment; filename="{slug}_{suffix}"'},
    )


# ==============================================================================
# One-Click Publication Bundle (.zip)
# ==============================================================================
@router.post('/report/bundle', response_class=Response)
async def generate_publication_bundle(request: Request):
    import base64 as _b64
    import io as _io
    import json as _json
    import re as _re
    import zipfile as _zf
    from datetime import datetime as _dt, timezone as _tz

    from fastapi import HTTPException as _HTTPException
    max_bytes = 60 * 1024 * 1024  # 60 MB cap for 600-DPI PNGs + SDFs + PDF
    cl = request.headers.get('content-length')
    if cl is not None:
        try:
            if int(cl) > max_bytes:
                raise _HTTPException(status_code=413, detail='Publication bundle payload exceeds 60 MB limit.')
        except ValueError as exc:
            raise _HTTPException(status_code=400, detail='Invalid Content-Length header.') from exc
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > max_bytes:
            raise _HTTPException(status_code=413, detail='Publication bundle payload exceeds 60 MB limit.')
    try:
        body = _json.loads(chunks.decode('utf-8')) if chunks else {}
    except (UnicodeDecodeError, _json.JSONDecodeError) as exc:
        raise _HTTPException(status_code=400, detail='Invalid JSON payload.') from exc
    if not isinstance(body, dict):
        raise _HTTPException(status_code=422, detail='Publication bundle payload must be a JSON object.')
    raw_name = str(body.get('project_name') or 'DockForge_Project').strip()
    safe_base = _re.sub(r'[^A-Za-z0-9._-]+', '_', raw_name).strip('._') or 'DockForge_Project'
    root = f'{safe_base}_publication_bundle'

    buf = _io.BytesIO()
    with _zf.ZipFile(buf, 'w', compression=_zf.ZIP_DEFLATED, compresslevel=6) as zf:
        methods_md = str(body.get('methods_md') or '').strip()
        if methods_md:
            zf.writestr(f'{root}/README_METHODS.md', methods_md + '\n')

        proto = body.get('protocol_json')
        if isinstance(proto, dict):
            proto = {**proto, 'exported_utc': _dt.now(_tz.utc).isoformat()}
            zf.writestr(f'{root}/protocol_summary.json', _json.dumps(proto, indent=2))

        res_csv = str(body.get('results_csv') or '')
        if res_csv.strip():
            zf.writestr(f'{root}/tables/docking_results.csv', res_csv)

        admet_csv = str(body.get('admet_csv') or '')
        if admet_csv.strip():
            zf.writestr(f'{root}/tables/admet_profile.csv', admet_csv)

        top_sdf = str(body.get('top_hits_sdf') or '')
        if top_sdf.strip():
            zf.writestr(f'{root}/structures/top10_hits.sdf', top_sdf)

        for fig in (body.get('figures') or []):
            if not isinstance(fig, dict):
                continue
            fname = _re.sub(r'[^A-Za-z0-9._-]+', '_', str(fig.get('name') or 'figure')).strip('._')
            if not fname:
                continue
            svg_txt = str(fig.get('svg') or '')
            if svg_txt.strip():
                zf.writestr(f'{root}/figures/{fname}.svg', svg_txt)
            png_b64 = str(fig.get('png_b64') or '')
            if png_b64:
                if ',' in png_b64:
                    png_b64 = png_b64.split(',', 1)[1]
                try:
                    zf.writestr(f'{root}/figures/{fname}_600dpi.png', _b64.b64decode(png_b64))
                except Exception:
                    pass

        pdf_b64 = str(body.get('report_pdf_b64') or '').strip()
        if pdf_b64:
            if ',' in pdf_b64:
                pdf_b64 = pdf_b64.split(',', 1)[1]
            try:
                pdf_bytes = _b64.b64decode(pdf_b64)
                if pdf_bytes.startswith(b'%PDF'):
                    zf.writestr(f'{root}/report.pdf', pdf_bytes)
            except Exception:
                pass

    zip_bytes = buf.getvalue()
    return Response(
        content=zip_bytes,
        media_type='application/zip',
        headers={
            'Content-Disposition': f'attachment; filename="{safe_base}_publication_bundle.zip"',
            'Cache-Control': 'no-store',
        },
    )
