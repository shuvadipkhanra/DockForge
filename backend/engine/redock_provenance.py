"""Provenance metadata and publication PyMOL overlay export."""
from __future__ import annotations
import gzip, hashlib, shutil, subprocess, sys
from pathlib import Path

_VERSIONS_CACHE: dict[str, str | None] | None = None

def _probe(cmd: list[str]) -> str | None:
    exe = shutil.which(cmd[0])
    if not exe:
        return None
    try:
        p = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=3)
        lines = (p.stdout or p.stderr or '').strip().splitlines()
        return lines[0].strip()[:120] if lines else None
    except Exception:
        return None

def collect_software_versions() -> dict[str, str | None]:
    global _VERSIONS_CACHE
    if _VERSIONS_CACHE is not None:
        return dict(_VERSIONS_CACHE)
    rdkit_ver = None
    try:
        import rdkit  # type: ignore
        rdkit_ver = getattr(rdkit, '__version__', None)
    except Exception:
        pass
    _VERSIONS_CACHE = {
        'dockforge': '1.0.0', 'python': sys.version.split()[0],
        'gnina': _probe(['gnina', '--version']), 'vina': _probe(['vina', '--version']),
        'obabel': _probe(['obabel', '-V']), 'rdkit': rdkit_ver,
    }
    return dict(_VERSIONS_CACHE)

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8', errors='replace')).hexdigest()

def estimate_resolved_box(lig_text: str, ext: str, autobox_add: float, explicit_box: dict | None) -> dict | None:
    if isinstance(explicit_box, dict):
        return {
            'source': 'explicit',
            'center_x': round(float(explicit_box.get('center_x', 0.0)), 3),
            'center_y': round(float(explicit_box.get('center_y', 0.0)), 3),
            'center_z': round(float(explicit_box.get('center_z', 0.0)), 3),
            'size_x': round(float(explicit_box.get('size_x', 20.0)), 3),
            'size_y': round(float(explicit_box.get('size_y', 20.0)), 3),
            'size_z': round(float(explicit_box.get('size_z', 20.0)), 3),
        }
    xs, ys, zs = [], [], []
    ext_l = (ext or '').lower().lstrip('.')
    lines = lig_text.splitlines()
    if ext_l in ('pdb', 'pdbqt'):
        for l in lines:
            if l.startswith(('ATOM  ', 'HETATM')) and len(l) >= 54:
                try:
                    xs.append(float(l[30:38])); ys.append(float(l[38:46])); zs.append(float(l[46:54]))
                except ValueError:
                    pass
    elif ext_l == 'mol2':
        in_a = False
        for l in lines:
            s = l.strip()
            if s.startswith('@<TRIPOS>ATOM'): in_a = True; continue
            if s.startswith('@<TRIPOS>'): in_a = False; continue
            if in_a and len(s.split()) >= 5:
                p = s.split()
                try:
                    xs.append(float(p[2])); ys.append(float(p[3])); zs.append(float(p[4]))
                except ValueError:
                    pass
    else:
        for l in lines[4:]:
            if l.startswith(('M  ', '$$$$')): break
            p = l.split()
            if len(p) >= 4 and p[3][0].isalpha():
                try:
                    xs.append(float(p[0])); ys.append(float(p[1])); zs.append(float(p[2]))
                except ValueError:
                    pass
    if not xs:
        return None
    pad = float(autobox_add)
    return {
        'source': 'autobox_ligand', 'autobox_add': round(pad, 2),
        'center_x': round((min(xs) + max(xs)) / 2.0, 3),
        'center_y': round((min(ys) + max(ys)) / 2.0, 3),
        'center_z': round((min(zs) + max(zs)) / 2.0, 3),
        'size_x': round((max(xs) - min(xs)) + 2.0 * pad, 3),
        'size_y': round((max(ys) - min(ys)) + 2.0 * pad, 3),
        'size_z': round((max(zs) - min(zs)) + 2.0 * pad, 3),
    }

def build_pymol_overlay(rec: dict, engine_store, err_cls=ValueError) -> str:
    if engine_store is None:
        raise err_cls('Docking engine store is not initialized')
    rung = rec.get('best_rung')
    if not (isinstance(rung, dict) and rung.get('job_id')):
        rung = next((r for r in reversed(rec.get('rungs') or []) if r.get('job_id')), None)
    if not (isinstance(rung, dict) and rung.get('job_id')):
        raise err_cls('No completed docking rung with output poses found')
    job_dir = engine_store._job_dir(str(rung['job_id']), rec.get('project_id'))
    rec_c = sorted((job_dir / 'inputs').glob('receptor.*'))
    ref_c = sorted((job_dir / 'inputs').glob('autobox.*'))
    cands = [job_dir / 'output' / 'docked.sdf.gz', job_dir / 'output' / 'docked.sdf']
    cands += sorted((job_dir / 'output').glob('*.sdf*')) if (job_dir / 'output').exists() else []
    cands += [c for c in sorted(job_dir.glob('*.sdf*')) if not c.name.startswith(('ligand.', 'autobox'))]
    dock_f = next((c for c in cands if c.exists()), Path('__missing__'))
    if not rec_c or not ref_c or not dock_f.exists():
        raise err_cls('Calibration input or docked output files are missing on disk')
    raw = dock_f.read_bytes()
    is_gz = raw[:2] == b'\x1f\x8b' or dock_f.suffix.lower() == '.gz'
    sdf = (gzip.decompress(raw) if is_gz else raw).decode('utf-8', errors='replace')
    top1 = (job_dir / 'output' / 'top1_pose.sdf').resolve()
    top1.write_text(sdf.split('$$$$')[0].strip() + '\n$$$$\n', encoding='utf-8')
    c8 = str(rec.get('id', ''))[:8]
    png = (job_dir / 'output' / f'overlay_{c8}_300dpi.png').resolve()
    pse = (job_dir / 'output' / f'overlay_{c8}.pse').resolve()
    r = rung.get('top1_rmsd')
    rs = f'{float(r):.2f} A' if isinstance(r, (int, float)) else 'N/A'
    return (
        f"# DockForge 300 DPI In-Place Overlay | {rec.get('name','')} ({c8}) | Top-1 RMSD = {rs}\n"
        f"reinitialize\nload {rec_c[0].resolve()}, receptor\n"
        f"load {ref_c[0].resolve()}, crystal_ligand\nload {top1}, docked_top1\n"
        "bg_color white\nset ray_opaque_background, on\nset antialias, 2\n"
        "set ray_shadows, 0\nset orthoscopic, on\nset depth_cue, 0\nset stick_radius, 0.16\n"
        "hide everything\nshow cartoon, receptor\ncolor gray85, receptor\n"
        "set cartoon_transparency, 0.45, receptor\n"
        "select pocket, byres (receptor within 4.0 of crystal_ligand)\n"
        "show sticks, pocket\nset stick_radius, 0.10, pocket\n"
        "color gray70, pocket and elem C\nutil.cnc pocket\n"
        "hide sticks, pocket and (elem H and neighbor elem C)\n"
        "hide sticks, pocket and (name C+O+N+CA) and not resn PRO\n"
        "set stick_transparency, 0.25, pocket\n"
        "show sticks, crystal_ligand or docked_top1\n"
        "hide sticks, (crystal_ligand or docked_top1) and (elem H and neighbor elem C)\n"
        "color tv_green, crystal_ligand and elem C\nutil.cnc crystal_ligand\n"
        "color magenta, docked_top1 and elem C\nutil.cnc docked_top1\n"
        "distance hbonds, docked_top1, pocket, mode=2\nhide labels, hbonds\n"
        "color yelloworange, hbonds\nset dash_gap, 0.25\nset dash_radius, 0.06\n"
        f"orient crystal_ligand\nzoom crystal_ligand, 5.5\n"
        f"ray 2400, 1800\npng {png}, dpi=300\nsave {pse}\n"
    )


def _sha256_file_if_exists(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def build_fair_provenance_manifest(
    record: dict,
    *,
    job_dir: Path | None = None,
    output_sha256: str | None = None,
    output_name: str | None = None,
    decompressed_output_sha256: str | None = None,
) -> dict:
    """Build a machine-readable FAIR provenance manifest (dockforge.provenance/v2.0)."""
    from datetime import datetime, timezone

    spec = record.get('spec') or {}
    params = spec.get('parameters') or spec.get('config') or {}
    inputs_meta = record.get('inputs') or spec.get('inputs') or {}

    input_hashes: dict[str, str | None] = {}
    if isinstance(inputs_meta, dict):
        for role, meta in inputs_meta.items():
            if isinstance(meta, dict) and meta.get('sha256'):
                input_hashes[str(role)] = str(meta['sha256'])
    if job_dir is not None and (job_dir / 'inputs').is_dir():
        for f in sorted((job_dir / 'inputs').iterdir()):
            if f.is_file() and f.name not in input_hashes:
                input_hashes[f.name] = _sha256_file_if_exists(f)

    box_info = {}
    explicit_box = spec.get('box') if isinstance(spec.get('box'), dict) else {}
    for k in ('center_x', 'center_y', 'center_z', 'size_x', 'size_y', 'size_z', 'autobox_ligand', 'autobox_add'):
        if k in spec and spec.get(k) is not None:
            box_info[k] = spec.get(k)
        elif k in explicit_box and explicit_box.get(k) is not None:
            box_info[k] = explicit_box.get(k)
        elif isinstance(params, dict) and k in params and params.get(k) is not None:
            box_info[k] = params.get(k)

    out_meta = record.get('output') or {}
    return {
        'schema': 'dockforge.provenance/v2.0',
        'generated_utc': datetime.now(timezone.utc).isoformat(),
        'job_id': record.get('job_id') or record.get('id'),
        'project_id': spec.get('project_id'),
        'status': record.get('status'),
        'engine': spec.get('engine') or 'gnina',
        'run_mode': spec.get('run_mode') or 'dock',
        'parameters': {
            'seed': spec.get('seed') if spec.get('seed') is not None else params.get('seed'),
            'exhaustiveness': spec.get('exhaustiveness') if spec.get('exhaustiveness') is not None else params.get('exhaustiveness'),
            'num_modes': spec.get('num_modes') if spec.get('num_modes') is not None else params.get('num_modes'),
            'cnn_scoring': spec.get('cnn_scoring') if spec.get('cnn_scoring') is not None else params.get('cnn_scoring'),
            'cnn': spec.get('cnn') if spec.get('cnn') is not None else params.get('cnn'),
            'pose_sort_order': spec.get('pose_sort_order') if spec.get('pose_sort_order') is not None else params.get('pose_sort_order'),
            'scoring': spec.get('scoring') if spec.get('scoring') is not None else params.get('scoring'),
            'cpu': (spec.get('cpu_threads') if spec.get('cpu_threads') is not None else (spec.get('cpu') if spec.get('cpu') is not None else params.get('cpu'))),
            'no_gpu': (True if spec.get('device') == 'cpu' else (False if spec.get('device') == 'gpu' else (spec.get('no_gpu') if spec.get('no_gpu') is not None else params.get('no_gpu')))),
            'box': box_info,
        },
        'preparation_audit': spec.get('prep_audit') if isinstance(spec.get('prep_audit'), dict) else None,
        'inputs': {'sha256': input_hashes},
        'outputs': {
            'output_name': output_name or out_meta.get('name'),
            'archive_sha256': output_sha256 or out_meta.get('sha256'),
            'decompressed_sdf_sha256': decompressed_output_sha256,
        },
        'software_versions': collect_software_versions(),
        'command': record.get('command') or record.get('argv'),
        'timestamps': {
            'created_at': record.get('created_at'),
            'started_at': record.get('started_at'),
            'finished_at': record.get('finished_at'),
        },
    }
