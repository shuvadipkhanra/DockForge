"""Docking validation metrics: ROC-AUC, PR-AUC, EF1/5/10%, BEDROC, Spearman/Pearson, and replicate stats."""
from __future__ import annotations

import math
import random
from typing import Any


def _ranks(vals: list[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg_r
        i = j + 1
    return out


def _pearson(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    dx = math.sqrt(sum((a - mx) ** 2 for a in x))
    dy = math.sqrt(sum((b - my) ** 2 for b in y))
    return (num / (dx * dy)) if (dx > 0 and dy > 0) else None


def _roc_pr_bedroc(scored: list[tuple[float, int]], alpha: float = 20.0) -> dict[str, Any]:
    n = len(scored)
    n_pos = sum(1 for _, y in scored if y == 1)
    n_neg = n - n_pos
    if n == 0 or n_pos == 0 or n_neg == 0:
        raise ValueError('Binary enrichment requires at least 1 active (1) and 1 decoy (0).')
    # scored is already sorted best-first
    tp = fp = 0
    roc_pts = [(0.0, 0.0)]
    pr_pts = []
    roc_auc = 0.0
    pr_auc = 0.0
    prev_fpr = prev_tpr = prev_rec = 0.0
    for idx, (_, y) in enumerate(scored, 1):
        if y == 1:
            tp += 1
        else:
            fp += 1
        tpr = tp / n_pos
        fpr = fp / n_neg
        prec = tp / idx
        roc_auc += (fpr - prev_fpr) * (tpr + prev_tpr) * 0.5
        if tpr > prev_rec:
            pr_auc += (tpr - prev_rec) * prec
        roc_pts.append((round(fpr, 4), round(tpr, 4)))
        pr_pts.append((round(tpr, 4), round(prec, 4)))
        prev_fpr, prev_tpr, prev_rec = fpr, tpr, tpr

    def _ef(frac: float) -> float:
        k = max(1, int(math.ceil(n * frac)))
        hits = sum(1 for _, y in scored[:k] if y == 1)
        return round((hits / k) / (n_pos / n), 3)

    # Truchon & Bayly (2007) BEDROC
    ra = n_pos / n
    ri_sum = sum(math.exp(-alpha * ((i + 1) / n)) for i, (_, y) in enumerate(scored) if y == 1)
    denom = (1.0 - math.exp(-alpha))
    rie_min = (1.0 - math.exp(alpha * ra)) / (ra * (1.0 - math.exp(alpha))) if abs(1.0 - math.exp(alpha)) > 1e-12 else 0.0
    rie_max = (1.0 - math.exp(-alpha * ra)) / (ra * denom) if abs(denom) > 1e-12 else 1.0
    step = alpha / n
    mean_exp = (math.exp(-step) * denom) / (n * (1.0 - math.exp(-step))) if abs(1.0 - math.exp(-step)) > 1e-12 else (1.0 / n)
    rie = (ri_sum / n_pos) / mean_exp if mean_exp > 1e-15 else 0.0
    bedroc = (rie - rie_min) / (rie_max - rie_min) if abs(rie_max - rie_min) > 1e-12 else 0.0
    bedroc = max(0.0, min(1.0, bedroc))
    return {
        'n_total': n, 'n_actives': n_pos, 'n_decoys': n_neg,
        'roc_auc': round(roc_auc, 4), 'pr_auc': round(pr_auc, 4),
        'ef_1pct': _ef(0.01), 'ef_5pct': _ef(0.05), 'ef_10pct': _ef(0.10),
        'bedroc_alpha': alpha, 'bedroc': round(bedroc, 4),
        'roc_curve': roc_pts, 'pr_curve': pr_pts,
    }


def compute_enrichment(
    pairs: list[dict[str, Any]],
    higher_is_better: bool = True,
    mode: str = 'auto',
    alpha: float = 20.0,
    n_boot: int = 300,
    seed: int = 42,
) -> dict[str, Any]:
    clean = []
    for item in pairs:
        try:
            sc = float(item['score'])
            tg = float(item['target'])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(sc) and math.isfinite(tg):
            clean.append((str(item.get('name') or ''), sc, tg))
    if len(clean) < 3:
        raise ValueError('At least 3 matched ligand records are required.')

    uniq_targets = {t for _, _, t in clean}
    resolved = mode if mode in ('binary', 'continuous') else ('binary' if uniq_targets <= {0.0, 1.0} else 'continuous')
    rng = random.Random(seed)

    if resolved == 'binary':
        scored = sorted([(sc, int(tg)) for _, sc, tg in clean], key=lambda x: -x[0] if higher_is_better else x[0])
        res = _roc_pr_bedroc(scored, alpha=alpha)
        boot_auc, boot_bed = [], []
        for _ in range(n_boot):
            samp = [scored[rng.randrange(len(scored))] for _ in range(len(scored))]
            pos = sum(1 for _, y in samp if y == 1)
            if 0 < pos < len(samp):
                samp.sort(key=lambda x: -x[0] if higher_is_better else x[0])
                b = _roc_pr_bedroc(samp, alpha=alpha)
                boot_auc.append(b['roc_auc']); boot_bed.append(b['bedroc'])
        boot_auc.sort(); boot_bed.sort()
        def _ci(arr):
            if len(arr) < 10:
                return None
            return [round(arr[int(0.025 * len(arr))], 4), round(arr[int(0.975 * len(arr))], 4)]
        res['mode'] = 'binary'
        res['roc_auc_ci95'] = _ci(boot_auc)
        res['bedroc_ci95'] = _ci(boot_bed)
        return res

    xs = [sc for _, sc, _ in clean]
    ys = [tg for _, _, tg in clean]
    r_p = _pearson(xs, ys)
    r_s = _pearson(_ranks(xs), _ranks(ys))
    boot_s = []
    for _ in range(n_boot):
        idxs = [rng.randrange(len(clean)) for _ in range(len(clean))]
        bx = [xs[i] for i in idxs]; by = [ys[i] for i in idxs]
        bs = _pearson(_ranks(bx), _ranks(by))
        if bs is not None:
            boot_s.append(bs)
    boot_s.sort()
    ci_s = [round(boot_s[int(0.025 * len(boot_s))], 4), round(boot_s[int(0.975 * len(boot_s))], 4)] if len(boot_s) >= 10 else None
    return {
        'mode': 'continuous',
        'n_total': len(clean),
        'pearson_r': round(r_p, 4) if r_p is not None else None,
        'r_squared': round(r_p * r_p, 4) if r_p is not None else None,
        'spearman_rho': round(r_s, 4) if r_s is not None else None,
        'spearman_ci95': ci_s,
        'points': [{'name': nm, 'score': round(sc, 4), 'target': round(tg, 4)} for nm, sc, tg in clean[:500]],
    }
