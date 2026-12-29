from __future__ import annotations

import csv
import io
import math
from typing import Any

POSEBUSTERS_CHECKS: tuple[str, ...] = (
    "mol_pred_loaded",
    "sanitization",
    "all_atoms_connected",
    "bond_lengths",
    "bond_angles",
    "internal_steric_clash",
    "aromatic_ring_flatness",
    "non_covalent_steric_clash",
)

BATCH_CSV_COLUMNS: tuple[str, ...] = (
    "pose_id",
    "ligand_id",
    "receptor_id",
    "engine",
    "rank",
    "affinity_kcal_mol",
    "cnn_score",
    "cnn_affinity",
    "rmsd_ref_a",
    "pb_pass_count",
    "pb_overall",
    *POSEBUSTERS_CHECKS,
)


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _to_bool_or_none(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if val == 1:
            return True
        if val == 0:
            return False
        return None
    if isinstance(val, str):
        norm = val.strip().lower()
        if norm in {"true", "pass", "passed", "ok", "yes", "1"}:
            return True
        if norm in {"false", "fail", "failed", "warn", "no", "0"}:
            return False
    return None


def _fmt_na(val: Any, digits: int = 3) -> str:
    if val is None:
        return "NA"
    if isinstance(val, bool):
        return "PASS" if val else "FAIL"
    if isinstance(val, float):
        return f"{val:.{digits}f}" if math.isfinite(val) else "NA"
    text = str(val).strip()
    return text if text else "NA"


def _extract_checks(pose: dict[str, Any]) -> dict[str, bool | None]:
    nested = pose.get("posebusters")
    checks_src: dict[str, Any] = {}
    if isinstance(nested, dict):
        if isinstance(nested.get("checks"), dict):
            checks_src.update(nested["checks"])
        checks_src.update({k: v for k, v in nested.items() if k != "checks"})
    if isinstance(pose.get("checks"), dict):
        checks_src.update(pose["checks"])
    for key in POSEBUSTERS_CHECKS:
        if key in pose and key not in checks_src:
            checks_src[key] = pose[key]

    return {key: _to_bool_or_none(checks_src.get(key)) for key in POSEBUSTERS_CHECKS}


def normalize_pose_rows(poses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx, pose in enumerate(poses):
        pose_id = str(pose.get("pose_id") or pose.get("id") or f"pose_{idx + 1}").strip()
        ligand_id = str(pose.get("ligand_id") or pose.get("ligand") or "default").strip()
        receptor_id = str(pose.get("receptor_id") or pose.get("receptor") or "receptor").strip()
        engine = str(pose.get("engine") or "unknown").strip()
        rank_num = _to_float(pose.get("rank"))
        rank_int = int(rank_num) if rank_num is not None and rank_num.is_integer() else None

        affinity = _to_float(
            pose.get("affinity_kcal_mol") if "affinity_kcal_mol" in pose else pose.get("affinity")
        )
        cnn_score = _to_float(pose.get("cnn_score"))
        cnn_affinity = _to_float(pose.get("cnn_affinity"))
        rmsd = _to_float(
            pose.get("rmsd_ref_a") if "rmsd_ref_a" in pose else pose.get("rmsd")
        )

        checks = _extract_checks(pose)
        known = [v for v in checks.values() if v is not None]
        if not known:
            pass_count: int | None = None
            overall: str | None = None
        else:
            pass_count = sum(1 for v in known if v is True)
            overall = (
                "PASS"
                if (len(known) == len(POSEBUSTERS_CHECKS) and pass_count == len(POSEBUSTERS_CHECKS))
                else "FAIL"
            )

        rows.append(
            {
                "pose_id": pose_id,
                "ligand_id": ligand_id,
                "receptor_id": receptor_id,
                "engine": engine,
                "rank": rank_int if rank_int is not None else rank_num,
                "affinity_kcal_mol": affinity,
                "cnn_score": cnn_score,
                "cnn_affinity": cnn_affinity,
                "rmsd_ref_a": rmsd,
                "pb_pass_count": pass_count,
                "pb_overall": overall,
                **checks,
            }
        )

    rows.sort(
        key=lambda r: (
            r["ligand_id"].lower(),
            r["rank"] if isinstance(r["rank"], (int, float)) and math.isfinite(r["rank"]) else float("inf"),
            r["pose_id"].lower(),
        )
    )
    return rows


def render_posebusters_batch_csv(poses: list[dict[str, Any]]) -> str:
    rows = normalize_pose_rows(poses)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(BATCH_CSV_COLUMNS)
    for r in rows:
        writer.writerow(
            [
                _fmt_na(r["pose_id"]),
                _fmt_na(r["ligand_id"]),
                _fmt_na(r["receptor_id"]),
                _fmt_na(r["engine"]),
                _fmt_na(r["rank"], digits=0),
                _fmt_na(r["affinity_kcal_mol"], digits=2),
                _fmt_na(r["cnn_score"], digits=3),
                _fmt_na(r["cnn_affinity"], digits=2),
                _fmt_na(r["rmsd_ref_a"], digits=2),
                _fmt_na(r["pb_pass_count"], digits=0),
                _fmt_na(r["pb_overall"]),
                *(_fmt_na(r[k]) for k in POSEBUSTERS_CHECKS),
            ]
        )
    return buf.getvalue()


def _pearson_r(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den > 0 else None


def _average_ranks(vals: list[float]) -> list[float]:
    indexed = sorted(enumerate(vals), key=lambda pair: pair[1])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def compute_batch_metrics(rows: list[dict[str, Any]], rmsd_cutoff_a: float = 2.0) -> dict[str, Any]:
    total = len(rows)
    pb_pass = sum(1 for r in rows if r["pb_overall"] == "PASS")
    pb_known = sum(1 for r in rows if r["pb_overall"] in {"PASS", "FAIL"})

    aff_cnn = [
        (r["affinity_kcal_mol"], r["cnn_score"])
        for r in rows
        if r["affinity_kcal_mol"] is not None and r["cnn_score"] is not None
    ]
    aff_cnn_r = _pearson_r([p[0] for p in aff_cnn], [p[1] for p in aff_cnn])

    rmsd_rows = [r for r in rows if r["rmsd_ref_a"] is not None]
    rmsd_vals = [r["rmsd_ref_a"] for r in rmsd_rows]
    paired = [
        (r["affinity_kcal_mol"], r["rmsd_ref_a"])
        for r in rmsd_rows
        if r["affinity_kcal_mol"] is not None
    ]
    rmsd_aff_r = _pearson_r([p[0] for p in paired], [p[1] for p in paired]) if len(paired) >= 2 else None
    rmsd_aff_rho = (
        _pearson_r(_average_ranks([p[0] for p in paired]), _average_ranks([p[1] for p in paired]))
        if len(paired) >= 2
        else None
    )

    by_ligand: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_ligand.setdefault(r["ligand_id"], []).append(r)

    top1_hits = 0
    top3_hits = 0
    lig_with_rmsd = 0
    for grp in by_ligand.values():
        ranked = [r for r in grp if r["rmsd_ref_a"] is not None]
        if not ranked:
            continue
        lig_with_rmsd += 1
        if ranked[0]["rmsd_ref_a"] <= rmsd_cutoff_a:
            top1_hits += 1
        if any(r["rmsd_ref_a"] <= rmsd_cutoff_a for r in ranked[:3]):
            top3_hits += 1

    return {
        "total_poses": total,
        "pb_pass_count": pb_pass,
        "pb_evaluated_count": pb_known,
        "pb_pass_rate": (pb_pass / pb_known) if pb_known else None,
        "affinity_cnn_pairs": len(aff_cnn),
        "affinity_cnn_pearson_r": aff_cnn_r,
        "rmsd_evaluated_count": len(rmsd_vals),
        "affinity_rmsd_pearson_r": rmsd_aff_r,
        "affinity_rmsd_spearman_rho": rmsd_aff_rho,
        "top1_rmsd_success_rate": (top1_hits / lig_with_rmsd) if lig_with_rmsd else None,
        "top3_rmsd_success_rate": (top3_hits / lig_with_rmsd) if lig_with_rmsd else None,
    }


def _color_for_status(status: str | None) -> str:
    if status == "PASS":
        return "#15803d"
    if status == "FAIL":
        return "#b91c1c"
    return "#64748b"


def build_affinity_vs_cnn_svg(poses: list[dict[str, Any]], width: int = 640, height: int = 360) -> str:
    rows = normalize_pose_rows(poses)
    pts = [r for r in rows if r["affinity_kcal_mol"] is not None and r["cnn_score"] is not None]
    pad_l, pad_r, pad_t, pad_b = 64, 24, 48, 52
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b

    if not pts:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
            f'<text x="{width/2}" y="{height/2}" text-anchor="middle" font-family="sans-serif" font-size="13" fill="#64748b">'
            f'No affinity vs. CNN score pairs available</text></svg>'
        )

    xs = [r["affinity_kcal_mol"] for r in pts]
    ys = [r["cnn_score"] for r in pts]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    x_span = (x_max - x_min) or 1.0
    y_span = (y_max - y_min) or 1.0

    def sx(v: float) -> float:
        return pad_l + ((v - x_min) / x_span) * pw

    def sy(v: float) -> float:
        return pad_t + ph - ((v - y_min) / y_span) * ph

    circles = [
        f'<circle cx="{sx(r["affinity_kcal_mol"]):.1f}" cy="{sy(r["cnn_score"]):.1f}" r="4.5" '
        f'fill="{_color_for_status(r["pb_overall"])}" fill-opacity="0.82" stroke="#0f172a" stroke-width="0.6"/>'
        for r in pts
    ]

    r_val = _pearson_r(xs, ys)
    r_txt = f"r = {r_val:.2f}" if r_val is not None else "r = NA"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
        f'<text x="{pad_l}" y="24" font-family="sans-serif" font-size="14" font-weight="700" fill="#0f172a">'
        f'Affinity vs. CNN Score (n={len(pts)}, {r_txt})</text>'
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>'
        f'{"".join(circles)}'
        f'<text x="{pad_l + pw/2}" y="{height - 14}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#334155">Affinity (kcal/mol)</text>'
        f'<text x="18" y="{pad_t + ph/2}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#334155" transform="rotate(-90 18 {pad_t + ph/2})">CNN Score</text>'
        f'</svg>'
    )


def build_affinity_vs_rmsd_svg(
    poses: list[dict[str, Any]], cutoff_a: float = 2.0, width: int = 640, height: int = 360
) -> str:
    rows = normalize_pose_rows(poses)
    pts = [r for r in rows if r["affinity_kcal_mol"] is not None and r["rmsd_ref_a"] is not None]
    pad_l, pad_r, pad_t, pad_b = 64, 24, 48, 52
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b

    if not pts:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
            f'<text x="{width/2}" y="{height/2}" text-anchor="middle" font-family="sans-serif" font-size="13" fill="#64748b">'
            f'No reference RMSD values available</text></svg>'
        )

    xs = [r["rmsd_ref_a"] for r in pts]
    ys = [r["affinity_kcal_mol"] for r in pts]
    x_min, x_max = 0.0, max(cutoff_a * 1.5, max(xs) * 1.1)
    y_min, y_max = min(ys), max(ys)
    x_span = (x_max - x_min) or 1.0
    y_span = (y_max - y_min) or 1.0

    def sx(v: float) -> float:
        return pad_l + ((v - x_min) / x_span) * pw

    def sy(v: float) -> float:
        return pad_t + ph - ((v - y_min) / y_span) * ph

    cut_x = sx(cutoff_a)
    circles = [
        f'<circle cx="{sx(r["rmsd_ref_a"]):.1f}" cy="{sy(r["affinity_kcal_mol"]):.1f}" r="4.5" '
        f'fill="{_color_for_status(r["pb_overall"])}" fill-opacity="0.82" stroke="#0f172a" stroke-width="0.6"/>'
        for r in pts
    ]

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
        f'<text x="{pad_l}" y="24" font-family="sans-serif" font-size="14" font-weight="700" fill="#0f172a">'
        f'Affinity vs. Reference RMSD (cutoff {cutoff_a:.1f} A)</text>'
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>'
        f'<line x1="{cut_x:.1f}" y1="{pad_t}" x2="{cut_x:.1f}" y2="{pad_t + ph}" stroke="#d97706" stroke-width="1.5" stroke-dasharray="5,4"/>'
        f'{"".join(circles)}'
        f'<text x="{pad_l + pw/2}" y="{height - 14}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#334155">RMSD to Reference (A)</text>'
        f'<text x="18" y="{pad_t + ph/2}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#334155" transform="rotate(-90 18 {pad_t + ph/2})">Affinity (kcal/mol)</text>'
        f'</svg>'
    )
