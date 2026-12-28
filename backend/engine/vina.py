"""AutoDock Vina adapter: autobox math, PDBQT prep, allowlisted argv, and SDF conversion."""
from __future__ import annotations

import gzip
from pathlib import Path
import re
import shutil
import subprocess

from backend.engine.command import CommandError, SIGNED_NUM_RE
from backend.engine.spec import format_number

VINA_PATH_FLAGS = frozenset({'--receptor', '--ligand', '--out'})
VINA_SIGNED_FLAGS = frozenset({'--center_x', '--center_y', '--center_z'})
VINA_ALLOWED_FLAGS = frozenset({
    '--receptor', '--ligand', '--out',
    '--center_x', '--center_y', '--center_z',
    '--size_x', '--size_y', '--size_z',
    '--exhaustiveness', '--num_modes', '--seed', '--cpu', '--scoring',
    '--local_only', '--score_only',
})
VINA_BOOL_FLAGS = frozenset({'--local_only', '--score_only'})
VINA_STDOUT_AFFINITY_RE = re.compile(
    r'(?:Estimated Free Energy of Binding|Affinity)\s*:\s*([-+]?\d+(?:\.\d+)?)',
    re.IGNORECASE,
)
VINA_REMARK_RE = re.compile(
    r'^REMARK\s+VINA\s+RESULT:\s*([-+]?\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)',
    re.IGNORECASE,
)


class VinaPrepError(RuntimeError):
    """Raised when PDBQT input preparation or output conversion fails."""


def _read_structure_text(path: Path) -> str:
    raw = path.read_bytes()
    if path.name.lower().endswith('.gz'):
        raw = gzip.decompress(raw)
    return raw.decode('utf-8', errors='replace')


def extract_atom_coords(text: str, filename: str = '') -> list[tuple[float, float, float]]:
    """Extract 3D atom coordinates from PDB, PDBQT, MOL2, or SDF/MOL text."""
    ext = filename.lower()
    if ext.endswith('.gz'):
        ext = ext[:-3]
    coords: list[tuple[float, float, float]] = []

    if ext.endswith(('.pdb', '.pdbqt')) or 'ATOM  ' in text or 'HETATM' in text:
        for line in text.splitlines():
            if line.startswith(('ATOM  ', 'HETATM')) and len(line) >= 54:
                try:
                    coords.append((float(line[30:38]), float(line[38:46]), float(line[46:54])))
                except ValueError:
                    continue
        if coords:
            return coords

    if ext.endswith('.mol2') or '@<TRIPOS>ATOM' in text:
        in_atom = False
        for line in text.splitlines():
            s = line.strip()
            if s.startswith('@<TRIPOS>'):
                in_atom = (s == '@<TRIPOS>ATOM')
                continue
            if in_atom and s:
                parts = s.split()
                if len(parts) >= 5:
                    try:
                        coords.append((float(parts[2]), float(parts[3]), float(parts[4])))
                    except ValueError:
                        continue
        if coords:
            return coords

    # Fallback: SDF / MOL V2000 atom block
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if 'V2000' in line and len(line) >= 6:
            try:
                natoms = int(line[:3].strip())
            except ValueError:
                continue
            for atom_line in lines[i + 1:i + 1 + natoms]:
                parts = atom_line.split()
                if len(parts) >= 4:
                    try:
                        coords.append((float(parts[0]), float(parts[1]), float(parts[2])))
                    except ValueError:
                        continue
            if coords:
                return coords
    return coords


def compute_autobox_from_file(path: Path, padding: float = 4.0) -> dict[str, float]:
    """Compute a Vina search box (center + size) around a reference ligand."""
    coords = extract_atom_coords(_read_structure_text(path), path.name)
    if not coords:
        raise VinaPrepError(f'Could not extract 3D coordinates from reference ligand {path.name}')
    pad = max(0.0, min(20.0, float(padding if padding is not None else 4.0)))
    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    zs = [c[2] for c in coords]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    return {
        'center_x': round((min_x + max_x) / 2.0, 3),
        'center_y': round((min_y + max_y) / 2.0, 3),
        'center_z': round((min_z + max_z) / 2.0, 3),
        'size_x': round(max(1.0, min(200.0, (max_x - min_x) + 2.0 * pad)), 3),
        'size_y': round(max(1.0, min(200.0, (max_y - min_y) + 2.0 * pad)), 3),
        'size_z': round(max(1.0, min(200.0, (max_z - min_z) + 2.0 * pad)), 3),
    }


def _obabel_input_format(path: Path) -> str:
    name = path.name.lower()
    if name.endswith('.gz'):
        name = name[:-3]
    for ext, fmt in (('.pdbqt', 'pdbqt'), ('.pdb', 'pdb'), ('.sdf', 'sdf'), ('.mol2', 'mol2'), ('.mol', 'mol'), ('.cif', 'mmcif'), ('.mmcif', 'mmcif')):
        if name.endswith(ext):
            return fmt
    raise VinaPrepError(f'Unsupported structure extension for Open Babel conversion: {path.name}')



def _structure_has_hydrogens(path: Path) -> bool:
    """Return True if a PDB/SDF/MOL2/mmCIF structure already contains explicit hydrogens."""
    text = _read_structure_text(path)
    ext = path.name.lower()
    if ext.endswith(('.pdb', '.pdb.gz', '.pdbqt')):
        for line in text.splitlines():
            if line.startswith(('ATOM  ', 'HETATM')) and len(line) >= 16:
                elem = line[76:78].strip().upper() if len(line) >= 78 else ''
                aname = line[12:16].strip().upper()
                if elem in ('H', 'D', 'HD') or aname.startswith('H') or (len(aname) >= 2 and aname[0].isdigit() and aname[1] == 'H'):
                    return True
        return False
    if ext.endswith(('.sdf', '.sdf.gz', '.mol')):
        lines = text.splitlines()
        for line in lines[4:]:
            if line.startswith(('M  END', '$$$$')):
                break
            parts = line.split()
            if len(parts) >= 4 and parts[3] in ('H', 'D'):
                return True
        return False
    if ext.endswith('.mol2'):
        in_atoms = False
        for line in text.splitlines():
            s = line.strip()
            if s.startswith('@<TRIPOS>ATOM'):
                in_atoms = True
                continue
            if s.startswith('@<TRIPOS>'):
                in_atoms = False
                continue
            if in_atoms and s:
                parts = s.split()
                if len(parts) >= 6 and (parts[5].upper().startswith('H') or parts[1].upper().startswith('H')):
                    return True
        return False
    return True



def _sanitize_rigid_receptor_pdbqt(pdbqt_path: Path) -> None:
    """Keep only AutoDock Vina-safe records in a rigid receptor PDBQT."""
    allowed = ('ATOM  ', 'HETATM', 'TER', 'REMARK')
    kept = []
    seen_atom = False
    for line in pdbqt_path.read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith('ENDMDL') and seen_atom:
            break
        if line.startswith(allowed):
            if line.startswith(('ATOM  ', 'HETATM')):
                seen_atom = True
            kept.append(line)
    if seen_atom:
        pdbqt_path.write_text('\n'.join(kept) + '\n', encoding='utf-8')


def prepare_pdbqt_inputs(
    receptor_path: Path,
    ligand_path: Path,
    work_dir: Path,
    obabel_bin: str | Path,
) -> tuple[Path, Path]:
    """Convert receptor and ligand to PDBQT inside work_dir using Open Babel."""
    work_dir.mkdir(parents=True, exist_ok=True)
    rec_out = work_dir / 'receptor.pdbqt'
    lig_out = work_dir / 'ligand.pdbqt'

    if receptor_path.name.lower().endswith('.pdbqt'):
        shutil.copyfile(receptor_path, rec_out)
    else:
        fmt = _obabel_input_format(receptor_path)
        proc = subprocess.run(
            [str(obabel_bin), f'-i{fmt}', str(receptor_path), '-opdbqt', '-O', str(rec_out), '-xr', *([] if _structure_has_hydrogens(receptor_path) else ['-p', '7.4'])],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0 or not rec_out.is_file() or rec_out.stat().st_size == 0:
            raise VinaPrepError(f'Receptor PDBQT conversion failed: {(proc.stderr or proc.stdout).strip()[:300]}')

    _sanitize_rigid_receptor_pdbqt(rec_out)

    if ligand_path.name.lower().endswith('.pdbqt'):
        shutil.copyfile(ligand_path, lig_out)
    else:
        fmt = _obabel_input_format(ligand_path)
        proc = subprocess.run(
            [str(obabel_bin), f'-i{fmt}', str(ligand_path), '-opdbqt', '-O', str(lig_out), *([] if _structure_has_hydrogens(ligand_path) else ['-p', '7.4'])],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0 or not lig_out.is_file() or lig_out.stat().st_size == 0:
            raise VinaPrepError(f'Ligand PDBQT conversion failed: {(proc.stderr or proc.stdout).strip()[:300]}')

    return rec_out, lig_out


def build_vina_argv(
    binary: str | Path,
    job_dir: str | Path,
    receptor_pdbqt: Path,
    ligand_pdbqt: Path,
    out_pdbqt: Path,
    box: dict[str, float],
    *,
    exhaustiveness: int | None = None,
    num_modes: int | None = None,
    seed: int | None = None,
    cpu_threads: int | None = None,
    scoring: str | None = None,
    run_mode: str | None = None,
) -> list[str]:
    """Build and verify a closed-allowlist AutoDock Vina argument list."""
    argv = [
        str(binary),
        '--receptor', str(receptor_pdbqt),
        '--ligand', str(ligand_pdbqt),
        '--center_x', format_number(box['center_x']),
        '--center_y', format_number(box['center_y']),
        '--center_z', format_number(box['center_z']),
        '--size_x', format_number(box['size_x']),
        '--size_y', format_number(box['size_y']),
        '--size_z', format_number(box['size_z']),
    ]
    if exhaustiveness is not None:
        argv += ['--exhaustiveness', format_number(exhaustiveness)]
    if num_modes is not None:
        argv += ['--num_modes', format_number(num_modes)]
    if seed is not None:
        argv += ['--seed', format_number(seed)]
    if cpu_threads is not None:
        argv += ['--cpu', format_number(cpu_threads)]
    if scoring == 'vinardo':
        argv += ['--scoring', 'vinardo']
    if run_mode == 'minimize':
        argv += ['--local_only', '--out', str(out_pdbqt)]
    elif run_mode == 'score_only':
        argv += ['--score_only']
    else:
        argv += ['--out', str(out_pdbqt)]
    check_vina_argv(argv, binary, job_dir)
    return argv


def check_vina_argv(argv: list[str], binary: str | Path, job_dir: str | Path) -> None:
    """Defense-in-depth validator for Vina argument lists."""
    if not isinstance(argv, list) or not all(isinstance(item, str) for item in argv):
        raise CommandError('Argument list must contain only strings')
    if not argv or argv[0] != str(binary):
        raise CommandError('First argument must be the pinned Vina binary')
    root = str(Path(job_dir)) + '/'
    idx = 1
    while idx < len(argv):
        flag = argv[idx]
        if flag not in VINA_ALLOWED_FLAGS:
            raise CommandError(f'Vina flag not allowed: {flag}')
        if flag in VINA_BOOL_FLAGS:
            idx += 1
            continue
        if idx + 1 >= len(argv):
            raise CommandError('Flag without value')
        val = argv[idx + 1]
        if '\x00' in val:
            raise CommandError('Unsafe value')
        if flag in VINA_SIGNED_FLAGS:
            if not SIGNED_NUM_RE.match(val):
                raise CommandError('Unsafe coordinate value')
        elif val.startswith('-'):
            raise CommandError('Unsafe value')
        if flag in VINA_PATH_FLAGS and not val.startswith(root):
            raise CommandError('Path outside the job directory')
        idx += 2


def parse_vina_pdbqt_remarks(pdbqt_text: str) -> list[dict[str, float]]:
    """Extract per-pose (affinity, rmsd_lb, rmsd_ub) records from Vina PDBQT output."""
    scores: list[dict[str, float]] = []
    for line in pdbqt_text.splitlines():
        m = VINA_REMARK_RE.match(line.strip())
        if m:
            scores.append({
                'affinity': float(m.group(1)),
                'rmsd_lb': float(m.group(2)),
                'rmsd_ub': float(m.group(3)),
            })
    return scores


def inject_vina_sdf_properties(sdf_text: str, scores: list[dict[str, float]], engine_id: str = 'vina') -> str:
    """Attach standardized minimizedAffinity and Vina RMSD tags to each SDF record."""
    raw_records = [rec.strip('\r\n') for rec in sdf_text.split('$$$$') if rec.strip()]
    out_records = []
    for idx, rec in enumerate(raw_records):
        extra = []
        if idx < len(scores):
            sc = scores[idx]
            extra.append(f"> <minimizedAffinity>\n{sc['affinity']:.5f}\n")
            extra.append(f"> <Vina_RMSD_LB>\n{sc['rmsd_lb']:.3f}\n")
            extra.append(f"> <Vina_RMSD_UB>\n{sc['rmsd_ub']:.3f}\n")
        extra.append(f"> <Docking_Engine>\n{engine_id}\n")
        out_records.append(rec.rstrip() + '\n' + '\n'.join(extra) + '\n$$$$')
    return '\n'.join(out_records) + ('\n' if out_records else '')


REPAIR_WORKER = Path(__file__).resolve().parent / 'vina_repair_worker.py'


def vina_pdbqt_to_sdf_gz(
    pdbqt_path: Path,
    out_sdf_gz: Path,
    obabel_bin: str | Path,
    template_ligand: Path | None = None,
    rdkit_python: Path | None = None,
) -> int:
    """Convert Vina multi-model PDBQT poses to standard docked.sdf.gz with score tags.

    When rdkit_python and template_ligand are provided, restores exact bond orders,
    formal charges, and 3D hydrogens from the intact input ligand template.
    """
    if not pdbqt_path.is_file() or pdbqt_path.stat().st_size == 0:
        raise VinaPrepError('AutoDock Vina produced no docked poses')
    scores = parse_vina_pdbqt_remarks(pdbqt_path.read_text(encoding='utf-8', errors='replace'))
    tmp_sdf = pdbqt_path.with_suffix('.raw.sdf')
    repaired_sdf = pdbqt_path.with_suffix('.repaired.sdf')
    use_rdkit = (
        rdkit_python is not None
        and REPAIR_WORKER.is_file()
    )
    ob_cmd = [str(obabel_bin), '-ipdbqt', str(pdbqt_path), '-osdf', '-O', str(tmp_sdf)]
    if not use_rdkit:
        ob_cmd.append('-h')
    proc = subprocess.run(
        ob_cmd,
        capture_output=True, text=True, timeout=60, check=False,
    )
    if proc.returncode != 0 or not tmp_sdf.is_file() or tmp_sdf.stat().st_size == 0:
        raise VinaPrepError(f'Open Babel PDBQT->SDF conversion failed: {proc.stderr.strip()[:240]}')
    source_sdf = tmp_sdf
    if use_rdkit:
        rproc = subprocess.run(
            [str(rdkit_python), '-E', '-B', str(REPAIR_WORKER), (str(template_ligand) if (template_ligand is not None and Path(template_ligand).is_file()) else ''), str(tmp_sdf), str(repaired_sdf)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        if rproc.returncode == 0 and repaired_sdf.is_file() and repaired_sdf.stat().st_size > 0:
            source_sdf = repaired_sdf
        else:
            err_msg = (rproc.stderr or rproc.stdout or '').strip()[:300]
            if err_msg:
                import logging
                logging.getLogger(__name__).warning('vina_repair_worker fallback (rc=%s): %s', rproc.returncode, err_msg)
    enriched = inject_vina_sdf_properties(source_sdf.read_text(encoding='utf-8', errors='replace'), scores, engine_id='vina')
    out_sdf_gz.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out_sdf_gz, 'wb') as fh:
        fh.write(enriched.encode('utf-8'))
    for p in (tmp_sdf, repaired_sdf):
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass
    return len(scores)


def parse_vina_stdout_affinity(stdout_text: str) -> float | None:
    """Extract binding affinity (kcal/mol) printed by Vina --score_only."""
    for line in stdout_text.splitlines():
        m = VINA_STDOUT_AFFINITY_RE.search(line)
        if m:
            return float(m.group(1))
    return None


def vina_score_only_to_sdf_gz(
    ligand_pdbqt: Path,
    stdout_log: Path,
    out_sdf_gz: Path,
    obabel_bin: str | Path,
    *,
    template_ligand: Path | None = None,
    rdkit_python: str | Path | None = None,
) -> Path:
    """Package a Vina --score_only result into the standard RDKit-repaired docked.sdf.gz."""
    if not stdout_log.is_file():
        raise VinaPrepError('Vina stdout log missing for score_only result')
    affinity = parse_vina_stdout_affinity(stdout_log.read_text(encoding='utf-8', errors='replace'))
    if affinity is None:
        raise VinaPrepError('Could not parse Vina --score_only affinity from stdout')
    if not ligand_pdbqt.is_file():
        raise VinaPrepError('Prepared ligand PDBQT missing for score_only result')
    raw_pdbqt = ligand_pdbqt.read_text(encoding='utf-8', errors='replace')
    scored_pdbqt = ligand_pdbqt.parent / 'scored.pdbqt'
    scored_pdbqt.write_text(
        f'MODEL 1\nREMARK VINA RESULT: {affinity:.3f} 0.000 0.000\n{raw_pdbqt.rstrip()}\nENDMDL\n',
        encoding='utf-8',
    )
    return vina_pdbqt_to_sdf_gz(
        scored_pdbqt,
        out_sdf_gz,
        obabel_bin,
        template_ligand=template_ligand,
        rdkit_python=rdkit_python,
    )
