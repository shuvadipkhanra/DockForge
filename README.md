<!-- DOCKFORGE_V1_OVERVIEW -->
# DockForge (v1.3.0)
<p align="center">
  <img src="https://raw.githubusercontent.com/shuvadipkhanra/DockForge/v1.3.0/frontend/assets/logo-primary.png" alt="DockForge" width="420" />
</p>

**Local-first scientific workstation for molecular docking, bounded auto-calibration, structural quality control, and virtual screening.**

DockForge combines **GNINA** (deep-learning CNN + empirical scoring) and **AutoDock Vina** with **RDKit**, **rdFreeSASA**, **ProLIF**, and **Mol\*** in a reproducible FastAPI + single-page web workspace.

## Key Capabilities

* **Dual-Engine Docking & Consensus:** Run GNINA (CUDA GPU / CPU) and AutoDock Vina with live monitoring, SHA-256 binary provenance, and multi-engine 3D consensus ranking.
* **4-Rung Re-Docking Auto-Calibration:** Unbiased ETKDGv3 + MMFF94 conformer re-docking against co-crystallized reference ligands with clash/chirality/strain checks, PLIF recovery, and PyMOL (`.pml`) export.
* **Post-Docking Structural QC:** Automated Ligand Efficiency (`LE`), `CNNvariance`, Vina-vs-CNN `Rank Gap`, MMFF94 conformational strain, `rdFreeSASA` buried surface area, and ProLIF interaction distances/angles with 3D/2D residue focusing.
* **Enrichment & Correlation Validation:** Built-in ROC-AUC, PR-AUC, EF1/5/10%, discrete Truchon & Bayly (2007) BEDROC, and Spearman/Pearson correlation with bootstrap 95% CIs (`POST /api/v1/qc/enrichment`).
* **Virtual Screening & Selectivity Matrix:** 3-tier VSW funnel (`HTVS -> SP -> XP`) with RDKit Lipinski/TPSA/PAINS triage and M x N cross-target selectivity heatmaps.
* **Reproducible Methods Export:** 1-click **Copy Methods** in `Run Config` and full JSON/CSV/SVG/PNG/SDF exports.

## Quick Start (Scientific Mode)

```bash
git clone <your-repo-url> DockForge
cd DockForge
./start_dockforge.sh
# Open http://127.0.0.1:8000
```

## 15-Complex Re-Docking Benchmark Summary

Paired evaluation across 15 diverse crystal complexes (`scripts/analyze_benchmark_stats.py`, unbiased ETKDGv3 + MMFF94 starting conformers, <= 2.0 A acceptance cutoff):

| Metric | GNINA (CNN + Empirical) | AutoDock Vina (Empirical) |
| :--- | :---: | :---: |
| **Overall Pass Rate (<= 2.0 A, PoseBusters-valid)** | **13/15 (86.7%)** [62.1-96.3%] | **10/15 (66.7%)** [41.7-84.8%] |
| **Auto-Calibrate Rescued (Rungs 2-4)** | +2 (`1M17`, `1HSG`) | +0 |
| **Top-1 RMSD Median [IQR] (A)** | **1.045** [0.677-1.305] | **1.189** [0.837-2.996] |
| **Clash-Free / Chirality-Intact** | 15/15 · 15/15 | 15/15 · 15/15 |
| **Median Runtime (s)** | 28.1 s | 34.2 s |

* **Paired Top-1 RMSD (Wilcoxon signed-rank, GNINA - Vina):** Median delta = -0.167 A (95% bootstrap CI: [-1.598, -0.013] A), W = 7.0, **p = 0.0012** (10 GNINA wins, 4 ties, 1 Vina win; Cliff's delta = -0.253).

## Running the Test Suite

```bash
# Backend & scientific metrics (406 pytest tests)
PYTHONPATH=. ~/miniconda3/envs/gnina-studio/bin/python -m pytest -q

# Frontend UI contract tests (303 Node tests)
node --test tests/*.cjs
```

See [`CHANGELOG.md`](CHANGELOG.md) for full release notes and [`CITATION.cff`](CITATION.cff) for citation metadata.

---

# GNINA Studio — GS25A-07 (1.2.1.dev0)

## General review software qualification — 2026-12-14

**Recorded baseline:** `GNINA-Studio-Scientific-Dev`, branch `main`, owner-reported commit `734ad03`. **Review gate: PASS — 541 tests** (286 general Python + 1 separate restart + 254 general Node); no reported failures. Python 3.12.16, Node.js 20.20.2; dependency consistency passed. The owner executed the suite; the supplied logs were reviewed, not independently rerun. See the [dated qualification record](docs/GENERAL-REVIEW-QUALIFICATION-2026-12-14.md) for evidence and limitations.

The selected manual checks demonstrated project saving and reopening, workspace-list isolation, duplicate-restore refusal, separate-workspace restoration, archive comparison, stale-save rejection and connection recovery. Frontend usability was owner-confirmed (8/8). This is a development baseline, not a stable distribution release.

The GS25A-07 / `1.2.1.dev0` label below is the retained development identity, not a newly authenticated version or release. This update changes documentation only; it does not establish scientific verification, distribution acceptance or publication readiness.

---

## Historical development records (not current acceptance instructions)

**Current build: GS25A-07 / v1.3.0.dev0 — proposed development identity, pending owner approval; review-mode software qualification only. No release or scientific qualification is implied.**

## GS25A-07 — Current candidate contract

The source baseline is GS25A-06 (base commit `a20be629967f68852dfed7078b9fe9195fbcd0b7` plus cumulative overlay). Backend health, OpenAPI, package version, title, sidebar, About and review launcher use `1.2.1.dev0`; the health milestone header and UI identify `GS25A-07`. API prefix `/api/v1`, existing data contracts, workspace preferences, and review safeguards are unchanged. No scientific implementation, scientific qualification, AmberFlow application changes or stable release promotion are authorized. Review-mode qualification uses `bash scripts/check.sh`; `bash scripts/qualify.sh` additionally requires exact distribution integrity. The manifests remain stale by design until source freeze; do not install this candidate as a permanent release. Owner and independent acceptance remain pending.

GS25A-06 supplied qualification: 242/242 frontend, 286/287 backend, 13/18 distribution (including 5/5 launcher); 541/547 overall. Historical results are not new test executions. See `docs/GS25A-07-QUALIFICATION.md` for this candidate's evidence.

---

Historical GS24A and earlier records (not current instructions):

**Current build: GS24A / v1.0.0 — Review and Visualization Edition, unaccepted distribution candidate. Recorded labels do not establish ownership. Scientific execution remains disabled by default and unauthorized; `execution_verified`, `association_verified` and `scientifically_validated` remain false.**

## GS24A — Permanent installation and release identity

Version 1.0.0, **Review and Visualization Edition**, is assigned to this candidate for qualification only; no stable release acceptance or Git checkpoint is asserted. The existing GS23B source and 489 applicable regression cases are retained, with release identity expectations updated. The annotation presentation contract, offline Mol*, frontend layout, database schema, execution restrictions and all three false verification flags are unchanged. `backend/config.py` defines current version and milestone; static UI and packaging labels are regression-checked. Health returns version `1.0.0` and `X-Studio-Milestone: GS24A`; neither establishes scientific readiness. The new permanent installer verifies exact source inventory and hashes, creates a version-specific application directory plus two version-specific shortcuts, and never overwrites existing releases or workspaces. See INSTALL.md and UPGRADE-ROLLBACK.md. ProLIF remains disconnected and unqualified; AmberFlow remains independent. Owner acceptance, including dependency consistency and interactive desktop/browser checks, is required before promotion. Proposed tag: `gs24a-v1.0.0-verified` (not created). Historical sections below describe prior builds, not current instructions.

## Historical GS23B — Versioned educational annotation presentation

Frozen frontend architecture, v1.0.0-RC1 candidate. The existing explicitly selected JSON illustration preview now accepts a bounded `gs-annotation-presentation-v1` envelope, with a unique recorded ID, exact active-project reference, source/version, recorded SHA-256 declarations, purpose and required unverified association/false flags. See [contract](docs/ANNOTATION-PRESENTATION-V1.md) for fields and limitations. The prior static format remains unchanged. Reject missing provenance, unsupported versions, ambiguous identities and conflicting metadata. Exports recheck the current record; mandatory visible source and unverified labels survive optional visibility preferences. Full declarations appear in SVG metadata; PNG retains visible labels. The fixture is inert geometry, not calculated or inferred scientific annotations. No API routes, storage schema, engine, dependency or viewer architecture changes. Health milestone header, title, sidebar and About now identify GS23B; release version is unchanged. No ProLIF integration; prior compatibility assessment retained, owner-reported metadata distinct from tested compatibility. GS23A owner acceptance 19/19 reported, not independently reproduced by Builder. GS23B acceptance pending. Expected distinct applicable regressions: 272 Python, 207 Node, 10 distribution (489 total: 474 retained + 15 new). Unified qualification and strict inventory gates unchanged. See external evidence for actual results. All three scientific verification flags remain false.

## Historical GS23A — Qualification hygiene, release identity and stale restoration

The frontend design is frozen; only the three assigned corrections are in scope. **Current identity:** GS23A / v1.0.0-RC1, not a final release. `backend/config.py` defines `APP_VERSION` and `APP_MILESTONE`; the static title, sidebar and About labels are regression-checked against these values. `GET /api/v1/health` retains its existing JSON schema and adds the `X-Studio-Milestone: GS23A` response header. The header identifies the build, not readiness.

Use `bash scripts/qualify.sh` on a clean extraction from the activated existing gnina-studio environment. It runs strict inventory/manifest checks before and after the applicable review regressions, environment status, dependency consistency, Node and the entire distribution suite in ordinary pytest discovery order. The isolated review interpreter is always invoked with `-E -B -s`; pytest uses `-p no:cacheprovider`. Launcher tests run in temporary application copies. Unexpected files, including bytecode or pytest caches, remain failures. A failed preliminary inventory stops the run; subsequent gates collect evidence and any failure produces a nonzero exit. No data or test logs are written to the application tree by qualification. The test workspace and temporary directory are newly created outside source and removed at exit; no owner workspace is touched. Stop any other review service before testing the launcher on loopback port 8505.

Automatic startup navigation uses a locally stored pair of saved project ID and confirmed workspace location. An older unscoped hint or a hint for another workspace is discarded without fetching another project. A matching hint that returns HTTP 404 is retired quietly; temporary failures retain the hint and display controlled feedback. No alternate record is selected. Navigation generation, current hint, workspace location, save state and pending writes guard delayed replies. Existing saved records and unsaved edits are not changed. Choose a saved project explicitly once after upgrading from an unscoped hint; subsequent successful saves/opens in a confirmed workspace establish the new hint. This is local record consistency, not scientific association verification; it assumes the configured workspace location continues to identify the same local database and does not certify ownership.

Expected distinct applicable cases: 272 Python review, 192 Node, and 10 distribution (5 launcher + 3 retained inventory/import + 2 new hygiene), totaling 474: 463 retained plus 11 added. Pre/post repetitions of the two exact inventory assertions are gates, not additional regression cases. Actual run counts, commands, failure/exit codes and browser status are in the external GS23A evidence. Five unchanged engine-specific suites, scientific execution, runtime ProLIF interoperability and independent scientific validation are outside qualification. The historical Starlette/httpx warning remains recorded; do not upgrade dependencies merely to suppress it. All scientific verification flags remain false. Existing owner dependency and interactive browser/desktop/cold-recovery gates remain mandatory. No final promotion or checkpoint.

## Historical GS22A — Visualization interoperability and record integrity

RC1 remains an unaccepted Review and Visualization Edition. The existing Amber layout, separate Pose View, offline viewer, white fresh 3D preference and explicitly selected backgrounds remain unchanged. Compact upload actions are now placed in section headings using the original input nodes. The sidebar collapse action is an accessible outline icon; the divider is neutral until interaction. Explicit simulated activity has distinct outline icons and queued/cancelled grey, running Amber, completed green and failed muted-red styling. Text labels remain mandatory. No job submission, progress, measured runtime or scientific results are added.

Recorded illustration selection requires a unique, nonempty record ID across all active-project files. Conflicting recorded project references or asserted scientific verification fields are rejected. Switching the active project object clears the selection even when another object has the same ID. The recorded figure and its SVG/PNG presentation remain explicitly unverified and visibly identified as not a selected-structure result, regardless of optional provenance visibility. This checks local record consistency, not independently verified molecular association or ownership. No annotations are inferred, calculated or transferred between records. The fixed educational example remains independent of project inputs. Original-byte and archive download checks, backup/recovery, storage, native Mol* controls and existing execution restrictions are unchanged.

The exact-distribution inventory test now discovers its default root from its own location. Optional standalone root arguments are parsed only under `__main__`; collection does not consume pytest arguments. Both original exact-inventory and exact-manifest assertions are retained. Verify a freshly extracted directory before application tests create caches or other files. See INSTALL.md for standalone and pytest commands. No dependency versions changed. The historical owner-reported Starlette/httpx deprecation warning is documented in DEPENDENCY-STATUS.md; fresh Builder review pytest did not emit it. Dependency consistency still fails in the shared Builder environment due to MoviePy/Pillow; the owner environment remains unqualified.

Builder evidence: 271 Python, 184 Node and five launcher harness cases passed; six new frontend tests and one new inventory-import regression added to the 456-case baseline. The two original inventory tests and new import test are independently exercised on clean extraction; repeated invocation is not extra coverage. See the separate GS22A qualification report for final measured counts. Static SVG/PNG checks passed. Genuine browser screenshots, viewport measurements, native controls and downloads, actual disconnected browser operation and owner acceptance: Not run (Chromium navigation blocked by administrator policy). All three verification flags remain false. ProLIF remains owner-reported installed, dependency consistency reported only for base, runtime compatibility unqualified, disconnected and not scientifically validated. No engine, storage, dependency, AmberFlow or environment changes.

## Historical GS21A — Smart workspace and simulated activity

RC1 remains an unaccepted Review and Visualization Edition. The normal project input panel has compact Project name, Files/SMILES/CSV labels, contextual replace/add actions, full wrapping for long recorded filenames, an independently scrollable body, a fixed action footer, a keyboard/pointer resizable panel (248–420 CSS pixels), and a collapse control. The existing input IDs, upload handlers, metadata, unsaved edits and qualification warnings are retained. Pose View remains a separate canvas-first subsection. No native viewer mount, camera, background, figure, archive, backup, download, server, database or scientific engine behavior is changed.

The global Activity disclosure is a **local, explicitly selected UI preview**, not a job monitor connected to a backend. Choose idle, queued, running, completed, failed or cancelled. All non-idle states are labeled simulated; the floating status pill and details disclosure do not participate in canvas sizing. A single primary footer slot switches between the real Review project action and simulated state labels. Review project remains available in the activity disclosure. View results/error opens explanatory preview details only; no outputs, measured progress, remaining time, job logs or real errors are invented. Run docking is a disabled future appearance, not an execution control. State resets when the active project object changes, is retained across subsections within the same project, and is not serialized, sent to an API or persisted. Panel width/collapse are in-memory interface preferences for the current page session.

Builder regression evidence: 271 Python + 178 Node = 449 applicable review-mode tests; 5 launcher harness and 2 distribution inventory tests are separate. Total 456 distinct applicable cases: 446 retained GS20A cases plus 10 new frontend cases. Tests-first initial seven failed; targeted follow-up failures confirmed the footer slot and accessible-name corrections. A pointer-capture regression was added during verification. Final targeted suite 10/10. Static SVG/PNG checks passed; live Chromium navigation was blocked by administrator policy before loading the page. No genuine screenshots or viewport measurements were obtained; same canvas dimensions and full visual behavior require local acceptance. Shared-container dependency consistency failed on the pre-existing MoviePy/Pillow conflict; owner environment not measured. No engine-specific suites, scientific processing, final promotion or Git checkpoint.

## Historical GS20A — Final visualization refinement

Review and Visualization Edition remains v1.0.0-RC1, an unaccepted consolidated candidate. Pose View uses a shorter 2D heading and one empty-state prompt; zoom, reset and advanced label controls appear only with a valid illustration. Malformed records retain actionable errors. Supplied drawing labels receive a contrast outline; no geometry, annotation meaning, source provenance or scientific verification is altered. Native Mol* control borders and inactive icon contrast are strengthened; white remains the fresh default. Canvas sizing, automatic display, viewer assets, project persistence, download handlers, engine, launcher, dependencies and schema are unchanged. Existing project and scientific safeguards remain in force. ProLIF status is recorded in `release/PROLIF-COMPATIBILITY.md`: owner-reported installation, compatibility unqualified, not connected, not scientifically validated. Static examples are not ProLIF output.

Builder review-mode regressions: 271 Python and 168 Node passed, including three new presentation tests (all three failed before correction); five launcher harness tests passed using a disposable workspace and simulated browser opener. Static SVG/PNG checks passed; native browser navigation was blocked before page load. Dependency consistency failed on the existing shared-container MoviePy/Pillow conflict. Actual owner environment, native viewer/browser downloads, disconnected browser operation and physical owner recovery remain unqualified. The two distribution inventory tests are recorded separately in the final evidence package. No final release promotion or Git checkpoint.

## Historical GS19A — Distribution reconciliation

No application, engine, frontend, schema, launcher or dependency changes. The corrected complete distribution reconciles `release/source-inventory.tsv` and `SHA256SUMS`, and adds two distribution inventory checks. All 441 existing applicable cases remain included. See `release/PROLIF-COMPATIBILITY.md` (relative to application root) for the owner-reported environment and documentation-only assessment. RC1 remains unaccepted; local browser, dependency and recovery gates remain open. All scientific verification flags remain false.

## GS18A-FIX01 — Premium UI refinement

The GS18A-FIX01 refinement keeps the RC1 release identity and simplifies normal Docking: one compact selector row, automatic display of existing selected records, native Mol* controls, contextual viewer information, and no visible manual load/clear or structure-list controls. Pose View retains its existing visualization and downloads. New project remains the primary Amber action; Demo, History, Archives (with Backup and Restore) and Fullscreen use locally authored outline SVG controls with accessible names and keyboard-operable native disclosure. Existing project/archive handlers and data contracts are unchanged. This is an unaccepted corrected distribution, not a release promotion.

## Historical GS18A — Consolidated review distribution

The Review and Visualization Edition is a standalone source package, not a final release. See `INSTALL.md`, `RELEASE-NOTES.md`, `ACCEPTANCE.md` and `THIRD-PARTY-NOTICES.md`. Use the packaged review launcher with the existing dedicated environment; it selects a separate persistent workspace and starts only the loopback review service. No dependency installation or data migration is performed. Historical installation instructions below are not current commands.

## Historical GS16A — Environment compatibility and release preparation

Application-local review startup now selects Python under the active `gnina-studio` Conda prefix, verifies its interpreter prefix, removes inherited `PYTHONPATH`, `PYTHONHOME`, `PYTHONUSERBASE` and `PYTHONSTARTUP`, and uses Python's `-E -s` flags. This protects supported review commands from inherited Python environment paths, including Amber24/PLUMED `PYTHONPATH` entries. No parent shell or Conda configuration is changed. The approved frontend and downloads are unchanged except for release identity.

For isolated review, activate the existing dedicated environment, then use `bash scripts/environment-status.sh` for local interpreter and dependency metadata, `bash scripts/check.sh` for dependency consistency followed by review-mode Python tests, and `node --test tests/*.cjs` for frontend tests. Set the disposable workspace and keep execution disabled as described in the GS16A handoff. Start with `bash scripts/start.sh`; stop with Ctrl+C. The review check explicitly excludes five engine-specific suites, unchanged and outside this assignment. Historical instructions below describe their original builds, not GS16A.

ProLIF 2.2.1 in base Conda is owner-reported only. Compatibility with the dedicated application environment is unknown, not a prerequisite for this release, and not qualified. No scientific package was imported, copied or installed. Do not use inherited Python paths to share packages between environments. Future compatibility requires separately authorized, independently assessed scope; no integration design or processing workflow is delivered here.

## Historical GS15D — Figure export and existing-file downloads

The Pose View toolbar adds one contextual download icon. Its existing dialog lists the selected receptor and ligand originals, explicitly role-marked `complex` originals, existing saved archives, and the current SVG/PNG figure. Missing or ambiguous options are disabled with an explanation. Downloads verify original byte lengths, encoding and SHA-256; archive retrieval verifies project/archive identifiers and the snapshot checksum. Original filenames are retained where safe; unsafe download names are sanitized without changing stored metadata. No complex is generated or inferred. Figure exports retain mandatory demo/recorded identification and recorded source text, even if the preview hides source detail. PNG remains twice the selected width and height. No viewer asset or native screenshot changes. Use `GS15D-handoff.md` for isolated installation and local acceptance.

## Historical GS15C — Scientific figure presentation

The existing Pose View layout, five primary controls, closed-by-default figure settings and offline viewer are retained. The selectable educational example is a hand-authored benzene skeletal drawing with three callouts explaining graphical conventions, not molecular interactions. Existing `gs-static-annotations-v1` records retain their geometry and interpretation. The SVG uses bounded typography and aspect-preserving educational drawing geometry; label placement and visibility remain adjustable. Export keeps the mandatory demonstration/recorded marker. Fresh 3D preferences default to white; stored valid preferences remain honored. Native Mol* viewport buttons receive scoped high-contrast styling; native camera and screenshot actions are not changed. Live browser acceptance is required. For isolated installation and the numbered acceptance checklist, follow `GS15C-handoff.md` supplied with the overlay. Do not overwrite the working installation.

## Historical GS15B-FIX03 — Clean UI and smart navigation

Pose View shows only its compact 3D/2D/Split, Figure Settings (when 2D is present) and Fullscreen toolbar; the project tabs, duplicate 3D controls, structure disclosure and rank badge are hidden in that subsection. Existing local records selected in the receptor/pose selectors are displayed automatically when 3D is visible. Empty or invalid selections remain empty with feedback; failed display can be retried explicitly. Selection changes and project replacement invalidate pending loads. No original bytes are changed or new scientific data derived. Docking retains manual viewer actions and project tabs, compact filename/count/status cards, and keyboard-accessible information popovers. Navigation to nonviewer panels returns explicitly to Docking project, retaining form edits and existing mode-save semantics. Mol* native controls are present in the bundled source; live behavior is not yet qualified. Figure appearance and advanced settings remain closed by fresh defaults. Existing explicit preferences are respected.

## Historical GS15B-FIX02 — Dedicated Docking project and Pose View

Docking project always shows the existing project input and standard Mol* 3D view, without 2D/Split or figure appearance controls. Pose View (the former Pose review subsection) hides project input and offers 3D, 2D and Split, a compact toolbar, keyboard/pointer divider and closed-by-default figure appearance drawer. Both use the same Mol* host. Reopen Docking project to edit or save; subsection switching preserves unsaved inputs. Results, Run Config and Files remain available. The stored project mode remains `Pose review` for backward compatibility. General Pose visualization preferences persist; switching projects clears source-specific figure state. Explicit saved drawer preferences are honored. The structure list is available in a compact header disclosure. Viewport-contained desktop layout gives canvas space priority; actual visual qualification at the three requested desktop sizes remains outstanding. Static annotations are recorded/illustrative only; no scientific calculation or association is inferred.

## Historical GS15B-FIX01 — declutter refinement (v0.8.2)

Fresh interface preferences start with project input, extra structure list and figure appearance closed; the explicit saved preferences from earlier builds remain respected. Reopen input using Show project input. Receptor and ligand/pose selectors remain accessible above the canvases; More structures contains the existing pose list. The single visualization toolbar holds 3D load/clear, camera, background, screenshot, fullscreen and the figure appearance toggle. In Split View drag the separator or use Left/Right/Home/End; the visible width slider is removed. Narrow canvases stack. Figure appearance is hidden when closed and in 3D-only mode. 2D source, zoom and reset stay visible; More figure controls reveals pan and label positions. The empty state offers an explicit static example. Source, viewport and label state persist across layout changes, and reset on source/project changes. No changes to scientific functionality or original records. See GS15B-FIX01 handoff for actual tests and browser acceptance.

## Historical GS15B visualization refinement (v0.8.2)

The approved mockup is a visual design reference, not an application screenshot. Viewer modes remain 3D, 2D and Split. The toolbar is unified, the project input and structure selector can be collapsed, and the figure settings are a collapsible right sidebar on wide screens (stacked below on narrower screens). Drag the divider or use Left/Right, Home/End, or the existing slider; split widths are bounded to 25–75%. Layout changes request resize on the existing offline Mol* instance, not a reload. Fullscreen, camera and screenshot controls are retained. Native browser layout and Mol* behavior still require local acceptance.

2D presentation is **static and unverified**. The built-in educational C–C–O lettering example is not an actual project result. The previous `gs-static-annotations-v1` marker records remain supported. The optional `category` field is limited to `note`, `guide`, `reference`; their colors and line patterns represent presentation categories, never calculated interactions. An optional `illustration` contains preannotated normalized drawing segments and text only. Example inert record:

```json
{"schema":"gs-static-annotations-v1","title":"Recorded illustration","provenance":"Inert supplied drawing","annotations":[{"label":"Guide A","x":0.2,"y":0.3,"category":"guide"}],"illustration":{"segments":[{"x1":0.25,"y1":0.4,"x2":0.65,"y2":0.4}],"labels":[{"text":"A","x":0.7,"y":0.4}]}}
```

All geometry is supplied, never generated from molecules. Optional illustration is bounded to 200 segments and 100 text labels (40 characters each); coordinates must be finite numbers within [0,1]. Existing limits (64 KiB text code units, 1–100 annotations, label/title/source limits) remain. Malformed geometry or unknown categories reject the selected record, disable exports and show an error. No raw SVG/HTML, image URLs, chemical drawing import, interaction calculation or automatic association. Uploaded bytes and stored project metadata are unchanged.

Figure appearance supports aspect-ratio lock, white/dark/transparent/light backgrounds, labels, legend, optional title and source detail. Mandatory demonstration/unverified identification is never removed from full exports. Label positions, zoom/pan and title remain source-specific; browser-local general settings persist, including panel visibility and ratio. SVG exports use full figure dimensions (320–1600 × 240–1200 px); PNG requests twice each dimension. Static render checks are not browser export qualification. Dense or very long labels may require manual spacing. See GS15B handoff for exact isolated installation and acceptance. ProLIF 2.2.1 in the owner's base Conda environment is owner-reported; not checked, copied, installed or integrated. PoseEdit and InteractionDrawer are visual references only.

## Historical GS15A visualization workspace (v0.8.1)

Use the existing Viewer tab and choose **3D View**, **2D View**, or **Split View**. On wide windows, the split-width slider adjusts the two columns; on narrow windows the panels stack. Existing project sidebar, input controls, structure selections, Results, Run Config and Files remain. The existing offline Mol* component and assets are unchanged. Camera reset, fullscreen, three background choices, screenshot and automatic resize requests are connected to the existing viewer; actual browser behavior still needs local acceptance.

The 2D panel is a **static presentation workspace**, not a chemical renderer or interaction calculator. Select the clearly labeled built-in static example, or select a JSON annotation record already uploaded into the active project's Files tab. No existing structured annotation schema was found in GS14A. The new, explicitly presentation-only schema is:

```json
{"schema":"gs-static-annotations-v1","title":"Recorded layout example","provenance":"Inert user-supplied presentation note","annotations":[{"label":"Marker A","x":0.25,"y":0.4}]}
```

Labels and source text are recorded strings, not verified results. Positions are supplied normalized presentation coordinates, not molecular coordinates or inferred interactions. Input is limited to 65,536 text code units, 1–100 markers, labels up to 80 characters, titles up to 100, source detail up to 140. Empty/unavailable/malformed selections show an error or empty state and disable export. Duplicate file IDs are not accepted as a source. Original uploaded bytes remain unchanged; figures use the existing recorded text preview, not an independent validation of original contents. No automatic chemical drawing, interaction inference, SVG import or cross-project annotation transfer is provided.

Move labels with the arrow buttons and use zoom/pan to inspect the layout. Open Figure appearance for dimensions, font, line width, white/transparent/light background, title, labels, legend and source detail. SVG and PNG 2× exports show the full figure, not the zoomed viewport; the static/demo or recorded/unverified heading cannot be hidden. Width 320–1600 px; height 240–1200 px. PNG requests at most 3200 × 2400 px. Label movement, chosen source, title and viewport reset when project/source changes; general display preferences are browser-local, separate from scientific project records. Dense annotations or long labels may need manual spacing and visual inspection. No publication readiness claimed.

**Historical installation and evidence:** follow the GS15A Builder handoff and review-only acceptance checklist, using an isolated source copy and disposable workspace. The preceding GS14A installation/test results below are historical. ProLIF 2.2.1 was located in the owner's base Conda environment (owner-reported, not independently checked); not imported, copied, installed or integrated. The supplied visual concept guided this layout; PoseEdit and InteractionDrawer are design references only, not integrated or evaluated for feature equivalence.

The automatic transfer of output records into the active project and the manual output-import action are blocked because independently verified project association is unavailable. A reported terminal status does not establish ownership. Existing records are not rewritten. Server-side snapshot validation now rejects invalid explicit project references, positive verification claims and new unverified preview records. Valid general manual review imports remain available. No prior record is retroactively authenticated.

## Verified historical baseline — GS-08B (0.5.1)

Historical baseline: version **0.5.1** (GS-08B; owner-confirmed commit `43e99fd`, tag `gs08b-verified`). Cancellation-only extension to the fixed synthetic job API. Owner baseline GS-08A (0.5.0), commit `8ccb325`, tag `gs08a-verified` (owner-confirmed). The supplied full-source ZIP embedded in the owner release archive matches SHA-256 `8b269a6920d1e18148aae0102db2e5e7e11aebe607aaab6b9ca0ad0706fc1a51`; Git history is not independently authenticated by ZIP contents. GS-08B passed independent audit and owner software acceptance. Scientific execution remains disabled.

## Historical GS-09B candidate review instructions (0.6.0)

For focused documentation review only; this is not an installation or execution authorization. Do not use the historical GS-08B installation procedure for this candidate.

The supplied GS-08B full-source archive matches the baseline SHA-256 recorded in the GS-09B patch manifest: `941c8080b445db8800a599e675ccfa8ef3d2004e6bee1ee0eb9ba2581d951b4d`. This establishes archive consistency, not independent Git authentication. The candidate is the GS-08B source plus `GNINA-Studio-GS09B-Patch.zip`, then `GNINA-Studio-GS09B-FIX01.zip` (this documentation correction). Keep the service stopped and use an isolated source copy for document review. Preserve the existing workspace separately. Future authorized review-mode software acceptance must use the current candidate checklist in `docs/TESTING.md`, with execution disabled; historical counts are not GS-09B qualification results. No tests or startup were run for this correction.

## Historical installation — GS-08B (0.5.1), reference only

The steps below describe the already accepted GS-08B migration from GS-08A, not installation or qualification of GS-09B.
1. Stop the service. Back up the application source and entire existing workspace separately, including database sidecars; see `docs/TESTING.md` for cold backup and rollback. Use a disposable workspace for qualification.
2. Authenticate and extract the owner GS-08A full-source ZIP using the digest above. Compare the source inventory supplied in the GS-08B evidence. Apply `GNINA-Studio-GS08B.zip` only over that source baseline; do not apply it as a distribution-manifest update. Check the overlay and changed-file checksums.
3. Activate `gnina-studio`, run `bash scripts/check.sh` and `node --test tests/*.cjs`. Expect 143 Python and 47 Node cases. No new dependencies.
4. Start with `bash scripts/start.sh`. Open http://127.0.0.1:8505; stop with Ctrl+C. The first startup migrates only the demonstration database. No job UI added; the existing Amber interface changes only release labels.

## GS-08B demonstration jobs (API only)
A bounded, standalone service persists UUIDs, lifecycle, progress and fixed log messages in `demo-jobs.sqlite3` under the same trusted workspace root. No link to project records, user file paths, scientific data, engine or external processes. POST `/api/v1/demo-jobs` accepts only `{"workload":"success"}` or `{"workload":"failure"}` with the existing protected-write header; GET collection and GET by canonical UUID return records. One in-process worker advances a single job at a time; queued/running jobs from a previous service lifetime become interrupted on startup without losing their prior logs. All records are explicitly demonstration-only and all scientific verification flags are false. See API for limits and status contract. Protected empty-body POST `/api/v1/demo-jobs/{identifier}/cancel` cancels queued or running synthetic jobs atomically. Terminal requests (including repeated cancellation) return 409 without record changes. History and progress are retained. The separate SQLite store migrates transactionally from legacy user_version 0 to 2; terminal records copy exactly, unfinished records retain existing restart interruption behavior. No arbitrary input, deletion, retry or scientific integration.

## GS-07B3 original files
- File-record imports through the existing file inputs (including Files → extra files) read the original bytes once. Browser SHA-256 and canonical base64 are stored in an optional top-level `original_files` list keyed by exact file ID. UTF-8 decoded `data` remains the preview; BOM and invalid byte sequences can change that preview without changing the original bytes.
- Save persists original bytes atomically with the JSON snapshot in the existing workspace SQLite database. Server validates size, encoding, digest, preview and ID association on saves and stored reads. No filename-derived paths, new tables, external byte store or automatic migration.
- Files view distinguishes **Download original** (verified raw bytes, octet-stream) from **Download stored text** (legacy text only). Original SHA-256 is shown for new file records. Browser download can work before Save, but only successful Save establishes workspace persistence. Archive JSON contains any preserved originals and their digests; existing archive recovery remains read-only.
- Legacy records keep their old shape and text hashes, with no fabricated original bytes. Mixed snapshots are supported. A save that omits originals for retained IDs is rejected; explicit removal/replacement of file records follows existing UI behavior. Original files in archived snapshots remain unchanged.
- Parser-only configuration and CSV imports still populate their existing recorded fields; their source bytes are not automatically captured. Use the existing generic file input to preserve such a source file separately. No parser behavior or scientific association is changed.

## GS-07C targeted isolation
- Existing server-side project/file/archive isolation retained; file IDs are project-local. OP-FIX02 adds validation to the existing snapshot API; no database schema or endpoint changes.
- Project and dialog ownership, latest-request guards and response identity checks prevent obsolete browser actions from replacing or exporting another workspace’s state. Pending saves/deletes for the same project are guarded within a single browser page. Project switching resets transient UI state.
- Starting any nonempty file/CSV/config/library import supersedes pending automatic startup restoration; cancelling a file picker does not. A failed selected import also supersedes restore, avoiding an unsolicited workspace switch. Saved Projects remains available for explicit navigation.
- This is not authentication, multi-user isolation, or cross-tab concurrency control.

## Current review functionality
- Projects: save/load named JSON snapshots in the sibling `GNINA-Studio-Workspace/projects.sqlite3` (or trusted `GNINA_STUDIO_WORKSPACE` override); 32 MiB incoming JSON limit; explicit browser-local copy. File records have nonblank unique IDs, nonblank names/roles, recorded integer size 0–15 MiB and valid stored text. Unknown file metadata remains opaque JSON. Existing corrupt snapshots are rejected, not overwritten by a normal save.
- Archives: capture the saved snapshot with a matching preview digest; 4 KiB capture request limit, 20 archives per project. Exact stored JSON and legacy manifest format preserved; optional original-byte summaries are emitted for byte-bearing file records only. Unsaved changes excluded. Valid historical archives remain accessible even when the current saved record fails integrity checks: select **Saved projects → View archives → Export archive JSON** (read-only, no current project load). The workspace Archives dialog also lists historical records if preview fails; capture and comparison are unavailable then. Do not delete a damaged project to recover archives. Explicit project deletion cascades to archives and requires an empty body; back up first.
- Comparison (schema version 2; archive manifest remains version 1): per-file text and all metadata, optional original byte size and digest, relative order of shared file IDs, other review fields and opaque result records. Save timestamp excluded from semantic equality. Invalid current or archived records yield HTTP 409 on comparison. Historical comparison version 1 is not rendered or exported by the current UI, because the 0.4.1 and 0.4.2 semantics shared that version number. No scientific interpretation is performed. See API for precise semantics.

## Limits
Legacy stored text cannot recover original upload bytes; legacy recorded size remains unverified. The 15 MiB individual-file and 32 MiB aggregate JSON request limits remain unchanged. Base64 and preview overhead reduce the effective maximum raw size/aggregate size that can be saved; oversized saves fail explicitly (413). Snapshots and archives duplicate byte data; aggregate storage pressure and physical limits remain unqualified. SHA-256 checks consistency of submitted bytes, not source authenticity or scientific provenance. Loopback restrictions are not authentication; trusted local workspace configuration and same-account access assumptions remain. Dependencies are unpinned. GS-10A adds only a separate manual-record table on first import; existing tables and snapshot schemas are unchanged. No AmberFlow implementation. The GS-09B execution core is a separate, unqualified candidate capability; it is disabled by default. GS-07B3 independent audit and owner acceptance passed (historical). GS-07C focused audit passed within tested scope; owner acceptance and checkpoint are reported in the GS-08A task order. Owner archive fingerprint and extracted source inventory verified. The separate demo database adds no project schema migration.

## Documentation
`PROJECT-GOALS.md` · `docs/API.md` · `docs/ARCHITECTURE.md` · `docs/TESTING.md` · `docs/DEVELOPMENT-STATUS.md` · `docs/AMBERFLOW-INTEGRATION.md`.

## Computing capability representation — GS-09C (documentation only)

These are capability descriptions, not selectable modes or execution instructions. The supplied source documents a restricted single-GPU execution core; it does not contain authoritative, version-specific upstream capability evidence for these modes. Upstream support is **not established from the supplied materials** and is separate from what Studio implements or qualifies. Unsupported below means unsupported by this Studio build, not necessarily by upstream software.

| Computing mode | Upstream documentation evidence supplied | Studio implementation and qualification |
|---|---|---|
| CPU-only (no GPU) | Not established | Unsupported; no CPU fallback. |
| Multicore CPU | Not established | Unsupported as a selectable or managed computing mode; no thread-count control or multicore qualification. |
| CPU–GPU (host CPU plus GPU) | Not established | Restricted single-GPU core present but default-disabled; CPU participation and hardware utilization not qualified. No execution authorization. |
| Multi-GPU (more than one GPU) | Not established | Unsupported as a Studio mode; no multi-GPU scheduling or qualification. |
| MPI (message passing between processes) | Not established | Unsupported; no MPI mode, controls or qualification. |

Review-mode acceptance covers review software only. Fixed synthetic job records do not demonstrate any of these scientific computing modes. No speedup, scaling, throughput or hardware-use claim is made. No computing-mode controls are provided by the Amber interface. See `docs/ARCHITECTURE.md` for the implementation boundary.

## GS-09B execution core (0.6.0): historical technical reference, off by default

The pre-existing technical reference below is not a current instruction or authorization to enable or run the engine.
What it is: an optional, owner-enabled path that runs one pinned GNINA binary on one pinned NVIDIA GPU, one job at a time, with timeout, cancel, process-group cleanup and a full provenance record per job. It stores the raw output file and its SHA-256 only. It does not parse scores, rank poses, validate anything, or have a UI.

It stays off unless **all** of these environment variables are set before starting the service (see `docs/API.md`):

| Variable | Meaning |
|---|---|
| `GNINA_STUDIO_ENGINE_ENABLED` | must be `1` |
| `GNINA_STUDIO_GNINA_PATH` | absolute path of the official GNINA binary |
| `GNINA_STUDIO_GNINA_SHA256` | SHA-256 of that binary (`sha256sum /path/to/gnina`) |
| `GNINA_STUDIO_GPU_UUID` | UUID of the one GPU to use (`nvidia-smi --query-gpu=uuid --format=csv,noheader`) |
| `GNINA_STUDIO_ENGINE_TIMEOUT_SECONDS` | optional, default 3600 |
| `GNINA_STUDIO_ENGINE_LIBRARY_PATH` | optional absolute directories for `LD_LIBRARY_PATH` (for example a cuDNN location) |
| `GNINA_STUDIO_NVIDIA_SMI` | optional absolute path of `nvidia-smi` |

This correction does not authorize scientific execution. Keep the engine disabled. The reported review-mode software acceptance does not authorize scientific execution or establish scientific validity. Engine-specific qualification remains Not run. There is no CPU fallback: no matching GPU means no run.

## GS-10A manual byte archives (API only; candidate)

Independent of execution and the existing snapshot/archive workflow, the backend can retain opaque manually imported files in a project-owned immutable record. Original bytes, SHA-256, server UUID and import metadata are retained, without parsing or claiming scientific association. See `docs/API.md` for the bounded record contract and protected-write policy. The Amber interface is unchanged except release labels; no new controls. Back up the entire stopped workspace before applying an overlay or using the new API. Explicit guarded project deletion also deletes its imported records. No per-record update/delete endpoint; no protection against arbitrary same-account SQLite writes. Do not treat a successful byte-integrity check as validation. Current review-only verification instructions are in `docs/TESTING.md`.

## GS-11-DEV-01 (v0.7.0)

The existing Save project control displays pending, failed and successful outcomes. A failed save remains visibly unsaved; retry explicitly. The sidebar **Check server** control refreshes local HTTP status on demand, with a five-second timeout. It does not check scientific capability. The page rejects mismatched release or mode responses. This paragraph records the earlier GS11-DEV-01 build, not the current FullInput acceptance status. A pending startup restoration cannot replace a workspace once saving begins. See the separate Builder handoff for installation and review acceptance.

Status is a snapshot of the most recent check, not continuous monitoring or engine readiness. The historical DEV-01 Builder review suite passed 196 Python and 55 Node cases; this does not establish owner acceptance or operational qualification.

## GS13-A — Download a saved project summary (v0.7.0 candidate)

For a saved project, obtain its recorded UUID from `GET /api/v1/projects`, then open
`http://127.0.0.1:8505/api/v1/projects/<project-uuid>/summary` in the browser. The API downloads a JSON metadata report; no new frontend controls are required. Use the existing review server with scientific execution disabled. The report contains saved identity, name, mode, demo marker and saved timestamp, snapshot checksum, file identities/names/roles and recorded sizes, stored-text checksums and optional preserved original-byte checksums, plus checked manual-import metadata. It excludes unsaved edits, file contents, notes, configuration, result values, engine data and historical archive snapshots (existing archive exports remain available). A successful integrity check is not source authentication or scientific verification; all three scientific flags remain false. See `docs/API.md` for the exact scope, limits and errors. This extension does not increment v0.7.0, qualify the operational release or complete GS-11.

## GS11-FULLINPUT-FIX01 — Data integrity correction (v0.7.0 retained)

This is a review-software correction, not operational qualification. The supplied FullInput archive differs from the earlier DEV03 candidate and includes pre-existing experimental execution-related code. Its existing default-disabled configuration and safeguards are not changed. A configured server is not evidence of operational readiness; keep execution disabled. The historical GS-09B instructions and API descriptions above are historical references only, not instructions for this candidate.

- A file-record selection is staged before commit; a failed read or oversize file rejects the selection with explicit feedback and leaves previous records intact. Single-slot selection rejects multiple files. Successful explicit single-slot replacement and clearing of obsolete result previews retain their existing meanings; unrelated uploaded artifacts no longer disappear because of their filename. Save is still required for persistence.
- Existing input selection fails closed if it would omit, merge, rename or substitute preview text for original input bytes. Multiple recorded files remain available for review but cannot be silently reduced to one request file. This does not add execution format or preparation support. File extension labels are recognition only, not proof of validity or qualification.
- Existing processing failures and non-success return codes are rejected rather than ignored. Log read and malformed API response errors are explicit. No new processing method or dependency was added.
- Historical FullInput behavior: decoded output previews were stored as text-only records. OP-FIX01 supersedes this transfer path: no new output preview is imported from an unverified association. Existing records are not rewritten or independently authenticated. Scientific flags remain false.

The review-mode test count is **209 Python and 76 Node (285)** in the Builder container. Four engine-specific Python suites, live browser acceptance, actual processing and scientific qualification were Not run. See `docs/TESTING.md` and the evidence package. The owner-verified GS-08B v0.5.1 (`43e99fd`, `gs08b-verified`) rollback archive is unchanged. Do not apply this overlay to that rollback reference.

## GS14A / v0.8.0 — stability candidate

Authenticated owner source commit `08e82d6bf76707283a8f91ee097821f0933135ad`; archive SHA-256 `2e4b2ffb36f303c7e75ad24fac4e8a1ddce5894b47dc089cbd01e625f7317f8c`. Untracked local launcher excluded and untouched. Review-mode software candidate only; no operational qualification, scientific execution, scientific verification, dependency changes or cross-application integration. All three scientific verification flags remain false.

### GS14A usage (review-mode only)

The workspace banner reports the configured local directory, location classification and path accessibility; it refreshes on startup, focus, online events and Check server. The current browser retains unsaved edits on failed requests, warns before leaving and uses a conditional save revision. If a conflict occurs, export your unsaved JSON using the existing export action, reopen the latest saved copy and reconcile deliberately. Do not blindly retry or overwrite. Existing named-project navigation confirms replacement; the rail collapsed preference is stored separately in browser localStorage.

Use **Backup saved project** to download an integrity-checked package containing the saved project, preserved original file bytes, owned immutable review archives and manual byte records. Save first if you intend to include current edits. Backups can contain private records; keep them local. **Restore backup** creates only an absent project with its original identity, rejects any collision and does not replace the currently open browser workspace. Open the restored entry from Projects. Larger projects (24 MiB stored total / 64 MiB JSON envelope), unverified historical previews and damaged current snapshots may require the existing cold workspace backup or archive recovery procedure. Keep the service stopped for a whole-workspace copy; include all database sidecars. A successful backup/restore checksum is not scientific verification. See docs/API.md for the contract and the Builder handoff for exact isolated installation and acceptance steps.

Builder review-mode evidence: 264 Python and 91 Node passed (355 total). This is not independent acceptance or operational readiness.

### GS25A-02 candidate: local workspace preference

A successful protected workspace selection records the directory in a private per-installation server-side preference. On restart the saved selection takes precedence over the launcher workspace default; missing or invalid saved storage prevents startup rather than selecting another project store. Existing project snapshots remain in their original SQLite workspaces. Browser storage is only a navigation convenience for server-saved projects. Backups remain separate. See the GS25A-02 sections in docs/API.md and docs/TESTING.md. The Settings Centre adapter must be reconciled with the current AI-2 frontend before accepting the integrated milestone.

### Per-Residue Energy Attribution (Optional — AtomDockExplain)

If `atomdockexplain` is installed in an isolated environment (e.g. `~/miniconda3/envs/dock-exp/bin/python`, or via `GNINA_STUDIO_ATOMDOCK_PYTHON`), `start_dockforge.sh` auto-detects it and enables the **Pose View → Interactions → Residue Energy (ADE)** tab for per-residue/per-atom energy decomposition, ProLIF cross-referencing, CSV export, and standalone HTML reports.
