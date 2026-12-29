from __future__ import annotations

import csv
import io
import math
import statistics
from typing import Any

_WATER_RESNAMES = {"HOH", "WAT", "DOD"}


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _to_int(val: Any) -> int | None:
    f = _to_float(val)
    if f is None:
        return None
    return int(round(f))


def _fmt_na(val: Any, digits: int = 2) -> str:
    if val is None:
        return "NA"
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        return f"{val:.{digits}f}" if math.isfinite(val) else "NA"
    text = str(val).strip()
    return text if text else "NA"


def _dist3d(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def extract_pocket_waters_from_pdb(
    pdb_text: str,
    center: tuple[float, float, float],
    radius_a: float = 5.0,
) -> list[dict[str, Any]]:
    """Extract water oxygen coordinates within `radius_a` of `center` from an aligned PDB."""
    waters: list[dict[str, Any]] = []
    seen_res: set[str] = set()
    for line in (pdb_text or "").splitlines():
        rec = line[:6].strip()
        if rec != "HETATM" or len(line) < 54:
            continue
        resname = line[17:20].strip().upper()
        if resname not in _WATER_RESNAMES:
            continue
        atom_name = line[12:16].strip().upper()
        elem = line[76:78].strip().upper() if len(line) >= 78 else ""
        if elem and elem != "O":
            continue
        if not elem and not atom_name.startswith("O"):
            continue
        alt = line[16:17].strip()
        if alt not in ("", "A", "1"):
            continue
        chain = (line[21:22].strip() or "A")
        resseq = line[22:26].strip()
        icode = line[26:27].strip()
        wid = f"{chain}:{resname}:{resseq}{icode}"
        if wid in seen_res:
            continue
        try:
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except ValueError:
            continue
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            continue
        d = _dist3d((x, y, z), center)
        if d <= radius_a:
            seen_res.add(wid)
            waters.append({"id": wid, "x": x, "y": y, "z": z, "dist_to_center_a": round(d, 3)})
    return waters


def cluster_conserved_waters(
    member_waters: dict[str, list[dict[str, Any]]],
    *,
    distance_cutoff_a: float = 1.5,
    min_conservation_pct: float = 50.0,
) -> list[dict[str, Any]]:
    """Cluster aligned pocket waters across ensemble members (at most one water per member per cluster)."""
    total_members = len(member_waters)
    if total_members == 0:
        return []

    clusters: list[dict[str, Any]] = []
    for member_id in sorted(member_waters.keys()):
        raw_list = member_waters.get(member_id) or []
        valid_waters: list[dict[str, Any]] = []
        for idx, w in enumerate(raw_list):
            x, y, z = _to_float(w.get("x")), _to_float(w.get("y")), _to_float(w.get("z"))
            if x is None or y is None or z is None:
                continue
            wid = str(w.get("id") or f"HOH_{idx + 1}").strip()
            valid_waters.append({"member_id": member_id, "water_id": wid, "xyz": (x, y, z)})

        for w in valid_waters:
            best_cluster = None
            best_dist = distance_cutoff_a + 1e-9
            for cl in clusters:
                if member_id in cl["member_set"]:
                    continue
                d = _dist3d(w["xyz"], cl["centroid"])
                if d <= distance_cutoff_a and d < best_dist:
                    best_dist = d
                    best_cluster = cl
            if best_cluster is not None:
                best_cluster["items"].append(w)
                best_cluster["member_set"].add(member_id)
                n = len(best_cluster["items"])
                best_cluster["centroid"] = (
                    sum(it["xyz"][0] for it in best_cluster["items"]) / n,
                    sum(it["xyz"][1] for it in best_cluster["items"]) / n,
                    sum(it["xyz"][2] for it in best_cluster["items"]) / n,
                )
            else:
                clusters.append(
                    {
                        "centroid": w["xyz"],
                        "items": [w],
                        "member_set": {member_id},
                    }
                )

    out: list[dict[str, Any]] = []
    clusters.sort(key=lambda c: (-len(c["items"]), c["centroid"][0], c["centroid"][1], c["centroid"][2]))
    for idx, cl in enumerate(clusters, start=1):
        cx, cy, cz = cl["centroid"]
        dists = [_dist3d(it["xyz"], (cx, cy, cz)) for it in cl["items"]]
        member_count = len(cl["items"])
        cons_pct = (member_count / total_members) * 100.0
        members_list = sorted(
            [
                {
                    "member_id": it["member_id"],
                    "water_id": it["water_id"],
                    "dist_a": round(_dist3d(it["xyz"], (cx, cy, cz)), 3),
                }
                for it in cl["items"]
            ],
            key=lambda m: m["member_id"],
        )
        out.append(
            {
                "cluster_id": f"CW{idx}",
                "centroid": {"x": round(cx, 3), "y": round(cy, 3), "z": round(cz, 3)},
                "member_count": member_count,
                "total_members": total_members,
                "conservation_pct": round(cons_pct, 1),
                "is_conserved": cons_pct >= min_conservation_pct and member_count >= 2,
                "mean_dist_a": round(sum(dists) / len(dists), 3) if dists else 0.0,
                "max_dist_a": round(max(dists), 3) if dists else 0.0,
                "members": members_list,
            }
        )
    return out


def _stats(vals: list[float]) -> dict[str, float | None]:
    if not vals:
        return {"min": None, "mean": None, "median": None, "std": None, "max": None}
    return {
        "min": round(min(vals), 3),
        "mean": round(sum(vals) / len(vals), 3),
        "median": round(statistics.median(vals), 3),
        "std": round(statistics.stdev(vals), 3) if len(vals) >= 2 else 0.0,
        "max": round(max(vals), 3),
    }


def evaluate_ensemble_qc(
    members: list[dict[str, Any]],
    *,
    rmsd_cutoff_a: float = 2.0,
    water_distance_cutoff_a: float = 1.5,
    min_water_conservation_pct: float = 50.0,
) -> dict[str, Any]:
    """Aggregate pocket-level clash, RMSD, affinity, and conserved-water QC across ensemble/cross-docking runs."""
    normalized: list[dict[str, Any]] = []
    water_map: dict[str, list[dict[str, Any]]] = {}

    for idx, m in enumerate(members):
        receptor_id = str(m.get("receptor_id") or m.get("receptor") or f"rec_{idx + 1}").strip()
        ligand_id = str(m.get("ligand_id") or m.get("ligand") or "default").strip()
        member_id = str(m.get("member_id") or m.get("id") or f"{receptor_id}__{ligand_id}").strip()

        affinity = _to_float(m.get("affinity_kcal_mol") if "affinity_kcal_mol" in m else m.get("affinity"))
        cnn_score = _to_float(m.get("cnn_score"))
        pose_rmsd = _to_float(m.get("rmsd_ref_a") if "rmsd_ref_a" in m else m.get("rmsd"))
        pocket_rmsd = _to_float(m.get("pocket_rmsd_a"))

        raw_clash = m.get("pocket_clash_count")
        if raw_clash is None:
            raw_clash = m.get("clash_count")
        clash_count = _to_int(raw_clash)
        if clash_count is None and isinstance(m.get("non_covalent_steric_clash"), bool):
            clash_count = 0 if m["non_covalent_steric_clash"] else 1

        waters = m.get("waters")
        if isinstance(waters, list):
            water_map[receptor_id] = waters

        normalized.append(
            {
                "member_id": member_id,
                "receptor_id": receptor_id,
                "ligand_id": ligand_id,
                "affinity_kcal_mol": affinity,
                "cnn_score": cnn_score,
                "rmsd_ref_a": pose_rmsd,
                "pocket_rmsd_a": pocket_rmsd,
                "pocket_clash_count": clash_count,
                "water_count": len(waters) if isinstance(waters, list) else None,
            }
        )

    normalized.sort(key=lambda r: (r["ligand_id"].lower(), r["receptor_id"].lower(), r["member_id"].lower()))

    aff_vals = [r["affinity_kcal_mol"] for r in normalized if r["affinity_kcal_mol"] is not None]
    rmsd_vals = [r["rmsd_ref_a"] for r in normalized if r["rmsd_ref_a"] is not None]
    pocket_rmsd_vals = [r["pocket_rmsd_a"] for r in normalized if r["pocket_rmsd_a"] is not None]
    clash_vals = [r["pocket_clash_count"] for r in normalized if r["pocket_clash_count"] is not None]

    clash_free = sum(1 for c in clash_vals if c == 0)
    within_cutoff = sum(1 for v in rmsd_vals if v <= rmsd_cutoff_a)

    water_clusters = cluster_conserved_waters(
        water_map,
        distance_cutoff_a=water_distance_cutoff_a,
        min_conservation_pct=min_water_conservation_pct,
    )
    conserved_waters = [c for c in water_clusters if c["is_conserved"]]

    by_ligand: dict[str, list[dict[str, Any]]] = {}
    for r in normalized:
        by_ligand.setdefault(r["ligand_id"], []).append(r)

    ligand_consensus: list[dict[str, Any]] = []
    for lig_id, grp in sorted(by_ligand.items(), key=lambda kv: kv[0].lower()):
        g_aff = [r["affinity_kcal_mol"] for r in grp if r["affinity_kcal_mol"] is not None]
        g_rmsd = [r["rmsd_ref_a"] for r in grp if r["rmsd_ref_a"] is not None]
        g_clash = [r["pocket_clash_count"] for r in grp if r["pocket_clash_count"] is not None]

        best_row = min(
            (r for r in grp if r["affinity_kcal_mol"] is not None),
            key=lambda r: r["affinity_kcal_mol"],
            default=None,
        )
        rmsd_spread = round(max(g_rmsd) - min(g_rmsd), 3) if len(g_rmsd) >= 2 else (0.0 if len(g_rmsd) == 1 else None)
        clash_free_n = sum(1 for c in g_clash if c == 0)

        if g_clash and clash_free_n < len(g_clash):
            status = "CLASH_RISK"
        elif g_rmsd and max(g_rmsd) > rmsd_cutoff_a:
            status = "VARIABLE"
        elif g_aff or g_rmsd:
            status = "CONSISTENT"
        else:
            status = "INCOMPLETE"

        ligand_consensus.append(
            {
                "ligand_id": lig_id,
                "receptor_count": len(grp),
                "best_receptor": best_row["receptor_id"] if best_row else None,
                "best_affinity_kcal_mol": round(best_row["affinity_kcal_mol"], 3) if best_row else None,
                "mean_affinity_kcal_mol": round(sum(g_aff) / len(g_aff), 3) if g_aff else None,
                "mean_rmsd_a": round(sum(g_rmsd) / len(g_rmsd), 3) if g_rmsd else None,
                "rmsd_spread_a": rmsd_spread,
                "clash_free_receptors": clash_free_n if g_clash else None,
                "evaluated_clash_receptors": len(g_clash),
                "consensus_status": status,
            }
        )

    return {
        "n_members": len(normalized),
        "n_receptors": len({r["receptor_id"] for r in normalized}),
        "n_ligands": len(by_ligand),
        "rmsd_cutoff_a": rmsd_cutoff_a,
        "affinity_stats": _stats(aff_vals),
        "pose_rmsd_stats": _stats(rmsd_vals),
        "pose_rmsd_within_cutoff_pct": round((within_cutoff / len(rmsd_vals)) * 100.0, 1) if rmsd_vals else None,
        "pocket_rmsd_stats": _stats(pocket_rmsd_vals),
        "clash_summary": {
            "evaluated": len(clash_vals),
            "clash_free_count": clash_free,
            "clash_free_pct": round((clash_free / len(clash_vals)) * 100.0, 1) if clash_vals else None,
            "total_clashes": sum(clash_vals),
        },
        "water_summary": {
            "receptors_with_waters": len(water_map),
            "total_clusters": len(water_clusters),
            "conserved_count": len(conserved_waters),
            "distance_cutoff_a": water_distance_cutoff_a,
            "min_conservation_pct": min_water_conservation_pct,
        },
        "conserved_waters": water_clusters,
        "ligand_consensus": ligand_consensus,
        "members": normalized,
    }


def render_ensemble_qc_csv(summary: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "member_id",
            "receptor_id",
            "ligand_id",
            "affinity_kcal_mol",
            "cnn_score",
            "rmsd_ref_a",
            "pocket_rmsd_a",
            "pocket_clash_count",
            "water_count",
        ]
    )
    for r in summary.get("members", []):
        writer.writerow(
            [
                _fmt_na(r["member_id"]),
                _fmt_na(r["receptor_id"]),
                _fmt_na(r["ligand_id"]),
                _fmt_na(r["affinity_kcal_mol"], 2),
                _fmt_na(r["cnn_score"], 3),
                _fmt_na(r["rmsd_ref_a"], 2),
                _fmt_na(r["pocket_rmsd_a"], 2),
                _fmt_na(r["pocket_clash_count"], 0),
                _fmt_na(r["water_count"], 0),
            ]
        )
    return buf.getvalue()


def render_conserved_waters_csv(summary: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "cluster_id",
            "x",
            "y",
            "z",
            "member_count",
            "total_members",
            "conservation_pct",
            "is_conserved",
            "mean_dist_a",
            "max_dist_a",
        ]
    )
    for c in summary.get("conserved_waters", []):
        cent = c["centroid"]
        writer.writerow(
            [
                c["cluster_id"],
                _fmt_na(cent["x"], 3),
                _fmt_na(cent["y"], 3),
                _fmt_na(cent["z"], 3),
                c["member_count"],
                c["total_members"],
                _fmt_na(c["conservation_pct"], 1),
                "TRUE" if c["is_conserved"] else "FALSE",
                _fmt_na(c["mean_dist_a"], 3),
                _fmt_na(c["max_dist_a"], 3),
            ]
        )
    return buf.getvalue()


def build_ensemble_qc_svg(summary: dict[str, Any], width: int = 640, height: int = 340) -> str:
    """Plot per-member affinity bars colored by pocket clash / RMSD status."""
    members = [m for m in summary.get("members", []) if m.get("affinity_kcal_mol") is not None]
    if not members:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
            f'<text x="{width/2}" y="{height/2}" text-anchor="middle" font-family="sans-serif" font-size="13" fill="#64748b">'
            f'No ensemble affinity records available</text></svg>'
        )

    cutoff = float(summary.get("rmsd_cutoff_a") or 2.0)
    pad_l, pad_r, pad_t, pad_b = 128, 36, 48, 38
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    max_mag = max(abs(m["affinity_kcal_mol"]) for m in members) or 1.0
    row_h = ph / max(1, len(members))
    bar_h = max(8.0, min(24.0, row_h * 0.65))

    bars: list[str] = []
    for idx, m in enumerate(members):
        cy = pad_t + idx * row_h + row_h / 2.0
        bw = (abs(m["affinity_kcal_mol"]) / max_mag) * pw
        clash = m.get("pocket_clash_count")
        rmsd = m.get("rmsd_ref_a")
        if clash is not None and clash > 0:
            col = "#b91c1c"
        elif rmsd is not None and rmsd > cutoff:
            col = "#d97706"
        else:
            col = "#15803d"
        lbl = f'{m["receptor_id"]} ({m["ligand_id"]})'[:18]
        bars.append(
            f'<text x="{pad_l - 8}" y="{cy + 4:.1f}" text-anchor="end" font-family="sans-serif" font-size="10.5" fill="#334155">{lbl}</text>'
            f'<rect x="{pad_l}" y="{cy - bar_h/2:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" rx="3" fill="{col}" fill-opacity="0.86"/>'
            f'<text x="{pad_l + bw + 5:.1f}" y="{cy + 4:.1f}" font-family="sans-serif" font-size="10" fill="#0f172a">{m["affinity_kcal_mol"]:.2f}</text>'
        )

    cw = summary.get("water_summary", {}).get("conserved_count", 0)
    subtitle = f"Members: {len(members)} | Conserved Waters: {cw} | Green=Clean, Amber=RMSD>{cutoff:.1f}A, Red=Clash"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
        f'<text x="{pad_l}" y="22" font-family="sans-serif" font-size="14" font-weight="700" fill="#0f172a">Ensemble / Cross-Docking QC</text>'
        f'<text x="{pad_l}" y="38" font-family="sans-serif" font-size="10.5" fill="#475569">{subtitle}</text>'
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>'
        f'{"".join(bars)}'
        f'<text x="{pad_l + pw/2}" y="{height - 10}" text-anchor="middle" font-family="sans-serif" font-size="11.5" fill="#334155">|Affinity| (kcal/mol)</text>'
        f'</svg>'
    )
