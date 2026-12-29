from __future__ import annotations

import csv
import io
import math
from typing import Any


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() in {"1", "true", "yes", "active", "hit", "pos", "positive"}
    return False


def normalize_screening_records(
    records: list[dict[str, Any]],
    *,
    score_key: str = "score",
    active_key: str = "is_active",
    lower_is_better: bool = True,
) -> list[dict[str, Any]]:
    """Normalize and sort virtual-screening records (best score first)."""
    cleaned: list[dict[str, Any]] = []
    for idx, rec in enumerate(records):
        raw_score = rec.get(score_key)
        if raw_score is None and score_key == "score":
            raw_score = rec.get("affinity_kcal_mol", rec.get("affinity", rec.get("cnn_score")))
        score = _to_float(raw_score)
        if score is None:
            continue
        lid = str(rec.get("ligand_id") or rec.get("id") or f"mol_{idx + 1}").strip()
        is_active = _to_bool(rec.get(active_key, rec.get("active", False)))
        cleaned.append(
            {
                "ligand_id": lid,
                "score": score,
                "is_active": is_active,
                "sort_val": score if lower_is_better else -score,
            }
        )

    cleaned.sort(key=lambda r: (r["sort_val"], r["ligand_id"].lower()))

    # Assign 1-indexed average ranks for tied scores so tie order never biases metrics
    n = len(cleaned)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and cleaned[j + 1]["sort_val"] == cleaned[i]["sort_val"]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            cleaned[k]["rank"] = avg_rank
        i = j + 1
    return cleaned


def compute_roc_curve(sorted_records: list[dict[str, Any]]) -> tuple[list[tuple[float, float]], float | None]:
    """Compute tie-aware ROC curve points (FPR, TPR) and trapezoidal ROC-AUC."""
    n_total = len(sorted_records)
    n_pos = sum(1 for r in sorted_records if r["is_active"])
    n_neg = n_total - n_pos
    if n_pos == 0 or n_neg == 0:
        return [(0.0, 0.0), (1.0, 1.0)], None

    points: list[tuple[float, float]] = [(0.0, 0.0)]
    tp = 0
    fp = 0
    i = 0
    while i < n_total:
        j = i
        while j + 1 < n_total and sorted_records[j + 1]["sort_val"] == sorted_records[i]["sort_val"]:
            j += 1
        for k in range(i, j + 1):
            if sorted_records[k]["is_active"]:
                tp += 1
            else:
                fp += 1
        points.append((fp / n_neg, tp / n_pos))
        i = j + 1

    auc = 0.0
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:]):
        auc += (x1 - x0) * (y0 + y1) / 2.0
    return points, max(0.0, min(1.0, auc))


def compute_bedroc(sorted_records: list[dict[str, Any]], alpha: float = 20.0) -> float | None:
    """Compute exact Truchon & Bayly (2007) BEDROC(alpha) with tie-averaged ranks."""
    n_total = len(sorted_records)
    active_ranks = [r["rank"] for r in sorted_records if r["is_active"]]
    n_pos = len(active_ranks)
    if n_pos == 0 or n_pos == n_total or alpha <= 0:
        return None

    ra = n_pos / n_total
    s = sum(math.exp(-alpha * (rank / n_total)) for rank in active_ranks)

    # Exact discrete RIE denominator and bounds (Truchon & Bayly, JCIM 2007)
    denom = (1.0 - math.exp(-alpha)) / (math.exp(alpha / n_total) - 1.0)
    rie = (s / n_pos) / (denom / n_total)

    s_max = sum(math.exp(-alpha * (k / n_total)) for k in range(1, n_pos + 1))
    s_min = sum(math.exp(-alpha * (k / n_total)) for k in range(n_total - n_pos + 1, n_total + 1))
    rie_max = (s_max / n_pos) / (denom / n_total)
    rie_min = (s_min / n_pos) / (denom / n_total)

    if math.isclose(rie_max, rie_min, abs_tol=1e-15):
        return None
    bedroc = (rie - rie_min) / (rie_max - rie_min)
    return max(0.0, min(1.0, bedroc))


def compute_enrichment_factor(sorted_records: list[dict[str, Any]], fraction: float) -> dict[str, Any]:
    """Compute Enrichment Factor EF_x at top fraction (e.g., 0.01 for EF1%, 0.05 for EF5%)."""
    n_total = len(sorted_records)
    n_pos = sum(1 for r in sorted_records if r["is_active"])
    if n_total == 0 or n_pos == 0 or fraction <= 0 or fraction > 1.0:
        return {
            "fraction": fraction,
            "top_n": 0,
            "hits": 0,
            "ef": None,
            "ef_max": None,
            "normalized_ef": None,
        }

    top_n = max(1, min(n_total, int(math.ceil(n_total * fraction))))

    # Tie-aware expected hits inside top_n
    hits = 0.0
    i = 0
    while i < n_total and i < top_n:
        j = i
        while j + 1 < n_total and sorted_records[j + 1]["sort_val"] == sorted_records[i]["sort_val"]:
            j += 1
        group_size = j - i + 1
        group_actives = sum(1 for k in range(i, j + 1) if sorted_records[k]["is_active"])
        if j < top_n:
            hits += group_actives
        else:
            slots = top_n - i
            hits += group_actives * (slots / group_size)
        i = j + 1

    base_rate = n_pos / n_total
    ef = (hits / top_n) / base_rate
    max_hits = min(top_n, n_pos)
    ef_max = (max_hits / top_n) / base_rate
    nef = (ef / ef_max) if ef_max > 0 else None
    return {
        "fraction": fraction,
        "top_n": top_n,
        "hits": round(hits, 4),
        "ef": ef,
        "ef_max": ef_max,
        "normalized_ef": nef,
    }


def evaluate_virtual_screening(
    records: list[dict[str, Any]],
    *,
    score_key: str = "score",
    active_key: str = "is_active",
    lower_is_better: bool = True,
    bedroc_alphas: tuple[float, ...] = (20.0, 80.5),
    ef_fractions: tuple[float, ...] = (0.01, 0.05, 0.10),
) -> dict[str, Any]:
    """Run full virtual-screening enrichment analysis."""
    ranked = normalize_screening_records(
        records, score_key=score_key, active_key=active_key, lower_is_better=lower_is_better
    )
    n_total = len(ranked)
    n_actives = sum(1 for r in ranked if r["is_active"])
    n_decoys = n_total - n_actives

    roc_points, roc_auc = compute_roc_curve(ranked)
    bedroc_map = {f"bedroc_{a:g}": compute_bedroc(ranked, alpha=a) for a in bedroc_alphas}
    ef_map = {f"ef_{int(round(f * 100))}pct": compute_enrichment_factor(ranked, f) for f in ef_fractions}

    return {
        "n_total": n_total,
        "n_actives": n_actives,
        "n_decoys": n_decoys,
        "active_fraction": (n_actives / n_total) if n_total else None,
        "lower_is_better": lower_is_better,
        "roc_auc": roc_auc,
        "roc_curve": roc_points,
        "bedroc": bedroc_map,
        "enrichment_factors": ef_map,
    }


def render_enrichment_summary_csv(summary: dict[str, Any]) -> str:
    """Serialize enrichment metrics into a single-table CSV for report bundles."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["metric", "value", "notes"])

    def fmt(v: float | None, digits: int = 4) -> str:
        return f"{v:.{digits}f}" if isinstance(v, (int, float)) and math.isfinite(v) else "NA"

    writer.writerow(["n_total", summary["n_total"], "Total scored molecules"])
    writer.writerow(["n_actives", summary["n_actives"], "Labeled active compounds"])
    writer.writerow(["n_decoys", summary["n_decoys"], "Labeled decoy compounds"])
    writer.writerow(["roc_auc", fmt(summary["roc_auc"]), "Trapezoidal ROC-AUC (tie-aware)"])
    for key, val in summary.get("bedroc", {}).items():
        writer.writerow([key, fmt(val), "Truchon & Bayly (2007) BEDROC"])
    for key, ef_obj in summary.get("enrichment_factors", {}).items():
        note = f"top_n={ef_obj['top_n']}, hits={ef_obj['hits']}, ef_max={fmt(ef_obj['ef_max'], 2)}"
        writer.writerow([key, fmt(ef_obj["ef"], 3), note])
    return buf.getvalue()


def build_roc_svg(summary: dict[str, Any], width: int = 560, height: int = 380) -> str:
    """Build publication-ready ROC curve SVG with diagonal random baseline and KPI callout."""
    pad_l, pad_r, pad_t, pad_b = 58, 24, 48, 52
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    roc_auc = summary.get("roc_auc")
    pts = summary.get("roc_curve") or [(0.0, 0.0), (1.0, 1.0)]

    if roc_auc is None:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
            f'<text x="{width/2}" y="{height/2}" text-anchor="middle" font-family="sans-serif" font-size="13" fill="#64748b">'
            f'Insufficient active/decoy labels to plot ROC curve</text></svg>'
        )

    def sx(x: float) -> float:
        return pad_l + x * pw

    def sy(y: float) -> float:
        return pad_t + ph - y * ph

    poly_pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in pts)
    area_pts = f"{sx(0.0):.1f},{sy(0.0):.1f} {poly_pts} {sx(1.0):.1f},{sy(0.0):.1f}"

    bedroc_20 = summary.get("bedroc", {}).get("bedroc_20")
    ef1 = summary.get("enrichment_factors", {}).get("ef_1pct", {}).get("ef")
    ef5 = summary.get("enrichment_factors", {}).get("ef_5pct", {}).get("ef")
    sub_parts = [f"AUC = {roc_auc:.3f}"]
    if bedroc_20 is not None:
        sub_parts.append(f"BEDROC(20) = {bedroc_20:.3f}")
    if ef1 is not None:
        sub_parts.append(f"EF1% = {ef1:.2f}")
    if ef5 is not None:
        sub_parts.append(f"EF5% = {ef5:.2f}")
    subtitle = " | ".join(sub_parts)

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
        f'<text x="{pad_l}" y="22" font-family="sans-serif" font-size="14" font-weight="700" fill="#0f172a">Virtual Screening ROC Curve</text>'
        f'<text x="{pad_l}" y="39" font-family="sans-serif" font-size="11" fill="#475569">{subtitle}</text>'
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>'
        f'<line x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{sx(1):.1f}" y2="{sy(1):.1f}" stroke="#94a3b8" stroke-width="1.2" stroke-dasharray="5,4"/>'
        f'<polygon points="{area_pts}" fill="#986021" fill-opacity="0.12"/>'
        f'<polyline fill="none" stroke="#986021" stroke-width="2.2" points="{poly_pts}"/>'
        f'<text x="{pad_l + pw/2}" y="{height - 14}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#334155">False Positive Rate (Decoy Fraction)</text>'
        f'<text x="18" y="{pad_t + ph/2}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#334155" transform="rotate(-90 18 {pad_t + ph/2})">True Positive Rate (Active Fraction)</text>'
        f'</svg>'
    )
