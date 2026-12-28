"""Isolated PandaMap publication-figure bridge (v1.3.0).

Reuses the dockforge-sci environment configured via GNINA_STUDIO_PROLIF_PYTHON
(or an explicit GNINA_STUDIO_PANDAMAP_BIN override). Never imports pandamap
inside the main gnina-studio FastAPI environment.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import os
from pathlib import Path
import re
import subprocess
import tempfile

from fastapi import APIRouter, HTTPException, Request

from backend.api.prolif import _prolif_python, _prolif_timeout
from backend.api.projects import bounded_body, decode_json, require_json, write_guard
from backend.engine.proc import SAFE_PATH

router = APIRouter(tags=['PandaMap publication figures'])

ENV_PANDAMAP_BIN = 'GNINA_STUDIO_PANDAMAP_BIN'
MAX_BODY = 24 * 1024 * 1024
MAX_FILE_BYTES = 15 * 1024 * 1024
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')

RECEPTOR_EXTS = ('.pdb', '.pdb.gz', '.pdbqt', '.cif', '.mmcif')
LIGAND_EXTS = ('.sdf', '.sdf.gz', '.mol', '.mol2', '.pdb', '.pdbqt', '.cif')
ALLOWED_DIAGRAMS = {
    'modern', 'pub_figure', 'classic', '3d', 'chord',
    'contour', 'pharmacophore', 'rdkit', 'hydration', 'matrix', 'sequence', 'flow', 'geometry',
    'section', 'atlas', 'mollweide', 'strata', 'peel', 'xray', 'lattice', 'tunnel',
    'energy', 'spectrum', 'growth', 'strain', 'selectivity', 'esp', 'wiring',
    'metallo', 'covalent', 'ternary', 'confidence',
    'origami', 'torque', 'desolv', 'bioisostere', 'coop',
}
POCKET_HYDROPHOBIC_DIAGRAMS = {'section', 'atlas', 'mollweide', 'strata', 'peel', 'xray'}
ALLOWED_SECTION_COLORS = {'mineral_chemistry', 'mineral'}
ALLOWED_SCHEMES = {'default', 'colorblind', 'monochrome', 'dark', 'publication'}
ALLOWED_JOURNALS = {'nature', 'jmc', 'acs', 'science', 'cell'}
ALLOWED_FORMATS = {
    'png': 'image/png',
    'svg': 'image/svg+xml',
    'pdf': 'application/pdf',
}


def _pandamap_bin(environ=None) -> Path | None:
    env = os.environ if environ is None else environ
    explicit = env.get(ENV_PANDAMAP_BIN, '').strip()
    if explicit:
        if not os.path.isabs(explicit):
            raise ValueError('GNINA_STUDIO_PANDAMAP_BIN must be an absolute path')
        try:
            exe = Path(explicit).resolve(strict=True)
        except (OSError, RuntimeError):
            raise ValueError('Configured PandaMap binary not found') from None
        if not exe.is_file() or not os.access(exe, os.X_OK):
            raise ValueError('Configured PandaMap binary is not executable')
        return exe

    py_exe = _prolif_python(env)
    if py_exe is None:
        return None
    sibling = py_exe.parent / 'pandamap'
    if sibling.is_file() and os.access(sibling, os.X_OK):
        return sibling
    return None


def _decode_structure(obj: object, label: str, allowed_exts: tuple[str, ...]) -> tuple[str, bytes]:
    if not isinstance(obj, dict):
        raise HTTPException(422, f'{label} must be an object with name and data_base64')
    name = obj.get('name')
    b64 = obj.get('data_base64')
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise HTTPException(422, f'Invalid {label} filename')
    lower = name.lower()
    ext = next((e for e in sorted(allowed_exts, key=len, reverse=True) if lower.endswith(e)), None)
    if ext is None:
        raise HTTPException(422, f'Unsupported {label} file extension')
    if not isinstance(b64, str) or not b64.strip():
        raise HTTPException(422, f'{label}.data_base64 must be a non-empty base64 string')
    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception:
        raise HTTPException(422, f'{label}.data_base64 is not valid base64') from None
    if not raw or len(raw) > MAX_FILE_BYTES:
        raise HTTPException(422, f'{label} file is empty or exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB limit')
    if ext.endswith('.gz'):
        try:
            raw = gzip.decompress(raw)
        except OSError:
            raise HTTPException(422, f'{label} gzip archive could not be decompressed') from None
        if not raw or len(raw) > MAX_FILE_BYTES:
            raise HTTPException(422, f'Decompressed {label} exceeds size limit')
        ext = ext[:-3]
    return ext, raw


def _run_pandamap(
    pm_bin: Path,
    rec_path: Path,
    lig_path: Path,
    *,
    pose_index: int,
    diagram: str,
    color_scheme: str,
    pocket_contour: bool,
    journal: str,
    dpi: int,
    fmt: str,
    title: str | None,
    protonate: bool = False,
    ph: float | None = None,
    no_pocket_hydrophobic: bool = False,
    strict_hbond_geometry: bool = False,
    section_color: str = 'mineral_chemistry',
    interactive: bool = False,
    timeout: int = 120,
    work_dir: Path = Path('.'),
) -> dict:
    out_dir = work_dir / 'out'
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / f'pandamap_{diagram}_pose{pose_index}.{fmt}'

    cmd = [
        str(pm_bin),
        '--protein', str(rec_path),
        '--ligand-file', str(lig_path),
        '--pose', str(pose_index),
        '--dpi', str(dpi),
        '--color-scheme', color_scheme,
        '--outdir', str(out_dir),
        '--quiet',
    ]
    if not interactive:
        cmd.append('--no-interactive')
    if protonate:
        cmd.append('--protonate')
        if ph is not None:
            cmd.extend(['--ph', f'{ph:.2f}'])
    if strict_hbond_geometry:
        cmd.append('--strict-hbond-geometry')
    if title:
        cmd.extend(['--title', title])

    if diagram == 'pub_figure':
        cmd.extend(['--pub-figure', str(out_path), '--journal', journal])
    else:
        cmd.extend(['--diagrams', diagram, '--output', str(out_path)])
        if pocket_contour and diagram == 'modern':
            cmd.append('--pocket-contour')
        if no_pocket_hydrophobic and diagram in POCKET_HYDROPHOBIC_DIAGRAMS:
            cmd.append('--no-pocket-hydrophobic')
        if diagram == 'section' and section_color in ALLOWED_SECTION_COLORS:
            cmd.extend(['--section-color', section_color])

    env = {
        'PATH': f'{pm_bin.parent}:{SAFE_PATH}',
        'MPLBACKEND': 'Agg',
        'MPLCONFIGDIR': str(work_dir / 'mpl'),
        'HOME': str(work_dir),
        'LC_ALL': 'C.UTF-8',
        'LANG': 'C.UTF-8',
    }
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(work_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, f'PandaMap timed out after {timeout}s') from None
    except OSError as exc:
        raise HTTPException(502, f'Failed to launch PandaMap: {exc}') from None

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or '').strip()
        tail = err.splitlines()[-1] if err else f'exit code {proc.returncode}'
        raise HTTPException(502, f'PandaMap rendering failed: {tail[:300]}')

    target = out_path if out_path.is_file() and out_path.stat().st_size > 0 else None
    if target is None:
        candidates = sorted(
            (p for p in out_dir.glob(f'*.{fmt}') if p.is_file() and p.stat().st_size > 0),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            target = candidates[0]
    if target is None:
        raise HTTPException(502, 'PandaMap completed without producing an output figure')

    img_bytes = target.read_bytes()
    caption = None
    for cap_ext in ('*.txt', '*.md'):
        cap_files = sorted(out_dir.glob(cap_ext))
        if cap_files:
            caption = cap_files[0].read_text(encoding='utf-8', errors='replace').strip()[:4000]
            break

    interactive_html_b64 = None
    interactive_filename = None
    if interactive:
        html_files = sorted(
            (hp for hp in out_dir.glob('*.html') if hp.is_file() and hp.stat().st_size > 0),
            key=lambda hp: hp.stat().st_mtime,
            reverse=True,
        )
        if html_files:
            hp = html_files[0]
            if hp.stat().st_size <= 12 * 1024 * 1024:
                interactive_html_b64 = base64.b64encode(hp.read_bytes()).decode('ascii')
                interactive_filename = hp.name

    return {
        'engine': 'PandaMap',
        'diagram': diagram,
        'color_scheme': color_scheme,
        'pocket_contour': bool(pocket_contour and diagram == 'modern'),
        'journal': journal if diagram == 'pub_figure' else None,
        'pose_index': pose_index,
        'dpi': dpi,
        'format': fmt,
        'mime_type': ALLOWED_FORMATS[fmt],
        'filename': f'pandamap_{diagram}_pose{pose_index}.{fmt}',
        'size_bytes': len(img_bytes),
        'image_base64': base64.b64encode(img_bytes).decode('ascii'),
        'caption': caption,
        'interactive_html_base64': interactive_html_b64,
        'interactive_filename': interactive_filename,
    }


@router.get('/pandamap/status')
def pandamap_status():
    try:
        pm_bin = _pandamap_bin()
    except ValueError as exc:
        return {'configured': False, 'available': False, 'version': None, 'detail': str(exc)}
    if pm_bin is None:
        return {
            'configured': False,
            'available': False,
            'version': None,
            'detail': 'PandaMap binary not found in configured dockforge-sci environment',
        }
    version = None
    try:
        proc = subprocess.run(
            [str(pm_bin), '--version'],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        out = (proc.stdout or proc.stderr or '').strip()
        if out:
            version = out.splitlines()[0][:80]
    except Exception:
        pass
    return {
        'configured': True,
        'available': True,
        'version': version,
        'detail': 'PandaMap isolated subprocess runtime ready',
    }


@router.post('/pandamap/render')
async def render_pandamap(request: Request):
    write_guard(request)
    require_json(request)
    try:
        pm_bin = _pandamap_bin()
        timeout = _prolif_timeout()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None
    if pm_bin is None:
        raise HTTPException(
            503,
            'PandaMap runtime is unavailable; install pandamap in dockforge-sci or set GNINA_STUDIO_PANDAMAP_BIN.',
        )

    body = await bounded_body(request, MAX_BODY, 'PandaMap request too large')
    try:
        payload = decode_json(body)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Request is not valid JSON') from None
    if not isinstance(payload, dict):
        raise HTTPException(422, 'Request must be a JSON object')

    allowed_keys = {
        'receptor', 'ligands', 'pose_index', 'diagram', 'color_scheme',
        'pocket_contour', 'journal', 'dpi', 'format', 'title',
        'protonate', 'ph', 'no_pocket_hydrophobic', 'strict_hbond_geometry',
        'section_color', 'interactive',
    }
    if set(payload) - allowed_keys:
        raise HTTPException(422, 'Unsupported field in PandaMap request')

    pose_index = payload.get('pose_index', 1)
    if isinstance(pose_index, bool) or not isinstance(pose_index, int) or not 1 <= pose_index <= 1000:
        raise HTTPException(422, 'pose_index must be an integer between 1 and 1000')

    diagram = str(payload.get('diagram', 'modern')).strip().lower()
    if diagram not in ALLOWED_DIAGRAMS:
        raise HTTPException(422, f'diagram must be one of {sorted(ALLOWED_DIAGRAMS)}')

    color_scheme = str(payload.get('color_scheme', 'publication')).strip().lower()
    if color_scheme not in ALLOWED_SCHEMES:
        raise HTTPException(422, f'color_scheme must be one of {sorted(ALLOWED_SCHEMES)}')

    pocket_contour = payload.get('pocket_contour', True)
    if not isinstance(pocket_contour, bool):
        raise HTTPException(422, 'pocket_contour must be a boolean')

    journal = str(payload.get('journal', 'nature')).strip().lower()
    if journal not in ALLOWED_JOURNALS:
        raise HTTPException(422, f'journal must be one of {sorted(ALLOWED_JOURNALS)}')

    dpi = payload.get('dpi', 300)
    if isinstance(dpi, bool) or not isinstance(dpi, int) or not 100 <= dpi <= 600:
        raise HTTPException(422, 'dpi must be an integer between 100 and 600')

    fmt = str(payload.get('format', 'png')).strip().lower()
    if fmt not in ALLOWED_FORMATS:
        raise HTTPException(422, f'format must be one of {sorted(ALLOWED_FORMATS)}')

    raw_title = payload.get('title')
    title = None
    if raw_title is not None:
        if not isinstance(raw_title, str):
            raise HTTPException(422, 'title must be a string')
        cleaned = re.sub(r'[\r\n\t]+', ' ', raw_title).strip()
        title = cleaned[:120] if cleaned else None

    protonate = bool(payload.get('protonate', False))
    raw_ph = payload.get('ph')
    ph = None
    if raw_ph is not None:
        try:
            ph = float(raw_ph)
        except (TypeError, ValueError):
            raise HTTPException(422, 'ph must be a number between 0 and 14') from None
        if not 0.0 <= ph <= 14.0:
            raise HTTPException(422, 'ph must be between 0 and 14')
    no_pocket_hydrophobic = bool(payload.get('no_pocket_hydrophobic', False))
    strict_hbond_geometry = bool(payload.get('strict_hbond_geometry', False))
    section_color = str(payload.get('section_color', 'mineral_chemistry')).strip().lower()
    if section_color not in ALLOWED_SECTION_COLORS:
        section_color = 'mineral_chemistry'
    interactive = bool(payload.get('interactive', False))

    rec_ext, rec_bytes = _decode_structure(payload.get('receptor'), 'receptor', RECEPTOR_EXTS)
    lig_ext, lig_bytes = _decode_structure(payload.get('ligands'), 'ligands', LIGAND_EXTS)

    def _execute():
        with tempfile.TemporaryDirectory(prefix='dockforge-pandamap-') as tmp:
            work_dir = Path(tmp)
            rec_path = work_dir / f'receptor{rec_ext}'
            lig_path = work_dir / f'ligand{lig_ext}'
            rec_path.write_bytes(rec_bytes)
            lig_path.write_bytes(lig_bytes)
            return _run_pandamap(
                pm_bin,
                rec_path,
                lig_path,
                pose_index=pose_index,
                diagram=diagram,
                color_scheme=color_scheme,
                pocket_contour=pocket_contour,
                journal=journal,
                dpi=dpi,
                fmt=fmt,
                title=title,
                protonate=protonate,
                ph=ph,
                no_pocket_hydrophobic=no_pocket_hydrophobic,
                strict_hbond_geometry=strict_hbond_geometry,
                section_color=section_color,
                interactive=interactive,
                timeout=timeout,
                work_dir=work_dir,
            )

    return await asyncio.to_thread(_execute)
