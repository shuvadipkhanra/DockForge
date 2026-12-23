# GNINA Studio — Project Goals

## General review software qualification — 2026-12-14

**Recorded baseline:** `GNINA-Studio-Scientific-Dev`, branch `main`, owner-reported commit `734ad03`. **Review gate: PASS — 541 tests** (286 general Python + 1 separate restart + 254 general Node); no reported failures. Python 3.12.16, Node.js 20.20.2; dependency consistency passed. The owner executed the suite; the supplied logs were reviewed, not independently rerun. See the [dated qualification record](docs/GENERAL-REVIEW-QUALIFICATION-2026-12-14.md) for evidence and limitations.

The general review regression milestone is complete for the recorded scope. Preserve local-first storage, project isolation, protected writes and original-byte integrity. Full browser coverage, complete backup byte-equivalence, scientific validation, publication readiness and release qualification remain open; do not mark these goals complete from this evidence.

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

### Recorded future platform roadmap

Owner-requested sequence, for planning only: GNINA → AutoDock Vina → Smina → AutoDock4 → DOCK6 → DiffDock. No support, interoperability, implementation or qualification is claimed for any of these future platforms. UI preview state remains independent of engine-specific logic.

## Historical GS20A — Final visualization refinement

Review and Visualization Edition remains v1.0.0-RC1, an unaccepted consolidated candidate. Pose View uses a shorter 2D heading and one empty-state prompt; zoom, reset and advanced label controls appear only with a valid illustration. Malformed records retain actionable errors. Supplied drawing labels receive a contrast outline; no geometry, annotation meaning, source provenance or scientific verification is altered. Native Mol* control borders and inactive icon contrast are strengthened; white remains the fresh default. Canvas sizing, automatic display, viewer assets, project persistence, download handlers, engine, launcher, dependencies and schema are unchanged. Existing project and scientific safeguards remain in force. ProLIF status is recorded in `release/PROLIF-COMPATIBILITY.md`: owner-reported installation, compatibility unqualified, not connected, not scientifically validated. Static examples are not ProLIF output.

Builder review-mode regressions: 271 Python and 168 Node passed, including three new presentation tests (all three failed before correction); five launcher harness tests passed using a disposable workspace and simulated browser opener. Static SVG/PNG checks passed; native browser navigation was blocked before page load. Dependency consistency failed on the existing shared-container MoviePy/Pillow conflict. Actual owner environment, native viewer/browser downloads, disconnected browser operation and physical owner recovery remain unqualified. The two distribution inventory tests are recorded separately in the final evidence package. No final release promotion or Git checkpoint.

## Historical GS19A — Distribution reconciliation

No application, engine, frontend, schema, launcher or dependency changes. The corrected complete distribution reconciles `release/source-inventory.tsv` and `SHA256SUMS`, and adds two distribution inventory checks. All 441 existing applicable cases remain included. See `release/PROLIF-COMPATIBILITY.md` (relative to application root) for the owner-reported environment and documentation-only assessment. RC1 remains unaccepted; local browser, dependency and recovery gates remain open. All scientific verification flags remain false.

## GS18A-FIX01 — Premium UI refinement

Feature freeze is maintained. GS18A-FIX01 changes only application-owned frontend presentation and guarded existing-record navigation, with tests and synchronized distribution guidance. No new scientific behavior or storage changes. Final release gates are unchanged.

## Historical GS18A — Consolidated review distribution

Feature freeze: GS18A consolidates existing review and visualization features and adds distribution-only helpers. No operational or scientific readiness is claimed. The RC1 label identifies a proposed distribution candidate, not an accepted release. See `RELEASE-NOTES.md` for open gates.

## Historical GS16A — Environment compatibility and release preparation

GS16A is application-local environment isolation and release preparation. Review commands use the active dedicated prefix and ignore inherited Python environment paths. The local status command reports installed distribution metadata, not scientific compatibility or operational readiness. ProLIF 2.2.1 in base Conda is owner-reported; compatibility is unestablished. Keep scientific dependencies and other environments separate. Independent and local review acceptance remain required.

## Historical GS15D — Figure export and existing-file downloads

GS15D is a bounded, presentation-only milestone: provide contextual read-only downloads of existing project files and archives, with explicit provenance and integrity checks. No structure generation, interaction calculation, new scientific annotation, scientific dependencies or operational promotion. ProLIF 2.2.1 in base Conda remains owner-reported and not integrated.

## Historical GS15C — Scientific figure presentation

Presentation-only candidate: improve static educational figure quality, vector export and native viewport contrast without changing the approved layout, scientific processing, or storage. No new interaction annotations or scientific dependencies. Owner-reported ProLIF 2.2.1 in base Conda is recorded only, not integrated. No promotion until independent and local acceptance.

## Historical GS15B-FIX03 — Clean UI and smart navigation

Owner-approved frontend-only refinement of v0.8.2; not a new release or scientific capability. Prioritize canvas space, existing-record display, accessible compact controls and project isolation. Local acceptance at 1366 × 768, 1600 × 900 and 1920 × 1080 remains mandatory before promotion; no new scientific processing or operational qualification.

## Historical GS15B-FIX02 — Dedicated Pose View architecture

GS15B-FIX02 supersedes the rejected mixed layout with a presentation-only separation of Docking project and Pose View. Version remains 0.8.2, unqualified. Local browser acceptance at 1366×768, 1600×900 and 1920×1080 is required before promotion. No scientific functionality or operational qualification is introduced.

## Historical GS15B-FIX01 / v0.8.2 — declutter refinement

Presentation-only correction to the GS15B candidate, not a new release or scientific capability. Improve canvas space with closed-by-default panels, a single divider and compact context/toolbar; preserve existing controls and project-specific isolation. No operational qualification.

## GS15B / v0.8.2 — presentation refinement candidate

Improve layout and static illustration readability only. Collapsible panels, split resizing and aspect-ratio lock are browser presentation settings. Explicit supplied vector geometry and fixed presentation categories do not establish molecular interactions or associations. No scientific calculation, engine changes, operational qualification or cross-application integration. GS15A is the retained source baseline; its independent/local acceptance is not established by this task. ProLIF 2.2.1 availability remains owner-reported only.

## GS15A / v0.8.1 — visualization candidate

Scope limited to presentation of existing viewer content and explicitly labeled static/recorded generic annotations. The three viewing modes and browser-local figure preferences do not compute interactions, alter scientific files, validate scientific outcomes or extend execution. This candidate does not close GS11 or operational qualification. Design references are conceptual; no third-party visualization or scientific dependencies were added. Owner reports ProLIF 2.2.1 in base Conda; no independent environment verification or integration. GS14A remains the starting stability candidate, not a new qualified checkpoint.

OP-QA01-F01: fail closed for unverified automatic record transfers and validate explicit saved-project references at the general snapshot server boundary. This is a storage-integrity correction, not independent ownership verification. Independently verified association remains an unresolved prerequisite for any future transfer. This correction is not operational qualification or a new roadmap milestone.

Status date: 2026-12-07 · Last fully qualified baseline GS-08B (0.5.1), owner-confirmed commit `43e99fd`, tag `gs08b-verified` · GS-09B (0.6.0): review-mode acceptance reported; engine-specific qualification Not run · GS-09C: documentation-only capability representation; scientific execution disabled by default and not authorized. `execution_verified`, `association_verified` and `scientifically_validated` remain false.

## 1. Mission
A local-first, browser-based studio for GNINA molecular docking that produces **traceable, reproducible, publication-ready** results (long-term objective, not achieved), and that later plugs into the AmberFlow (AMMW) MD workspace as one module of a single computational-chemistry suite.

## 2. Non-negotiable principles
1. **No unverified science.** Never label output validated, verified or reproduced unless a recorded check says so. Existing flags (`execution_verified`, `association_verified`, `scientifically_validated`) stay false until the code that earns them exists.
2. **Provenance first.** Every result must trace to: job ID → exact input bytes (SHA-256) → exact command line → engine version → hardware/driver → timestamps → logs.
3. **No invented data.** Demo data stays visibly labeled. Never fabricate scores, citations, flags, versions or benchmark numbers. If unsure, mark "verify against installed `gnina --help` / source" and ask.
4. **Review before run.** Each capability ships in this order: read-only display → dry run → execution → validation.
5. **Security by default.** Loopback only until a hosting milestone. Command lines are built as argv lists (never `shell=True`), paths confined to the workspace, uploads size-limited.
6. **Small verified milestones.** One milestone = one scope, tests, acceptance checklist, docs update, git tag (`gsNN-verified`) only after the user reports local acceptance.

## 3. Definition of "publication-ready"
A user can export one bundle containing:
- Original input files (bytes + SHA-256), prepared inputs, config, exact command line
- GNINA version/build, CNN model names, seed, CPU/GPU info, driver/CUDA version
- Raw output (SDF/log) and parsed results CSV linked to the job ID
- Validation evidence (redocking RMSD, replicate seeds, enrichment if actives/decoys supplied)
- Figures (300+ dpi PNG/SVG): pose overlays, score distributions, interaction maps
- Auto-drafted Methods paragraph built only from recorded values, plus a citation list
- A manifest tying everything together, with limitations stated

## 4. Roadmap (each = one vibe-coding session set)
| ID | Goal | Execution? |
|---|---|---|
| GS-07B2 | All 11 actionable findings closed within tested scope; owner software acceptance passed | No |
| GS-07B3 | Generic file-record **original bytes** (canonical base64), separate raw-byte SHA-256, text preview, legacy compatibility; software acceptance passed | No |
| GS-07C | Targeted project isolation and stale browser response protection; owner-reported accepted | No |
| GS-08A | Standalone fixed synthetic job records, lifecycle, progress, logs and restart interruption; owner accepted | No scientific execution |
| GS-08B | Fixed synthetic-job cancellation and transactional demo-only migration; candidate | No |
| GS-08 | Environment probe: gnina binary path, version, CUDA/GPU (`nvidia-smi`), WSL/Linux check; stored with project | No (probe only) |
| GS-09 | Typed job spec (pydantic) → **dry-run command builder**; show + hash the command | No |
| GS-10 | Execution: subprocess runner, single-worker queue with GPU lock, per-job directory, live log, cancel, timeout | **Yes** |
| GS-11 | Result ingestion tied to job ID (parse output SDF properties + log); closes `association_verified` | Yes |
| GS-12 | Validation module: redocking RMSD, seed replicates, optional enrichment (ROC/EF) with user-supplied actives/decoys | Yes |
| GS-13 | Publication export bundle + Methods/citation generator | No |
| GS-14 | AmberFlow bridge (see `docs/AMBERFLOW-INTEGRATION.md`) | No |
| GS-15 | Hosting hardening: auth, containerization, per-user workspaces, quotas, configurable allowed hosts | Yes |

## 5. Refactor needed before GS-10
`frontend/index.html` is ~76 KB with one inline script of ~66 long functions. That is hard to diff, test and vibe-code safely. Before execution work, split into static files (`app.js` as ES modules: api, state, viewer, results, files, config), keep it build-free, and keep the Node tests.

## 6. Hardware note
Hardware previously recorded in project notes: RTX 4090 and RTX 3050 (not independently verified here). These descriptions do not establish present availability, compatibility, use, performance or support for multiple devices. No hardware selection or scientific computing mode is authorized by this roadmap. See the README capability table for current Studio limitations. Roadmap entries are historical/planning references, not implemented or qualified capabilities.

## 7. Vibe-coding workflow
1. Paste the milestone spec (scope, out-of-scope, API shape, acceptance tests).
2. Ask the AI for tests **first**, then code, as a patch overlay with only changed files listed.
3. Run `bash scripts/check.sh` + `node --test`; paste real output back.
4. Do the browser acceptance list; report pass/fail honestly.
5. Update README/API/TESTING/DEVELOPMENT-STATUS in the same patch; bump version in `config.py`, `pyproject.toml`, tests and HTML title.
6. Commit and tag only after the user reports acceptance.

## 8. Open questions for the owner
- Target audience for hosting: your lab/students only, or public users?
- Input scope for v1 execution: single receptor + ligand files only, or SMILES→3D prep too (needs a toolkit such as RDKit/Open Babel; licence review)?
- Windows users: WSL2 required for GNINA? (verify against the GNINA release you install)
- Licensing: check GNINA and bundled-tool licences before redistributing or hosting.

GS-08B audit and owner acceptance completed. Dashboard, additional workloads and scientific execution are excluded. Other roadmap entries are historical proposals only, not authorization.

## GS-10A scope boundary

Local manual byte archives are an independent storage milestone. The candidate records opaque bytes and receipt metadata, not verified execution or scientific results. No scientific feature authorization or substitution for outstanding GS-09D qualification. Existing future roadmap items remain proposals rather than current implementation instructions.

## GS-11-DEV-01 (v0.7.0)

GS-11-DEV-01 improves general GUI reliability: explicit save status and local service status refresh. No scientific execution or operational docking readiness is established; the existing separate qualification dependency is unchanged.

### GS13-A scope boundary

The v0.7.0 candidate adds a metadata-only saved-project summary independent of scientific execution. It records existing identifiers, saved/receipt timestamps, recorded file metadata and scoped checksums without interpreting result values. This is not scientific reporting or a publication-ready export bundle and does not close GS-11 or qualify operational execution. Existing archive export remains unchanged.

## GS11-FULLINPUT-FIX01 scope boundary

Correct only general data preservation, explicit rejection and truthful provenance in the supplied FullInput candidate. Refuse lossy selections rather than extend scientific execution. No advancement of the operational roadmap, no scientific qualification and no change to the qualified GS-08B rollback reference. All three verification flags remain false.

## GS14A / v0.8.0 — stability candidate

Authenticated owner source commit `08e82d6bf76707283a8f91ee097821f0933135ad`; archive SHA-256 `2e4b2ffb36f303c7e75ad24fac4e8a1ddce5894b47dc089cbd01e625f7317f8c`. Untracked local launcher excluded and untouched. Review-mode software candidate only; no operational qualification, scientific execution, scientific verification, dependency changes or cross-application integration. All three scientific verification flags remain false.

GS14A improves local workspace stability, conflict-aware saves, bounded create-only project backups and interface preferences. It is not GS-11 completion or a bridge to another application. Future interoperability remains deferred.

GS25A-02 candidate: persistent, server-owned workspace configuration for general project storage; never migrate or delete projects during selection. Settings Centre integration and full release qualification require separate acceptance. No scientific verification is asserted.
