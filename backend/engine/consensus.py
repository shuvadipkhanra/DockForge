"""Scientifically validated multi-engine pose consensus and QC ranking.

Implements a 3-stage hierarchical protocol:
  Stage 0: Hard physical/chemical QC gate (negative empirical affinity, zero clashes).
  Stage 1: Engine-specific within-engine ordinal ranking (GNINA -> CNNscore; Vina -> affinity).
  Stage 2: Receptor-frame heavy-atom 3D RMSD clustering (<= 2.0 A consensus) +
           scale-free Reciprocal Rank Fusion (RRF) + Tier 1/2/3 confidence classification.
"""

from __future__ import annotations

import base64
import math
from typing import Any

RRF_K = 6.0
CONSENSUS_RMSD_THRESHOLD = 2.0
PARTIAL_RMSD_THRESHOLD = 4.0


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(str(val).strip())
        return num if math.isfinite(num) else None
    except (ValueError, TypeError):
        return None


def _to_int(val: Any) -> int | None:
    num = _to_float(val)
    return int(round(num)) if num is not None else None


def _get_field(row: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    norm = {
        "".join(ch for ch in str(k).lower() if ch.isalnum()): v
        for k, v in row.items()
    }
    for alias in aliases:
        if alias in norm and norm[alias] not in (None, ""):
            return norm[alias]
    return None


def _row_engine(row: dict[str, Any]) -> str:
    raw = str(_get_field(row, ("engine", "dockingengine")) or "").strip().lower()
    if raw in ("vina", "gnina", "smina"):
        return raw
    fname = str(_get_field(row, ("file", "filename", "posefile")) or "").lower()
    if "vina" in fname:
        return "vina"
    cnn = _to_float(_get_field(row, ("cnnscore",)))
    if cnn is not None:
        return "gnina"
    return "vina" if _to_float(_get_field(row, ("vinarmdslb", "vinarmsdlb"))) is not None else "gnina"


def _row_compound(row: dict[str, Any]) -> str:
    val = _get_field(
        row,
        (
            "lignumber",
            "lig",
            "ligid",
            "ligandnumber",
            "ligandid",
            "compoundid",
            "molid",
            "moleculeid",
            "molname",
            "moleculename",
            "compoundname",
            "name",
        ),
    )
    text = str(val or "").strip()
    return text or "ligand"


def parse_sdf_heavy_atoms(sdf_text: str) -> list[list[tuple[str, float, float, float]]]:
    """Parse heavy-atom (non-H) 3D coordinates per SDF record (V2000 & V3000)."""
    records = [r for r in sdf_text.split("$$$$") if r.strip()]
    parsed: list[list[tuple[str, float, float, float]]] = []
    for rec in records:
        lines = rec.splitlines()
        atoms: list[tuple[str, float, float, float]] = []
        if any("V3000" in ln for ln in lines[:6]):
            in_atom = False
            for ln in lines:
                s = ln.strip()
                if s == "M  V30 BEGIN ATOM":
                    in_atom = True
                    continue
                if s == "M  V30 END ATOM":
                    break
                if in_atom and s.startswith("M  V30 "):
                    parts = s[7:].split()
                    if len(parts) >= 5:
                        elem = parts[1].strip().upper()
                        if elem not in ("H", "D", "T"):
                            try:
                                atoms.append((elem, float(parts[2]), float(parts[3]), float(parts[4])))
                            except ValueError:
                                pass
        else:
            # Find V2000 counts line
            counts_idx = None
            n_atoms = 0
            for idx, ln in enumerate(lines[:10]):
                if "V2000" in ln or (idx == 3 and len(ln) >= 6):
                    try:
                        n_atoms = int(ln[:3].strip())
                        counts_idx = idx
                        break
                    except ValueError:
                        continue
            if counts_idx is not None and n_atoms > 0:
                for ln in lines[counts_idx + 1 : counts_idx + 1 + n_atoms]:
                    if len(ln) < 34:
                        continue
                    try:
                        x = float(ln[0:10].strip())
                        y = float(ln[10:20].strip())
                        z = float(ln[20:30].strip())
                        elem = ln[31:34].strip().upper()
                        if elem and elem not in ("H", "D", "T"):
                            atoms.append((elem, x, y, z))
                    except ValueError:
                        continue
        parsed.append(atoms)
    return parsed


def receptor_frame_heavy_rmsd(
    atoms_a: list[tuple[str, float, float, float]],
    atoms_b: list[tuple[str, float, float, float]],
) -> float | None:
    """Compute receptor-frame heavy-atom RMSD (no superposition).

    Uses exact atom order when element sequences match; otherwise uses
    nearest-neighbor element-matched Hungarian-like greedy pairing as a
    conservative fallback when atom ordering differs across engines.
    """
    if not atoms_a or not atoms_b or len(atoms_a) != len(atoms_b):
        return None
    elems_a = [a[0] for a in atoms_a]
    elems_b = [b[0] for b in atoms_b]
    if elems_a == elems_b:
        sq_sum = sum(
            (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2 + (a[3] - b[3]) ** 2
            for a, b in zip(atoms_a, atoms_b)
        )
        return math.sqrt(sq_sum / len(atoms_a))

    if sorted(elems_a) != sorted(elems_b):
        return None

    # Element-bucketed greedy nearest-neighbor pairing (handles reordered PDBQT/SDF atoms)
    used: set[int] = set()
    sq_sum = 0.0
    for ea, xa, ya, za in atoms_a:
        best_j = -1
        best_d2 = float("inf")
        for j, (eb, xb, yb, zb) in enumerate(atoms_b):
            if j in used or eb != ea:
                continue
            d2 = (xa - xb) ** 2 + (ya - yb) ** 2 + (za - zb) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_j = j
        if best_j < 0:
            return None
        used.add(best_j)
        sq_sum += best_d2
    return math.sqrt(sq_sum / len(atoms_a))


def rank_consensus_poses(
    rows: list[dict[str, Any]],
    sdf_files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the 3-stage scientific consensus protocol over docked pose rows."""
    # 1. Index 3D heavy-atom coordinates by (filename, 1-based record)
    coord_index: dict[tuple[str, int], list[tuple[str, float, float, float]]] = {}
    for item in sdf_files or []:
        fname = str(item.get("name") or "").strip()
        if not fname:
            continue
        sdf_text = item.get("sdf_text")
        if not sdf_text and item.get("data_base64"):
            try:
                sdf_text = base64.b64decode(item["data_base64"]).decode("utf-8", errors="replace")
            except Exception:
                sdf_text = ""
        if not sdf_text:
            continue
        for rec_idx, atoms in enumerate(parse_sdf_heavy_atoms(sdf_text), start=1):
            if atoms:
                coord_index[(fname, rec_idx)] = atoms

    # 2. Normalize pose entries and run Stage 0 Hard QC
    poses: list[dict[str, Any]] = []
    engines_seen: set[str] = set()
    for idx, r in enumerate(rows):
        eng = _row_engine(r)
        engines_seen.add(eng)
        compound = _row_compound(r)
        fname = str(_get_field(r, ("file", "filename", "posefile")) or "").strip()
        record = _to_int(_get_field(r, ("record", "recordindex", "recordnumber", "pose"))) or (idx + 1)
        affinity = _to_float(_get_field(r, ("affinitykcalmol", "minimizedaffinity", "affinity", "energy", "vinaaffinity")))
        cnn_score = _to_float(_get_field(r, ("cnnscore",)))
        cnn_aff = _to_float(_get_field(r, ("cnnaffinity",)))
        clashes = _to_int(_get_field(r, ("clashes", "stericclashes")))
        radicals = _to_int(_get_field(r, ("radicals", "radicalelectrons")))
        dir_contacts = _to_int(_get_field(r, ("directionalcontacts", "hbondcount"))) or 0

        qc_flags: list[str] = []
        if affinity is not None and affinity >= 0.0:
            qc_flags.append("non_negative_affinity")
        if clashes is not None and clashes > 0:
            qc_flags.append(f"steric_clashes:{clashes}")
        if radicals is not None and radicals > 0:
            qc_flags.append(f"radical_electrons:{radicals}")

        cnn_vs = (cnn_score * cnn_aff) if (cnn_score is not None and cnn_aff is not None) else None
        poses.append(
            {
                "row_index": idx,
                "compound": compound,
                "engine": eng,
                "file": fname,
                "record": record,
                "affinity": affinity,
                "cnn_score": cnn_score,
                "cnn_affinity": cnn_aff,
                "cnn_vs": cnn_vs,
                "clashes": clashes,
                "directional_contacts": dir_contacts,
                "qc_pass": len(qc_flags) == 0,
                "qc_flags": qc_flags,
                "atoms": coord_index.get((fname, record)),
                "engine_rank": None,
                "partner_rmsd": None,
                "partner_engine": None,
                "partner_file": None,
                "partner_record": None,
                "partner_rank": None,
                "rrf_score": 0.0,
                "tier": 3,
                "tier_label": "Low Confidence — Inspect Manually",
                "rationale": [],
            }
        )

    # 3. Stage 1: Engine-specific within-engine ordinal ranking
    by_comp_eng: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for p in poses:
        by_comp_eng.setdefault((p["compound"], p["engine"]), []).append(p)

    for (comp, eng), group in by_comp_eng.items():
        if eng == "gnina" and any(p["cnn_score"] is not None for p in group):
            group.sort(
                key=lambda p: (
                    0 if p["qc_pass"] else 1,
                    -(p["cnn_score"] if p["cnn_score"] is not None else -1.0),
                    -(p["cnn_vs"] if p["cnn_vs"] is not None else -1e9),
                    p["affinity"] if p["affinity"] is not None else 1e9,
                    p["record"],
                )
            )
        else:
            group.sort(
                key=lambda p: (
                    0 if p["qc_pass"] else 1,
                    p["affinity"] if p["affinity"] is not None else 1e9,
                    -p["directional_contacts"],
                    p["record"],
                )
            )
        for rank_i, p in enumerate(group, start=1):
            p["engine_rank"] = rank_i

    # 4. Stage 2: Cross-engine 3D RMSD matching + Reciprocal Rank Fusion + Confidence Tiers
    by_comp: dict[str, list[dict[str, Any]]] = {}
    for p in poses:
        by_comp.setdefault(p["compound"], []).append(p)

    multi_engine = len(engines_seen) >= 2
    recommended_list: list[dict[str, Any]] = []

    for comp, comp_poses in by_comp.items():
        comp_engines = {p["engine"] for p in comp_poses}
        is_multi_comp = len(comp_engines) >= 2

        for p in comp_poses:
            base_rrf = 1.0 / (RRF_K + float(p["engine_rank"] or 99))
            best_partner = None
            best_rmsd = None
            if is_multi_comp and p["atoms"]:
                for other in comp_poses:
                    if other["engine"] == p["engine"] or not other["atoms"]:
                        continue
                    rmsd = receptor_frame_heavy_rmsd(p["atoms"], other["atoms"])
                    if rmsd is not None and (best_rmsd is None or rmsd < best_rmsd):
                        best_rmsd = rmsd
                        best_partner = other

            if best_partner is not None and best_rmsd is not None:
                p["partner_rmsd"] = round(best_rmsd, 3)
                p["partner_engine"] = best_partner["engine"]
                p["partner_file"] = best_partner["file"]
                p["partner_record"] = best_partner["record"]
                p["partner_rank"] = best_partner["engine_rank"]
                partner_rrf = 1.0 / (RRF_K + float(best_partner["engine_rank"] or 99))
                if best_rmsd <= CONSENSUS_RMSD_THRESHOLD:
                    p["rrf_score"] = round(base_rrf + partner_rrf, 5)
                elif best_rmsd <= PARTIAL_RMSD_THRESHOLD:
                    p["rrf_score"] = round(base_rrf + 0.5 * partner_rrf, 5)
                else:
                    p["rrf_score"] = round(base_rrf, 5)
            else:
                p["rrf_score"] = round(base_rrf, 5)

            # Determine best available CNNscore on self or consensus partner
            eff_cnn = p["cnn_score"]
            if eff_cnn is None and best_partner is not None and best_rmsd is not None and best_rmsd <= CONSENSUS_RMSD_THRESHOLD:
                eff_cnn = best_partner.get("cnn_score")

            # Confidence Tier assignment
            rationale: list[str] = []
            if not p["qc_pass"]:
                p["tier"] = 3
                p["tier_label"] = "Low Confidence — QC Warning"
                rationale.append("Failed Stage 0 QC: " + ", ".join(p["qc_flags"]))
            elif (
                is_multi_comp
                and best_rmsd is not None
                and best_rmsd <= CONSENSUS_RMSD_THRESHOLD
                and (eff_cnn is None or eff_cnn >= 0.70)
                and (p["affinity"] is None or p["affinity"] < 0.0)
            ):
                p["tier"] = 1
                p["tier_label"] = "High Confidence — Consensus Validated"
                rationale.append(
                    f"Cross-engine 3D convergence: {best_rmsd:.2f} Å ({p['engine'].upper()} ↔ {best_partner['engine'].upper()} Pose #{best_partner['record']})"
                )
            elif is_multi_comp and best_rmsd is not None and best_rmsd <= PARTIAL_RMSD_THRESHOLD:
                p["tier"] = 2
                p["tier_label"] = "Moderate Confidence — Partial Agreement"
                rationale.append(
                    f"Partial cross-engine overlap: {best_rmsd:.2f} Å ({p['engine'].upper()} ↔ {best_partner['engine'].upper()} Pose #{best_partner['record']})"
                )
            elif (not is_multi_comp) and p["engine_rank"] == 1 and (eff_cnn is None or eff_cnn >= 0.50):
                p["tier"] = 2
                p["tier_label"] = "Moderate Confidence — Single-Engine Top Pose"
                rationale.append(f"Top-ranked pose in {p['engine'].upper()} (run a second engine for 3D consensus validation)")
            elif is_multi_comp and best_rmsd is None and p["engine_rank"] == 1:
                p["tier"] = 2
                p["tier_label"] = "Moderate Confidence — Rank Consensus (No 3D RMSD)"
                rationale.append("Multi-engine rank available; load SDF coordinates to enable 3D RMSD consensus")
            else:
                p["tier"] = 3
                p["tier_label"] = "Low Confidence — Inspect Manually"
                if best_rmsd is not None and best_rmsd > PARTIAL_RMSD_THRESHOLD:
                    rationale.append(f"Cross-engine binding modes diverge ({best_rmsd:.2f} Å > 4.0 Å)")

            if p["qc_pass"]:
                rationale.append("Stage 0 QC passed (negative affinity, no flagged clashes/radicals)")
            if p["cnn_score"] is not None:
                rationale.append(f"GNINA CNNscore {p['cnn_score']:.3f}" + (f" · CNNaffinity {p['cnn_affinity']:.2f}" if p["cnn_affinity"] is not None else ""))
            if p["affinity"] is not None:
                rationale.append(f"Empirical affinity {p['affinity']:.2f} kcal/mol")
            p["rationale"] = rationale

        # Pick winning pose for this compound
        comp_poses_sorted = sorted(
            comp_poses,
            key=lambda p: (
                0 if p["qc_pass"] else 1,
                p["tier"],
                -p["rrf_score"],
                p["partner_rmsd"] if p["partner_rmsd"] is not None else 999.0,
                -(p["cnn_score"] if p["cnn_score"] is not None else -1.0),
                p["affinity"] if p["affinity"] is not None else 1e9,
                p["record"],
            ),
        )
        winner = comp_poses_sorted[0]
        recommended_list.append({k: v for k, v in winner.items() if k != "atoms"})

    recommended_list.sort(key=lambda p: (p["tier"], -p["rrf_score"], p["affinity"] if p["affinity"] is not None else 1e9))
    rankings_out = [{k: v for k, v in p.items() if k != "atoms"} for p in poses]

    return {
        "protocol_version": "consensus-v1",
        "multi_engine": multi_engine,
        "engines": sorted(engines_seen),
        "recommended": recommended_list[0] if recommended_list else None,
        "by_compound": recommended_list,
        "rankings": rankings_out,
    }
