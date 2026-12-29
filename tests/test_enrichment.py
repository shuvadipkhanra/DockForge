from __future__ import annotations

import csv
import io
import math

from backend.api.enrichment import (
    build_roc_svg,
    evaluate_virtual_screening,
    render_enrichment_summary_csv,
)


def test_perfect_ranking_metrics():
    # 5 actives with best (most negative) scores, 95 decoys with worse scores
    records = [{"ligand_id": f"act_{i}", "score": -10.0 + i * 0.1, "is_active": True} for i in range(5)]
    records += [{"ligand_id": f"dec_{i}", "score": -5.0 + i * 0.05, "is_active": False} for i in range(95)]

    res = evaluate_virtual_screening(records, lower_is_better=True)
    assert res["n_total"] == 100
    assert res["n_actives"] == 5
    assert res["n_decoys"] == 95
    assert math.isclose(res["roc_auc"], 1.0, abs_tol=1e-9)
    assert math.isclose(res["bedroc"]["bedroc_20"], 1.0, abs_tol=1e-9)
    assert math.isclose(res["enrichment_factors"]["ef_1pct"]["ef"], 20.0, abs_tol=1e-6)
    assert math.isclose(res["enrichment_factors"]["ef_5pct"]["ef"], 20.0, abs_tol=1e-6)
    assert math.isclose(res["enrichment_factors"]["ef_5pct"]["normalized_ef"], 1.0, abs_tol=1e-6)


def test_worst_ranking_metrics():
    # Actives ranked strictly last
    records = [{"ligand_id": f"dec_{i}", "score": -10.0 + i * 0.05, "is_active": False} for i in range(95)]
    records += [{"ligand_id": f"act_{i}", "score": -2.0 + i * 0.1, "is_active": True} for i in range(5)]

    res = evaluate_virtual_screening(records, lower_is_better=True)
    assert math.isclose(res["roc_auc"], 0.0, abs_tol=1e-9)
    assert math.isclose(res["bedroc"]["bedroc_20"], 0.0, abs_tol=1e-9)
    assert math.isclose(res["enrichment_factors"]["ef_1pct"]["ef"], 0.0, abs_tol=1e-9)
    assert math.isclose(res["enrichment_factors"]["ef_5pct"]["ef"], 0.0, abs_tol=1e-9)


def test_all_tied_scores_yield_chance_auc_and_unit_ef():
    records = [{"ligand_id": f"a_{i}", "score": -7.5, "is_active": True} for i in range(10)]
    records += [{"ligand_id": f"d_{i}", "score": -7.5, "is_active": False} for i in range(90)]

    res = evaluate_virtual_screening(records, lower_is_better=True)
    assert math.isclose(res["roc_auc"], 0.5, abs_tol=1e-9)
    assert math.isclose(res["enrichment_factors"]["ef_5pct"]["ef"], 1.0, abs_tol=1e-6)


def test_degenerate_and_higher_is_better_cnn_mode():
    no_actives = [{"ligand_id": "d1", "score": 0.4, "is_active": False}]
    res_empty = evaluate_virtual_screening(no_actives, lower_is_better=False)
    assert res_empty["roc_auc"] is None
    assert res_empty["bedroc"]["bedroc_20"] is None
    assert "Insufficient active/decoy labels" in build_roc_svg(res_empty)

    # Higher CNN score is better
    cnn_records = [
        {"ligand_id": "a1", "score": 0.95, "is_active": True},
        {"ligand_id": "a2", "score": 0.88, "is_active": True},
        {"ligand_id": "d1", "score": 0.40, "is_active": False},
        {"ligand_id": "d2", "score": 0.25, "is_active": False},
    ]
    res_cnn = evaluate_virtual_screening(cnn_records, lower_is_better=False)
    assert math.isclose(res_cnn["roc_auc"], 1.0, abs_tol=1e-9)

    svg = build_roc_svg(res_cnn)
    assert "<polyline" in svg and "AUC = 1.000" in svg

    csv_rows = list(csv.DictReader(io.StringIO(render_enrichment_summary_csv(res_cnn))))
    metrics_present = {r["metric"] for r in csv_rows}
    assert {"roc_auc", "bedroc_20", "ef_1pct", "ef_5pct"}.issubset(metrics_present)
