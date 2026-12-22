"""Maestro-style DockForge Docking Report generator (PDF, 500 DPI Figures ZIP, Complete Bundle ZIP)."""
from __future__ import annotations

import base64
import csv
import datetime as dt
import io
import json
import re
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image, UnidentifiedImageError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.auth import get_current_user, is_auth_enabled
from backend.config import APP_VERSION

router = APIRouter(tags=['Docking reports'])

MAX_IMAGE_B64_CHARS = 12_000_000
MAX_ROWS = 2000
MAX_PDF_ROWS = 60
PLOT_DPI = 500

# DockForge palette
C_SLATE = colors.HexColor('#1F2933')
C_TEAL = colors.HexColor('#2A8B7F')
C_TEAL_LIGHT = colors.HexColor('#EAF4F2')
C_AMBER = colors.HexColor('#B57229')
C_ZEBRA = colors.HexColor('#F6F8FA')
C_BORDER = colors.HexColor('#D5DEE6')
C_MUTED = colors.HexColor('#5A6875')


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
    include_3d: bool = True
    include_2d: bool = True
    include_plots: bool = True
    include_prolif: bool = True
    include_manifest: bool = True


def _safe_slug(name: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', (name or 'dockforge_report').strip()).strip('._-')
    return (cleaned or 'dockforge_report')[:64]


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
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


def _decode_png_b64(data_url_or_b64: str | None) -> bytes | None:
    if not data_url_or_b64:
        return None
    raw_str = data_url_or_b64.strip()
    if len(raw_str) > MAX_IMAGE_B64_CHARS:
        raise HTTPException(413, 'Uploaded figure exceeds maximum allowed size')
    if ',' in raw_str and raw_str.lower().startswith('data:image/'):
        raw_str = raw_str.split(',', 1)[1]
    try:
        raw = base64.b64decode(raw_str, validate=True)
    except Exception:
        raise HTTPException(400, 'Invalid base64 image payload') from None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            if im.width > 6000 or im.height > 6000:
                im.thumbnail((3000, 3000))
            out = io.BytesIO()
            im.convert('RGBA' if im.mode in ('RGBA', 'LA') else 'RGB').save(out, format='PNG', optimize=True)
            return out.getvalue()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(400, 'Uploaded image could not be decoded') from None


def _normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    norm = []
    for idx, r in enumerate(rows[:MAX_ROWS], 1):
        if not isinstance(r, dict):
            continue
        pose = _pick_key(r, ('Pose', 'pose', 'Mode', 'mode', 'Rank', 'rank', 'Record', 'record')) or idx
        lig = _pick_key(r, ('Ligand', 'ligand', 'Name', 'name', 'Compound', 'compound', 'File', 'file')) or f'Pose {idx}'
        aff = _to_float(_pick_key(r, ('Energy', 'Affinity', 'Affinity (kcal/mol)', 'Vina', 'minimizedAffinity', 'affinity')))
        cnn_s = _to_float(_pick_key(r, ('CNNscore', 'cnn_score', 'cnnscore')))
        cnn_a = _to_float(_pick_key(r, ('CNNaffinity', 'cnn_affinity', 'cnnaffinity')))
        le = _to_float(_pick_key(r, ('LE', 'LE (kcal/mol/HA)', 'ligand_efficiency')))
        rmsd = _to_float(_pick_key(r, ('Ref RMSD', 'Ref_RMSD', 'RMSD', 'rmsd', 'ref_rmsd')))
        eng = _pick_key(r, ('Engine', 'engine')) or ''
        norm.append({
            'rank': idx,
            'pose': str(pose),
            'ligand': str(lig),
            'affinity': aff,
            'cnn_score': cnn_s,
            'cnn_affinity': cnn_a,
            'le': le,
            'rmsd': rmsd,
            'engine': str(eng),
            'raw': r,
        })
    return norm


def _extract_prolif_contacts(prolif: dict[str, Any] | None) -> list[dict[str, str]]:
    if not isinstance(prolif, dict):
        return []
    contacts: list[dict[str, str]] = []
    raw_list = prolif.get('interactions') or prolif.get('contacts') or prolif.get('rows') or []
    if isinstance(raw_list, list):
        for item in raw_list[:500]:
            if not isinstance(item, dict):
                continue
            res = str(item.get('residue') or item.get('resname') or item.get('protein_residue') or '').strip()
            itype = str(item.get('interaction') or item.get('type') or item.get('kind') or '').strip()
            dist = _to_float(item.get('distance') or item.get('dist') or item.get('distance_a'))
            pose = str(item.get('pose') or item.get('frame') or '1')
            if res or itype:
                contacts.append({
                    'residue': res or '—',
                    'interaction': itype or '—',
                    'distance': f'{dist:.2f}' if dist is not None else '—',
                    'pose': pose,
                })
    return contacts


def _style_ax(ax) -> None:
    ax.grid(False)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('#4A5568')
    ax.spines['bottom'].set_color('#4A5568')
    ax.tick_params(colors='#1F2933', labelsize=9)


def _make_pose_profile_plot(rows: list[dict[str, Any]]) -> bytes | None:
    top = rows[:20]
    affs = [(i + 1, r['affinity']) for i, r in enumerate(top) if r['affinity'] is not None]
    cnns = [(i + 1, r['cnn_score']) for i, r in enumerate(top) if r['cnn_score'] is not None]
    if not affs and not cnns:
        return None

    fig, ax1 = plt.subplots(figsize=(6.8, 3.4), dpi=PLOT_DPI)
    fig.patch.set_facecolor('white')
    ax1.set_facecolor('white')
    _style_ax(ax1)

    if affs:
        xs, ys = zip(*affs)
        ax1.bar(xs, ys, color='#2A8B7F', alpha=0.85, width=0.55, label='Empirical Affinity (kcal/mol)')
        ax1.set_ylabel('Affinity (kcal/mol)', color='#2A8B7F', fontsize=10, fontweight='bold')
        ax1.axhline(0, color='#CBD5E0', linewidth=0.8)
    ax1.set_xlabel('Ranked Pose Index', color='#1F2933', fontsize=10, fontweight='bold')
    ax1.set_title('Pose Affinity & CNN Score Profile', color='#1F2933', fontsize=11, fontweight='bold', pad=10)

    if cnns:
        ax2 = ax1.twinx() if affs else ax1
        ax2.grid(False)
        ax2.spines['top'].set_visible(False)
        if affs:
            ax2.spines['right'].set_color('#B57229')
        xs2, ys2 = zip(*cnns)
        ax2.plot(xs2, ys2, color='#B57229', marker='o', linewidth=1.8, markersize=5, label='CNNscore')
        ax2.set_ylabel('CNNscore', color='#B57229', fontsize=10, fontweight='bold')
        ax2.set_ylim(0, 1.05)
        ax2.tick_params(axis='y', colors='#B57229', labelsize=9)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white')
    plt.close(fig)
    return buf.getvalue()


def _make_score_landscape_plot(rows: list[dict[str, Any]]) -> bytes | None:
    pts = [(r['affinity'], r['cnn_score'], r['rank'], r['ligand'])
           for r in rows if r['affinity'] is not None and r['cnn_score'] is not None]
    if len(pts) < 2:
        return None

    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=PLOT_DPI)
    fig.patch.set_facecolor('white')
    ax.set_facecolor('white')
    _style_ax(ax)

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ax.scatter(xs[1:], ys[1:], c='#4A6B82', alpha=0.72, s=42, edgecolors='white', linewidths=0.5, label='Other poses')
    ax.scatter([xs[0]], [ys[0]], c='#B57229', s=95, marker='*', zorder=5, label=f'Top Pose (#{pts[0][2]})')
    ax.annotate(
        f'Top: {pts[0][0]:.2f} kcal/mol, CNN {pts[0][1]:.3f}',
        xy=(xs[0], ys[0]),
        xytext=(8, -14),
        textcoords='offset points',
        fontsize=8,
        color='#7A4B16',
        fontweight='bold',
    )
    ax.set_xlabel('Empirical Affinity (kcal/mol, lower is better)', fontsize=10, fontweight='bold', color='#1F2933')
    ax.set_ylabel('CNNscore (higher is better)', fontsize=10, fontweight='bold', color='#1F2933')
    ax.set_title('Docking Score Landscape (Affinity vs. CNNscore)', fontsize=11, fontweight='bold', color='#1F2933', pad=10)
    ax.legend(frameon=False, fontsize=8.5, loc='best')
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white')
    plt.close(fig)
    return buf.getvalue()


def _make_prolif_chart(contacts: list[dict[str, str]]) -> bytes | None:
    if not contacts:
        return None
    counts: dict[str, int] = {}
    for c in contacts:
        key = c['interaction']
        counts[key] = counts.get(key, 0) + 1
    items = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:12]
    labels = [k for k, _ in reversed(items)]
    vals = [v for _, v in reversed(items)]

    fig, ax = plt.subplots(figsize=(6.4, max(2.6, 0.36 * len(labels) + 1.2)), dpi=PLOT_DPI)
    fig.patch.set_facecolor('white')
    ax.set_facecolor('white')
    _style_ax(ax)

    bars = ax.barh(labels, vals, color='#2A8B7F', alpha=0.88, height=0.6)
    for bar, v in zip(bars, vals):
        ax.text(v + max(vals) * 0.02, bar.get_y() + bar.get_height() / 2, str(v),
                va='center', ha='left', fontsize=8.5, color='#1F2933', fontweight='bold')
    ax.set_xlabel('Contact Count', fontsize=10, fontweight='bold', color='#1F2933')
    ax.set_title('Protein–Ligand Interaction Summary (ProLIF)', fontsize=11, fontweight='bold', color='#1F2933', pad=8)
    ax.set_xlim(0, max(vals) * 1.18)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=PLOT_DPI, facecolor='white')
    plt.close(fig)
    return buf.getvalue()


def _rl_image_fit(png_bytes: bytes, max_w_mm: float = 166, max_h_mm: float = 95) -> RLImage:
    with Image.open(io.BytesIO(png_bytes)) as im:
        w, h = im.size
    max_w = max_w_mm * mm
    max_h = max_h_mm * mm
    scale = min(max_w / max(w, 1), max_h / max(h, 1))
    return RLImage(io.BytesIO(png_bytes), width=w * scale, height=h * scale)


def _build_pdf(
    req: ReportRequest,
    user_label: str,
    rows: list[dict[str, Any]],
    contacts: list[dict[str, str]],
    figures: dict[str, bytes],
) -> bytes:
    buf = io.BytesIO()
    generated_utc = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=22 * mm,
        bottomMargin=18 * mm,
        title=f'DockForge Report — {req.project_name}',
        author=user_label,
    )

    styles = getSampleStyleSheet()
    st_h1 = ParagraphStyle('DFH1', parent=styles['Heading1'], fontName='Helvetica-Bold', fontSize=16, textColor=C_SLATE, spaceAfter=4)
    st_h2 = ParagraphStyle('DFH2', parent=styles['Heading2'], fontName='Helvetica-Bold', fontSize=11.5, textColor=C_TEAL, spaceBefore=12, spaceAfter=5)
    st_body = ParagraphStyle('DFBody', parent=styles['Normal'], fontName='Helvetica', fontSize=9, leading=13, textColor=C_SLATE)
    st_cap = ParagraphStyle('DFCap', parent=styles['Normal'], fontName='Helvetica-Oblique', fontSize=8.2, leading=11, textColor=C_MUTED, alignment=1, spaceBefore=3, spaceAfter=8)
    st_cell = ParagraphStyle('DFCell', parent=styles['Normal'], fontName='Helvetica', fontSize=8, leading=10.5, textColor=C_SLATE)
    st_cell_b = ParagraphStyle('DFCellB', parent=st_cell, fontName='Helvetica-Bold')

    def P(text: Any, style=st_cell) -> Paragraph:
        return Paragraph(xml_escape(str(text if text is not None else '—')), style)

    def draw_chrome(canvas, doc_obj):
        canvas.saveState()
        w, h = A4
        canvas.setStrokeColor(C_TEAL)
        canvas.setLineWidth(1.5)
        canvas.line(18 * mm, h - 14 * mm, w - 18 * mm, h - 14 * mm)
        canvas.setFont('Helvetica-Bold', 8.5)
        canvas.setFillColor(C_SLATE)
        canvas.drawString(18 * mm, h - 12 * mm, f'DockForge Docking Report  ·  {req.project_name[:52]}')
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(C_MUTED)
        canvas.drawRightString(w - 18 * mm, h - 12 * mm, f'v{APP_VERSION}')
        canvas.setStrokeColor(C_BORDER)
        canvas.setLineWidth(0.6)
        canvas.line(18 * mm, 13 * mm, w - 18 * mm, 13 * mm)
        canvas.drawString(18 * mm, 9 * mm, f'Researcher: {user_label}  ·  Generated: {generated_utc}')
        canvas.drawRightString(w - 18 * mm, 9 * mm, f'Page {doc_obj.page}')
        canvas.restoreState()

    story: list[Any] = []

    # Banner Title
    story.append(Paragraph(xml_escape(req.project_name), st_h1))
    story.append(Paragraph(
        f'DockForge Multi-User Molecular Docking Summary  ·  <b>Mode:</b> {xml_escape(req.mode)}  ·  <b>Generated:</b> {generated_utc}',
        st_body,
    ))
    story.append(Spacer(1, 5 * mm))

    # Section 1: Executive Summary
    story.append(Paragraph('1. Executive Summary & Top-Pose Metrics', st_h2))
    top_row = rows[0] if rows else None
    rec_names = ', '.join(str(f.get('name', '')) for f in req.files if str(f.get('role', '')).lower() == 'receptor') or '—'
    lig_names = ', '.join(str(f.get('name', '')) for f in req.files if str(f.get('role', '')).lower() in ('ligand', 'ligands')) or '—'
    ref_names = ', '.join(str(f.get('name', '')) for f in req.files if str(f.get('role', '')).lower() == 'reference') or '—'

    summary_rows = [
        [P('Researcher / Account', st_cell_b), P(user_label), P('Total Scored Poses', st_cell_b), P(len(rows))],
        [P('Receptor File(s)', st_cell_b), P(rec_names[:65]), P('Ranking Metric', st_cell_b), P(req.rank_metric)],
        [P('Ligand / Pose File(s)', st_cell_b), P(lig_names[:65]), P('Best Affinity (kcal/mol)', st_cell_b),
         P(f"{top_row['affinity']:.2f}" if top_row and top_row['affinity'] is not None else '—')],
        [P('Reference Ligand', st_cell_b), P(ref_names[:65]), P('Best CNNscore / CNNaff', st_cell_b),
         P(f"{top_row['cnn_score']:.3f} / {top_row['cnn_affinity']:.2f}" if top_row and top_row['cnn_score'] is not None and top_row['cnn_affinity'] is not None
           else (f"{top_row['cnn_score']:.3f}" if top_row and top_row['cnn_score'] is not None else '—'))],
    ]
    t_sum = Table(summary_rows, colWidths=[36 * mm, 56 * mm, 42 * mm, 40 * mm])
    t_sum.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), C_ZEBRA),
        ('BACKGROUND', (2, 0), (2, -1), C_ZEBRA),
        ('GRID', (0, 0), (-1, -1), 0.4, C_BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('PADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_sum)
    story.append(Spacer(1, 4 * mm))

    if 'Fig1_3D_Binding_Mode.png' in figures:
        story.append(KeepTogether([
            _rl_image_fit(figures['Fig1_3D_Binding_Mode.png'], max_w_mm=164, max_h_mm=88),
            Paragraph('Figure 1. Active 3D binding-site snapshot captured from the DockForge Mol* viewer.', st_cap),
        ]))

    # Section 2: Protocol & Binding Box
    story.append(Paragraph('2. Docking Protocol & Binding-Site Configuration', st_h2))
    cfg_items = [(k, v) for k, v in (req.config or {}).items() if v not in (None, '', [], {})]
    if cfg_items:
        cfg_table_data = [[P('Parameter', st_cell_b), P('Value', st_cell_b), P('Parameter', st_cell_b), P('Value', st_cell_b)]]
        for i in range(0, len(cfg_items), 2):
            k1, v1 = cfg_items[i]
            if i + 1 < len(cfg_items):
                k2, v2 = cfg_items[i + 1]
            else:
                k2, v2 = '', ''
            cfg_table_data.append([P(k1), P(v1), P(k2), P(v2)])
        t_cfg = Table(cfg_table_data, colWidths=[42 * mm, 45 * mm, 42 * mm, 45 * mm], repeatRows=1)
        t_cfg.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), C_TEAL_LIGHT),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, C_ZEBRA]),
            ('GRID', (0, 0), (-1, -1), 0.35, C_BORDER),
            ('PADDING', (0, 0), (-1, -1), 4.5),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(t_cfg)
    else:
        story.append(Paragraph('No explicit run configuration parameters were recorded for this project.', st_body))

    if req.notes.strip() or req.config_notes.strip():
        story.append(Spacer(1, 3 * mm))
        combined_notes = '  |  '.join(x for x in (req.notes.strip(), req.config_notes.strip()) if x)
        story.append(Paragraph(f'<b>Project & Protocol Notes:</b> {xml_escape(combined_notes)}', st_body))

    if 'Fig2_2D_Diagram.png' in figures:
        story.append(Spacer(1, 4 * mm))
        story.append(KeepTogether([
            _rl_image_fit(figures['Fig2_2D_Diagram.png'], max_w_mm=160, max_h_mm=84),
            Paragraph('Figure 2. 2D ligand / interaction diagram exported from the DockForge visualization panel.', st_cap),
        ]))

    # Section 3: Pose Ranking Table & Score Plots
    story.append(Paragraph('3. Pose Ranking & Affinity Table', st_h2))
    if rows:
        hdr = [P('#', st_cell_b), P('Ligand / Pose', st_cell_b), P('Affinity\n(kcal/mol)', st_cell_b),
               P('CNNscore', st_cell_b), P('CNNaff', st_cell_b), P('LE', st_cell_b), P('Ref RMSD\n(Å)', st_cell_b)]
        pose_data = [hdr]
        for r in rows[:MAX_PDF_ROWS]:
            pose_data.append([
                P(r['rank']),
                P(f"{r['ligand']} ({r['pose']})" if r['pose'] and r['pose'] not in r['ligand'] else r['ligand']),
                P(f"{r['affinity']:.2f}" if r['affinity'] is not None else '—'),
                P(f"{r['cnn_score']:.3f}" if r['cnn_score'] is not None else '—'),
                P(f"{r['cnn_affinity']:.2f}" if r['cnn_affinity'] is not None else '—'),
                P(f"{r['le']:.3f}" if r['le'] is not None else '—'),
                P(f"{r['rmsd']:.2f}" if r['rmsd'] is not None else '—'),
            ])
        t_poses = Table(pose_data, colWidths=[10 * mm, 64 * mm, 22 * mm, 20 * mm, 19 * mm, 17 * mm, 22 * mm], repeatRows=1)
        t_poses.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), C_SLATE),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('BACKGROUND', (0, 1), (-1, 1), C_TEAL_LIGHT),
            ('ROWBACKGROUNDS', (0, 2), (-1, -1), [colors.white, C_ZEBRA]),
            ('GRID', (0, 0), (-1, -1), 0.35, C_BORDER),
            ('PADDING', (0, 0), (-1, -1), 4),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        # White bold text for dark header row
        for c_idx in range(len(hdr)):
            pose_data[0][c_idx] = Paragraph(f'<font color="white"><b>{xml_escape(pose_data[0][c_idx].getPlainText())}</b></font>', st_cell)
        story.append(t_poses)
        if len(rows) > MAX_PDF_ROWS:
            story.append(Paragraph(f'Showing top {MAX_PDF_ROWS} of {len(rows)} poses (complete table included in CSV bundle).', st_cap))
    else:
        story.append(Paragraph('No scored pose rows are currently loaded in this project.', st_body))

    if 'Fig3_Pose_Profile.png' in figures:
        story.append(Spacer(1, 4 * mm))
        story.append(KeepTogether([
            _rl_image_fit(figures['Fig3_Pose_Profile.png'], max_w_mm=164, max_h_mm=84),
            Paragraph('Figure 3. Empirical affinity (kcal/mol) and CNNscore across ranked docking poses (500 DPI).', st_cap),
        ]))

    if 'Fig4_Score_Landscape.png' in figures:
        story.append(Spacer(1, 3 * mm))
        story.append(KeepTogether([
            _rl_image_fit(figures['Fig4_Score_Landscape.png'], max_w_mm=158, max_h_mm=84),
            Paragraph('Figure 4. Docking score landscape comparing empirical affinity against CNNscore (500 DPI).', st_cap),
        ]))

    # Section 4: ProLIF Interactions
    if req.include_prolif and contacts:
        story.append(Paragraph('4. Protein–Ligand Interaction Profile (ProLIF)', st_h2))
        c_hdr = [Paragraph('<font color="white"><b>Residue</b></font>', st_cell),
                 Paragraph('<font color="white"><b>Interaction Type</b></font>', st_cell),
                 Paragraph('<font color="white"><b>Distance (Å)</b></font>', st_cell),
                 Paragraph('<font color="white"><b>Pose</b></font>', st_cell)]
        c_data = [c_hdr] + [[P(c['residue']), P(c['interaction']), P(c['distance']), P(c['pose'])] for c in contacts[:40]]
        t_c = Table(c_data, colWidths=[50 * mm, 64 * mm, 32 * mm, 28 * mm], repeatRows=1)
        t_c.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), C_SLATE),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, C_ZEBRA]),
            ('GRID', (0, 0), (-1, -1), 0.35, C_BORDER),
            ('PADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(t_c)
        if 'Fig5_ProLIF_Interactions.png' in figures:
            story.append(Spacer(1, 4 * mm))
            story.append(KeepTogether([
                _rl_image_fit(figures['Fig5_ProLIF_Interactions.png'], max_w_mm=158, max_h_mm=82),
                Paragraph('Figure 5. Distribution of protein–ligand interaction types detected by ProLIF (500 DPI).', st_cap),
            ]))

    # Section 5: File Manifest
    if req.include_manifest and req.files:
        sec_num = 5 if (req.include_prolif and contacts) else 4
        story.append(Paragraph(f'{sec_num}. Project File Manifest', st_h2))
        f_hdr = [Paragraph('<font color="white"><b>Role</b></font>', st_cell),
                 Paragraph('<font color="white"><b>Filename</b></font>', st_cell),
                 Paragraph('<font color="white"><b>Recorded Size</b></font>', st_cell)]
        f_data = [f_hdr]
        for f in req.files[:50]:
            sz = f.get('size')
            sz_str = f'{int(sz):,} B' if isinstance(sz, (int, float)) else '—'
            f_data.append([P(f.get('role', '—')), P(f.get('name', '—')), P(sz_str)])
        t_f = Table(f_data, colWidths=[34 * mm, 108 * mm, 32 * mm], repeatRows=1)
        t_f.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), C_SLATE),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, C_ZEBRA]),
            ('GRID', (0, 0), (-1, -1), 0.35, C_BORDER),
            ('PADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(t_f)

    doc.build(story, onFirstPage=draw_chrome, onLaterPages=draw_chrome)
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


@router.post('/report/generate', response_class=Response)
def generate_report(req: ReportRequest, request: Request):
    if not request.headers.get('x-studio-request'):
        raise HTTPException(403, 'Missing required X-Studio-Request header')
    user = get_current_user()
    if is_auth_enabled() and user is None:
        raise HTTPException(401, 'Authentication required')

    user_label = f'{user.display_name} (@{user.user_id})' if user is not None else 'Local Workspace'
    rows = _normalize_rows(req.rows)
    contacts = _extract_prolif_contacts(req.prolif) if req.include_prolif else []

    figures: dict[str, bytes] = {}
    if req.include_3d and req.snapshot_3d_b64:
        img3d = _decode_png_b64(req.snapshot_3d_b64)
        if img3d:
            figures['Fig1_3D_Binding_Mode.png'] = img3d
    if req.include_2d and req.figure_2d_b64:
        img2d = _decode_png_b64(req.figure_2d_b64)
        if img2d:
            figures['Fig2_2D_Diagram.png'] = img2d
    if req.include_plots:
        p1 = _make_pose_profile_plot(rows)
        if p1:
            figures['Fig3_Pose_Profile.png'] = p1
        p2 = _make_score_landscape_plot(rows)
        if p2:
            figures['Fig4_Score_Landscape.png'] = p2
    if req.include_prolif and contacts:
        p3 = _make_prolif_chart(contacts)
        if p3:
            figures['Fig5_ProLIF_Interactions.png'] = p3

    slug = _safe_slug(req.project_name)
    headers_base = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}

    if req.format == 'pdf':
        pdf_bytes = _build_pdf(req, user_label, rows, contacts, figures)
        return Response(
            pdf_bytes,
            media_type='application/pdf',
            headers={**headers_base, 'Content-Disposition': f'attachment; filename="{slug}_DockForge_Report.pdf"'},
        )

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, fbytes in figures.items():
            zf.writestr(f'figures/{fname}', fbytes)
        if req.format == 'bundle_zip':
            pdf_bytes = _build_pdf(req, user_label, rows, contacts, figures)
            zf.writestr(f'{slug}_DockForge_Report.pdf', pdf_bytes)
            if rows:
                zf.writestr('tables/pose_scores.csv', _rows_to_csv_bytes(rows))
            if contacts:
                zf.writestr('tables/prolif_interactions.csv', _contacts_to_csv_bytes(contacts))
            zf.writestr(
                'tables/run_config.json',
                json.dumps({
                    'project_name': req.project_name,
                    'project_id': req.project_id,
                    'mode': req.mode,
                    'rank_metric': req.rank_metric,
                    'researcher': user_label,
                    'config': req.config,
                    'notes': req.notes,
                }, indent=2).encode('utf-8'),
            )
    suffix = 'Figures_500DPI.zip' if req.format == 'images_zip' else 'Complete_Report_Bundle.zip'
    return Response(
        zbuf.getvalue(),
        media_type='application/zip',
        headers={**headers_base, 'Content-Disposition': f'attachment; filename="{slug}_{suffix}"'},
    )
