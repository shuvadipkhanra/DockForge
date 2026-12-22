# Changelog

All notable changes to **DockForge** are documented in this file.

## [1.1.0] - 2026-12-22

### Added
- **AtomDockExplain (ADE) Integration:** Isolated worker (`backend/atomdock_worker.py`) and `POST /api/v1/qc/atomdock-explain` endpoint with pure-Python SDF/MOL2-to-PDB conversion for per-residue and per-ligand-atom binding energy decomposition (`vdW`, electrostatic, H-bond, hydrophobic).
- **Pose View `Residue Energy (ADE)` Sub-Tab:** Interactive stabilizing/destabilizing residue bar chart, ProLIF contact cross-reference column, click-to-focus 3D/2D residue highlighting, configurable distance cutoff (`4.0–8.0 Å`), CSV export, and standalone interactive HTML report download.
- **Active Pose Telemetry Strip:** Inline `Affinity`, `CNN`, `LE`, and `Rank Δ` pills alongside `MMFF94` strain and `rdFreeSASA` buried surface area in `#poseQcBar`.
- **Scientific Mode 3D Controls in Pose View:** Exposed `3D background` (`Light / White / Graphite`) and `Screenshot` controls in 3D/Split modes while keeping Review Mode contracts intact.
- **Automated Coverage:** Added `tests/test_atomdock_explain.py` (408 `pytest` + 303 Node tests green) and `start_dockforge.sh` auto-detection for `GNINA_STUDIO_ATOMDOCK_PYTHON`.

## [v1.0.0] — 2026-12-22

First public scientific release of **DockForge** (built on foundation `GS25A-07 / v1.2.1.dev0`).

### Scientific Engine & Quality Control (Phases 1–4)
- **Dual-Engine Docking & Consensus:** Local-first execution for **GNINA** (CNN + empirical scoring, CUDA/CPU) and **AutoDock Vina**, with sequential job locking, live SSE monitoring, and multi-engine 3D consensus ranking.
- **Bounded 4-Rung Auto-Calibration:** Unbiased ETKDGv3 + MMFF94 re-docking validation against co-crystallized reference ligands (`Baseline -> Re-Rank / Deep Search -> CNN Refinement -> Expanded Pocket`) with PoseBusters-style geometry/clash/chirality checks, PLIF recovery, and 300 DPI PyMOL overlay script export.
- **Structural Biology Metrics:** Automated computation of **Ligand Efficiency (LE)**, **CNNvariance**, **Vina-vs-CNN Rank Gap**, **MMFF94 conformational strain**, **`rdFreeSASA` buried surface area**, and **ProLIF** interaction distances, angles (`angle_deg`), and unique residue counts with catalytic residue highlighting.
- **Enrichment & Correlation Validation (`POST /api/v1/qc/enrichment`):** Discrete Truchon & Bayly (2007) **BEDROC**, **ROC-AUC**, **PR-AUC**, **EF1%/5%/10%**, and **Spearman/Pearson** correlation with bootstrap 95% confidence intervals.
- **Virtual Screening & Selectivity Matrix:** 3-tier Glide-style VSW funnel (`HTVS -> SP -> XP`) with Stage 0 RDKit Lipinski/TPSA/PAINS triage and M x N multi-protein selectivity matrix heatmaps.

### Publication-Grade UI/UX (Phases 5–9B)
- Unified **DockForge** Scientific Mode branding, clean rail status indicator, and streamlined input flow.
- 1-click **`Use reference as ligand`** helper and **Scientific Compute Presets** (`Fast · Standard · Exhaustive`) in `Advanced`.
- Setup-mode **3D binding pocket bar** (`Focus Ligand`, `Surface`, `Ref Overlay`, `Reset Camera`) directly in `Docking project` view.
- 1-click **`Copy Methods`** manuscript provenance export in `Run Config`.

### Benchmark Validation & Testing
- Paired 15-complex re-docking benchmark (`scripts/analyze_benchmark_stats.py`): GNINA achieved **86.7% (13/15)** pass rate (<= 2.0 A, 15/15 clash-free and chirality-intact) vs. **66.7% (10/15)** for Vina, with statistically significant Top-1 RMSD improvement (Wilcoxon signed-rank W = 7.0, p = 0.0012; median delta = -0.167 A).
- Verified by **406 `pytest`** backend/scientific tests and **303 Node.js** frontend contract tests.
