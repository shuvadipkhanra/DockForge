#!/usr/bin/env python3
"""Isolated AtomDockExplain worker for per-residue and per-atom energy attribution.

Invoked via subprocess using GNINA_STUDIO_ATOMDOCK_PYTHON (e.g. dock-exp conda env).
Accepts JSON payload on stdin and prints structured JSON to stdout.
"""
from __future__ import annotations

import sys as _df_sys
from pathlib import Path as _df_Path
_df_dir = str(_df_Path(__file__).resolve().parent)
if _df_dir not in _df_sys.path:
    _df_sys.path.insert(0, _df_dir)
from residue_ids import normalize_residue_record

import json
import os
import sys
import tempfile
from pathlib import Path


def _extract_sdf_block(text: str, pose_index: int = 1) -> str:
    blocks = [b for b in text.split("$$$$") if b.strip()]
    if not blocks:
        return ""
    idx = max(0, min(len(blocks) - 1, int(pose_index) - 1))
    return blocks[idx]


def _sdf_v2000_to_pdb(sdf_block: str, resname: str = "LIG") -> str:
    lines = sdf_block.splitlines()
    if len(lines) < 4:
        raise ValueError("Invalid SDF block: fewer than 4 lines.")
    counts = lines[3]
    if "V3000" in counts:
        atoms = []
        in_atom = False
        for ln in lines[4:]:
            s = ln.strip()
            if s.startswith("M  V30 BEGIN ATOM"):
                in_atom = True
                continue
            if s.startswith("M  V30 END ATOM"):
                break
            if in_atom and s.startswith("M  V30 "):
                parts = s.split()
                if len(parts) >= 7:
                    elem = parts[3].strip()[:2]
                    x, y, z = float(parts[4]), float(parts[5]), float(parts[6])
                    atoms.append((elem, x, y, z))
    else:
        try:
            n_atoms = int(counts[:3].strip())
        except ValueError:
            parts = counts.split()
            n_atoms = int(parts[0])
        atoms = []
        for ln in lines[4 : 4 + n_atoms]:
            if len(ln) < 34:
                continue
            x = float(ln[0:10].strip())
            y = float(ln[10:20].strip())
            z = float(ln[20:30].strip())
            elem = ln[31:34].strip().split()[0][:2]
            atoms.append((elem, x, y, z))
    if not atoms:
        raise ValueError("No 3D atoms parsed from SDF ligand.")
    elem_counts: dict[str, int] = {}
    pdb_lines = []
    for i, (elem, x, y, z) in enumerate(atoms, 1):
        el_clean = elem.capitalize() if len(elem) == 2 else elem.upper()
        elem_counts[el_clean] = elem_counts.get(el_clean, 0) + 1
        aname = f"{el_clean}{elem_counts[el_clean]}"[:4]
        name_field = f" {aname:<3s}" if len(aname) < 4 else f"{aname:<4s}"
        pdb_lines.append(
            f"HETATM{i:5d} {name_field} {resname:<3s} L   1    "
            f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {el_clean:>2s}"
        )
    pdb_lines.append("END")
    return "\n".join(pdb_lines) + "\n"


def _mol2_to_pdb(mol2_text: str, pose_index: int = 1, resname: str = "LIG") -> str:
    blocks = [b for b in mol2_text.split("@<TRIPOS>MOLECULE") if b.strip()]
    if not blocks:
        raise ValueError("Empty MOL2 ligand.")
    idx = max(0, min(len(blocks) - 1, int(pose_index) - 1))
    lines = blocks[idx].splitlines()
    atoms = []
    in_atom = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("@<TRIPOS>ATOM"):
            in_atom = True
            continue
        if s.startswith("@<TRIPOS>"):
            if in_atom:
                break
            continue
        if in_atom and s:
            parts = s.split()
            if len(parts) >= 6:
                aname = parts[1][:4]
                x, y, z = float(parts[2]), float(parts[3]), float(parts[4])
                elem = parts[5].split(".")[0][:2]
                atoms.append((aname, elem, x, y, z))
    if not atoms:
        raise ValueError("No 3D atoms parsed from MOL2 ligand.")
    pdb_lines = []
    for i, (aname, elem, x, y, z) in enumerate(atoms, 1):
        el_clean = elem.capitalize() if len(elem) == 2 else elem.upper()
        name_field = f" {aname:<3s}" if len(aname) < 4 else f"{aname:<4s}"
        pdb_lines.append(
            f"HETATM{i:5d} {name_field} {resname:<3s} L   1    "
            f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {el_clean:>2s}"
        )
    pdb_lines.append("END")
    return "\n".join(pdb_lines) + "\n"


def _safe_stem(name: str, fallback: str) -> str:
    raw = Path(str(name or "")).stem
    clean = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in raw).strip("._-")
    return (clean[:48] or fallback)


def _prepare_ligand_file(tmp_dir: Path, ligand_data: str, ligand_ext: str, pose_index: int, stem: str = "ligand") -> Path:
    ext = (ligand_ext or "sdf").lower().lstrip(".")
    if ext in ("pdb", "pdbqt"):
        out = tmp_dir / f"{stem}.{ext}"
        out.write_text(ligand_data, encoding="utf-8")
        return out
    if ext == "mol2":
        pdb_text = _mol2_to_pdb(ligand_data, pose_index=pose_index)
    else:
        block = _extract_sdf_block(ligand_data, pose_index=pose_index)
        pdb_text = _sdf_v2000_to_pdb(block)
    out = tmp_dir / f"{stem}.pdb"
    out.write_text(pdb_text, encoding="utf-8")
    return out


def run_atomdock_explain(payload: dict) -> dict:
    import atomdockexplain as ade

    rec_text = str(payload.get("receptor_pdb") or "")
    lig_text = str(payload.get("ligand_data") or "")
    lig_ext = str(payload.get("ligand_ext") or "sdf")
    pose_index = int(payload.get("pose_index") or 1)
    max_dist = payload.get("max_distance")
    max_dist_val = float(max_dist) if max_dist is not None else None
    include_html = bool(payload.get("include_html", False))
    title = str(payload.get("title") or f"DockForge Pose {pose_index}")

    if not rec_text.strip() or not lig_text.strip():
        raise ValueError("Both receptor_pdb and ligand_data are required.")

    with tempfile.TemporaryDirectory(prefix="dockforge_ade_") as td:
        tmp = Path(td)
        rec_stem = _safe_stem(payload.get("receptor_name"), "receptor")
        lig_stem = _safe_stem(payload.get("ligand_name"), "ligand")
        if lig_stem == rec_stem:
            lig_stem = f"{lig_stem}_lig"
        rec_ext = "pdbqt" if "ROOT" in rec_text or "TORSDOF" in rec_text else "pdb"
        rec_path = tmp / f"{rec_stem}.{rec_ext}"
        rec_path.write_text(rec_text, encoding="utf-8")
        lig_path = _prepare_ligand_file(tmp, lig_text, lig_ext, pose_index, stem=lig_stem)

        protein = ade.load_protein(str(rec_path))
        ligand = ade.load_ligand(str(lig_path))
        scored = ade.score_complex(ligand, protein, max_distance=max_dist_val)
        agg = ade.aggregate_energies(scored)
        agg_dict = agg.to_dict()

        # Sort residues most stabilizing (most negative energy) first
        by_res = sorted(
            [normalize_residue_record(r) if isinstance(r, dict) else r for r in (agg_dict.get("by_residue") or [])],
            key=lambda r: float(r.get("total_energy", 0.0)) if isinstance(r, dict) else 0.0,
        )
        by_atom = sorted(
            agg_dict.get("by_ligand_atom") or [],
            key=lambda a: float(a.get("total_energy", 0.0)),
        )

        report_html = None
        if include_html:
            html_path = tmp / "ade_report.html"
            ade.generate_report(scored, ligand, protein, str(html_path), title=title)
            if html_path.is_file():
                report_html = html_path.read_text(encoding="utf-8", errors="replace")

        return {
            "engine": "atomdockexplain",
            "version": getattr(ade, "__version__", "installed"),
            "pose_index": pose_index,
            "max_distance": max_dist_val,
            "summary": {
                "total_energy": agg_dict.get("total_energy", 0.0),
                "total_vdw": agg_dict.get("total_vdw", 0.0),
                "total_electrostatic": agg_dict.get("total_electrostatic", 0.0),
                "total_hbond": agg_dict.get("total_hbond", 0.0),
                "total_hydrophobic": agg_dict.get("total_hydrophobic", 0.0),
                "n_hbonds": int(getattr(scored, "n_hbonds", 0) or 0),
                "n_hydrophobic": int(getattr(scored, "n_hydrophobic", 0) or 0),
                "n_salt_bridges": int(getattr(scored, "n_salt_bridges", 0) or 0),
                "n_residues": len(by_res),
                "n_ligand_atoms": len(by_atom),
            },
            "by_residue": by_res,
            "by_ligand_atom": by_atom,
            "by_interaction_type": agg_dict.get("by_interaction_type") or [],
            "report_html": report_html,
        }


def main() -> None:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        out = run_atomdock_explain(payload)
        sys.stdout.write(json.dumps(out))
    except Exception as exc:
        sys.stderr.write(f"atomdock_worker error: {exc}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
