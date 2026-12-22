#!/usr/bin/env python3
"""Publication-grade statistical analysis for DockForge benchmark_summary.csv.

Computes per-engine summaries, Auto-Calibration rescue rates, exact McNemar test,
paired Wilcoxon signed-rank test, Cliff's delta effect size, and bootstrap 95% CIs.
"""
from __future__ import annotations

import csv
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

try:
    from scipy.stats import wilcoxon as _scipy_wilcoxon
except Exception:
    _scipy_wilcoxon = None

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "benchmark_results_full" / "benchmark_summary.csv"
OUT_JSON = ROOT / "benchmark_results_full" / "benchmark_stats.json"
OUT_MD = ROOT / "benchmark_results_full" / "benchmark_stats_summary.md"


def _to_float(val: str) -> float | None:
    try:
        x = float(val)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _to_bool(val: str) -> bool:
    return str(val).strip().lower() in ("true", "1", "yes")


def _quantile(vals: list[float], q: float) -> float:
    s = sorted(vals)
    if not s:
        return float("nan")
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _exact_mcnemar_p(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value via binomial(n=b+c, p=0.5)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2.0 ** n)
    return min(1.0, 2.0 * tail)


def _wilcoxon_signed_rank(diffs: list[float]) -> dict:
    """Two-sided Wilcoxon signed-rank test (uses SciPy if available, else exact sign-rank)."""
    nz = [d for d in diffs if abs(d) > 1e-12]
    n = len(nz)
    if n == 0:
        return {"n_nonzero": 0, "statistic": 0.0, "p_value": 1.0, "method": "trivial"}

    if _scipy_wilcoxon is not None:
        res = _scipy_wilcoxon(nz, zero_method="wilcox", alternative="two-sided")
        return {
            "n_nonzero": n,
            "statistic": round(float(res.statistic), 4),
            "p_value": round(float(res.pvalue), 6),
            "method": "scipy.stats.wilcoxon",
        }

    # Pure-Python exact enumeration for n <= 20 (normal approx otherwise)
    abs_vals = sorted((abs(d), i) for i, d in enumerate(nz))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(abs_vals[j + 1][0] - abs_vals[i][0]) <= 1e-12:
            j += 1
        avg_r = (i + j + 2) / 2.0
        for t in range(i, j + 1):
            ranks[abs_vals[t][1]] = avg_r
        i = j + 1

    w_pos = sum(r for d, r in zip(nz, ranks) if d > 0)
    w_neg = sum(r for d, r in zip(nz, ranks) if d < 0)
    w_stat = min(w_pos, w_neg)

    if n <= 20:
        total = 1 << n
        extreme = 0
        for mask in range(total):
            s_pos = sum(ranks[bit] for bit in range(n) if (mask >> bit) & 1)
            s_min = min(s_pos, sum(ranks) - s_pos)
            if s_min <= w_stat + 1e-12:
                extreme += 1
        p_val = min(1.0, extreme / total)
        method = "exact_enumeration"
    else:
        mean_w = n * (n + 1) / 4.0
        sd_w = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0)
        z = (w_stat - mean_w) / sd_w if sd_w > 0 else 0.0
        p_val = math.erfc(abs(z) / math.sqrt(2.0))
        method = "normal_approx"

    return {
        "n_nonzero": n,
        "statistic": round(w_stat, 4),
        "p_value": round(p_val, 6),
        "method": method,
    }


def _cliffs_delta(x: list[float], y: list[float]) -> dict:
    """Non-parametric Cliff's delta effect size: P(X > Y) - P(X < Y)."""
    gt = lt = 0
    for a in x:
        for b in y:
            if a > b:
                gt += 1
            elif a < b:
                lt += 1
    denom = len(x) * len(y)
    delta = (gt - lt) / denom if denom else 0.0
    ad = abs(delta)
    if ad < 0.147:
        mag = "negligible"
    elif ad < 0.33:
        mag = "small"
    elif ad < 0.474:
        mag = "medium"
    else:
        mag = "large"
    return {"delta": round(delta, 4), "magnitude": mag}


def _bootstrap_ci(vals: list[float], fn, n_boot: int = 10000, seed: int = 42) -> list[float]:
    rng = random.Random(seed)
    n = len(vals)
    if n == 0:
        return [float("nan"), float("nan")]
    boots = [fn([vals[rng.randrange(n)] for _ in range(n)]) for _ in range(n_boot)]
    boots.sort()
    return [round(boots[int(0.025 * n_boot)], 4), round(boots[int(0.975 * n_boot)], 4)]


def _summarize_engine(rows: list[dict]) -> dict:
    n = len(rows)
    passed = [r for r in rows if r["status"] == "passed"]
    r1_passed = [r for r in passed if int(r["rungs_run"]) == 1]
    rescued = [r for r in passed if int(r["rungs_run"]) > 1]

    top1 = [_to_float(r["top1_rmsd"]) for r in rows]
    top1 = [x for x in top1 if x is not None]
    best = [_to_float(r["best_rmsd"]) for r in rows]
    best = [x for x in best if x is not None]
    rt = [_to_float(r["runtime_s"]) for r in rows]
    rt = [x for x in rt if x is not None]

    pb_ok = sum(1 for r in rows if _to_bool(r["pb_valid"]))
    clash_free = sum(1 for r in rows if int(float(r["clashes"] or 0)) == 0)
    chiral_ok = sum(1 for r in rows if _to_bool(r["chirality_ok"]))

    pass_ci = _wilson_ci(len(passed), n)
    r1_ci = _wilson_ci(len(r1_passed), n)

    return {
        "n_targets": n,
        "passed": len(passed),
        "pass_rate_pct": round(100.0 * len(passed) / n, 1),
        "pass_rate_wilson_ci95_pct": [round(100.0 * pass_ci[0], 1), round(100.0 * pass_ci[1], 1)],
        "rung1_passed": len(r1_passed),
        "rung1_pass_rate_pct": round(100.0 * len(r1_passed) / n, 1),
        "rung1_wilson_ci95_pct": [round(100.0 * r1_ci[0], 1), round(100.0 * r1_ci[1], 1)],
        "autocal_rescued": len(rescued),
        "autocal_rescued_pdbs": [r["pdb_id"] for r in rescued],
        "failed_pdbs": [r["pdb_id"] for r in rows if r["status"] != "passed"],
        "winning_rungs": dict(Counter(r["winning_rung"] for r in rows)),
        "top1_rmsd": {
            "median": round(statistics.median(top1), 3),
            "iqr": [round(_quantile(top1, 0.25), 3), round(_quantile(top1, 0.75), 3)],
            "mean": round(statistics.mean(top1), 3),
            "sd": round(statistics.stdev(top1), 3) if len(top1) > 1 else 0.0,
            "median_boot_ci95": _bootstrap_ci(top1, statistics.median),
        },
        "best_rmsd": {
            "median": round(statistics.median(best), 3),
            "iqr": [round(_quantile(best, 0.25), 3), round(_quantile(best, 0.75), 3)],
            "mean": round(statistics.mean(best), 3),
            "sd": round(statistics.stdev(best), 3) if len(best) > 1 else 0.0,
            "median_boot_ci95": _bootstrap_ci(best, statistics.median),
        },
        "runtime_s": {
            "median": round(statistics.median(rt), 1),
            "iqr": [round(_quantile(rt, 0.25), 1), round(_quantile(rt, 0.75), 1)],
            "mean": round(statistics.mean(rt), 1),
            "sd": round(statistics.stdev(rt), 1) if len(rt) > 1 else 0.0,
        },
        "pb_valid_count": pb_ok,
        "clash_free_count": clash_free,
        "chirality_ok_count": chiral_ok,
    }


def main() -> None:
    with CSV_PATH.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    by_engine: dict[str, list[dict]] = defaultdict(list)
    by_pdb: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        eng = r["engine"].strip().lower()
        by_engine[eng].append(r)
        by_pdb[r["pdb_id"].strip().upper()][eng] = r

    paired_pdbs = sorted(k for k, v in by_pdb.items() if "gnina" in v and "vina" in v)
    gnina_rows = [by_pdb[p]["gnina"] for p in paired_pdbs]
    vina_rows = [by_pdb[p]["vina"] for p in paired_pdbs]

    eng_summary = {eng: _summarize_engine(rlist) for eng, rlist in sorted(by_engine.items())}

    # Paired comparisons (GNINA - Vina; negative RMSD diff favors GNINA)
    g_top1 = [_to_float(r["top1_rmsd"]) for r in gnina_rows]
    v_top1 = [_to_float(r["top1_rmsd"]) for r in vina_rows]
    d_top1 = [g - v for g, v in zip(g_top1, v_top1) if g is not None and v is not None]

    g_best = [_to_float(r["best_rmsd"]) for r in gnina_rows]
    v_best = [_to_float(r["best_rmsd"]) for r in vina_rows]
    d_best = [g - v for g, v in zip(g_best, v_best) if g is not None and v is not None]

    g_rt = [_to_float(r["runtime_s"]) for r in gnina_rows]
    v_rt = [_to_float(r["runtime_s"]) for r in vina_rows]
    d_rt = [g - v for g, v in zip(g_rt, v_rt) if g is not None and v is not None]

    # Exact McNemar on overall pass and Rung-1 baseline pass
    b_all = sum(1 for g, v in zip(gnina_rows, vina_rows) if g["status"] == "passed" and v["status"] != "passed")
    c_all = sum(1 for g, v in zip(gnina_rows, vina_rows) if g["status"] != "passed" and v["status"] == "passed")

    b_r1 = sum(
        1
        for g, v in zip(gnina_rows, vina_rows)
        if (g["status"] == "passed" and int(g["rungs_run"]) == 1)
        and not (v["status"] == "passed" and int(v["rungs_run"]) == 1)
    )
    c_r1 = sum(
        1
        for g, v in zip(gnina_rows, vina_rows)
        if not (g["status"] == "passed" and int(g["rungs_run"]) == 1)
        and (v["status"] == "passed" and int(v["rungs_run"]) == 1)
    )

    # Exact McNemar for Auto-Calibration rescue within each engine (Rung-1 vs 4-Rung)
    rescue_tests = {}
    for eng, rlist in (("gnina", gnina_rows), ("vina", vina_rows)):
        resc = sum(1 for r in rlist if r["status"] == "passed" and int(r["rungs_run"]) > 1)
        rescue_tests[eng] = {
            "rescued_count": resc,
            "mcnemar_exact_p": round(_exact_mcnemar_p(resc, 0), 6),
        }

    wins_gnina = sum(1 for d in d_top1 if d < -0.05)
    wins_vina = sum(1 for d in d_top1 if d > 0.05)
    ties = len(d_top1) - wins_gnina - wins_vina

    paired = {
        "n_paired": len(paired_pdbs),
        "pass_rate_mcnemar": {
            "gnina_only_pass": b_all,
            "vina_only_pass": c_all,
            "exact_p": round(_exact_mcnemar_p(b_all, c_all), 6),
        },
        "rung1_pass_rate_mcnemar": {
            "gnina_only_r1_pass": b_r1,
            "vina_only_r1_pass": c_r1,
            "exact_p": round(_exact_mcnemar_p(b_r1, c_r1), 6),
        },
        "autocal_rescue_mcnemar": rescue_tests,
        "top1_rmsd_diff_gnina_minus_vina": {
            "median_diff": round(statistics.median(d_top1), 3),
            "mean_diff": round(statistics.mean(d_top1), 3),
            "mean_boot_ci95": _bootstrap_ci(d_top1, statistics.mean),
            "median_boot_ci95": _bootstrap_ci(d_top1, statistics.median),
            "wilcoxon": _wilcoxon_signed_rank(d_top1),
            "cliffs_delta": _cliffs_delta([x for x in g_top1 if x is not None], [x for x in v_top1 if x is not None]),
            "wins_gnina": wins_gnina,
            "ties_within_0_05A": ties,
            "wins_vina": wins_vina,
        },
        "best_rmsd_diff_gnina_minus_vina": {
            "median_diff": round(statistics.median(d_best), 3),
            "mean_diff": round(statistics.mean(d_best), 3),
            "wilcoxon": _wilcoxon_signed_rank(d_best),
            "cliffs_delta": _cliffs_delta([x for x in g_best if x is not None], [x for x in v_best if x is not None]),
        },
        "runtime_diff_gnina_minus_vina": {
            "median_diff_s": round(statistics.median(d_rt), 1),
            "mean_diff_s": round(statistics.mean(d_rt), 1),
            "wilcoxon": _wilcoxon_signed_rank(d_rt),
        },
    }

    report = {
        "dataset": str(CSV_PATH.relative_to(ROOT)),
        "engines": eng_summary,
        "paired_comparison": paired,
    }
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    g = eng_summary["gnina"]
    v = eng_summary["vina"]
    t1 = paired["top1_rmsd_diff_gnina_minus_vina"]
    b1 = paired["best_rmsd_diff_gnina_minus_vina"]
    mc = paired["pass_rate_mcnemar"]
    md = f"""# DockForge Re-Docking Benchmark Statistical Summary (N = {paired['n_paired']} Complexes)

## 1. Per-Engine Performance Summary

| Metric | GNINA (CNN + Empirical) | AutoDock Vina (Empirical) |
| :--- | :---: | :---: |
| **Overall Pass Rate (≤ 2.0 Å, PoseBusters-valid)** | **{g['passed']}/{g['n_targets']} ({g['pass_rate_pct']}%)** [95% CI: {g['pass_rate_wilson_ci95_pct'][0]}–{g['pass_rate_wilson_ci95_pct'][1]}%] | **{v['passed']}/{v['n_targets']} ({v['pass_rate_pct']}%)** [95% CI: {v['pass_rate_wilson_ci95_pct'][0]}–{v['pass_rate_wilson_ci95_pct'][1]}%] |
| **Rung-1 Baseline Pass Rate** | {g['rung1_passed']}/{g['n_targets']} ({g['rung1_pass_rate_pct']}%) | {v['rung1_passed']}/{v['n_targets']} ({v['rung1_pass_rate_pct']}%) |
| **Auto-Calibrate Rescued (Rungs 2–4)** | +{g['autocal_rescued']} ({', '.join(g['autocal_rescued_pdbs']) or 'none'}) | +{v['autocal_rescued']} ({', '.join(v['autocal_rescued_pdbs']) or 'none'}) |
| **Top-1 RMSD Median [IQR] (Å)** | **{g['top1_rmsd']['median']:.3f}** [{g['top1_rmsd']['iqr'][0]:.3f}–{g['top1_rmsd']['iqr'][1]:.3f}] | **{v['top1_rmsd']['median']:.3f}** [{v['top1_rmsd']['iqr'][0]:.3f}–{v['top1_rmsd']['iqr'][1]:.3f}] |
| **Top-1 RMSD Mean ± SD (Å)** | {g['top1_rmsd']['mean']:.3f} ± {g['top1_rmsd']['sd']:.3f} | {v['top1_rmsd']['mean']:.3f} ± {v['top1_rmsd']['sd']:.3f} |
| **Best-of-N RMSD Median [IQR] (Å)** | {g['best_rmsd']['median']:.3f} [{g['best_rmsd']['iqr'][0]:.3f}–{g['best_rmsd']['iqr'][1]:.3f}] | {v['best_rmsd']['median']:.3f} [{v['best_rmsd']['iqr'][0]:.3f}–{v['best_rmsd']['iqr'][1]:.3f}] |
| **PoseBusters Valid / Clash-Free / Chirality OK** | {g['pb_valid_count']}/{g['n_targets']} · {g['clash_free_count']}/{g['n_targets']} · {g['chirality_ok_count']}/{g['n_targets']} | {v['pb_valid_count']}/{v['n_targets']} · {v['clash_free_count']}/{v['n_targets']} · {v['chirality_ok_count']}/{v['n_targets']} |
| **Runtime Median [IQR] (s)** | {g['runtime_s']['median']:.1f} [{g['runtime_s']['iqr'][0]:.1f}–{g['runtime_s']['iqr'][1]:.1f}] | {v['runtime_s']['median']:.1f} [{v['runtime_s']['iqr'][0]:.1f}–{v['runtime_s']['iqr'][1]:.1f}] |

## 2. Paired Statistical Comparison (GNINA vs. AutoDock Vina)

* **Overall Pass Rate (Exact McNemar's test):** GNINA-only passes = {mc['gnina_only_pass']}, Vina-only passes = {mc['vina_only_pass']}, exact two-sided $p = {mc['exact_p']:.4f}$.
* **Top-1 RMSD (Wilcoxon signed-rank, GNINA − Vina):** Median $\\Delta = {t1['median_diff']:+.3f}$ Å (95% bootstrap CI: [{t1['median_boot_ci95'][0]:+.3f}, {t1['median_boot_ci95'][1]:+.3f}] Å), Mean $\\Delta = {t1['mean_diff']:+.3f}$ Å (95% CI: [{t1['mean_boot_ci95'][0]:+.3f}, {t1['mean_boot_ci95'][1]:+.3f}] Å), $W = {t1['wilcoxon']['statistic']}$, $p = {t1['wilcoxon']['p_value']:.4f}$.
* **Top-1 RMSD Effect Size (Cliff's $\\delta$):** $\\delta = {t1['cliffs_delta']['delta']:+.3f}$ ({t1['cliffs_delta']['magnitude']}); Head-to-head: **GNINA wins {t1['wins_gnina']}**, ties (±0.05 Å) {t1['ties_within_0_05A']}, Vina wins {t1['wins_vina']}.
* **Best-of-N RMSD (Wilcoxon signed-rank):** Median $\\Delta = {b1['median_diff']:+.3f}$ Å, $W = {b1['wilcoxon']['statistic']}$, $p = {b1['wilcoxon']['p_value']:.4f}$, Cliff's $\\delta = {b1['cliffs_delta']['delta']:+.3f}$ ({b1['cliffs_delta']['magnitude']}).
* **Auto-Calibration Rescue Gain (Exact McNemar, Rung-1 vs. 4-Rung):** GNINA +{g['autocal_rescued']} rescued ($p = {paired['autocal_rescue_mcnemar']['gnina']['mcnemar_exact_p']:.4f}$); Vina +{v['autocal_rescued']} rescued ($p = {paired['autocal_rescue_mcnemar']['vina']['mcnemar_exact_p']:.4f}$).
"""
    OUT_MD.write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
