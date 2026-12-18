# AmberFlow ↔ GNINA Studio integration plan

## General review software qualification — 2026-12-14

**Recorded baseline:** `GNINA-Studio-Scientific-Dev`, branch `main`, owner-reported commit `734ad03`. **Review gate: PASS — 541 tests** (286 general Python + 1 separate restart + 254 general Node); no reported failures. Python 3.12.16, Node.js 20.20.2; dependency consistency passed. The owner executed the suite; the supplied logs were reviewed, not independently rerun. See the [dated qualification record](GENERAL-REVIEW-QUALIFICATION-2026-12-14.md) for evidence and limitations.

The general review result applies to GNINA Studio only. AmberFlow remains independent, with separate source, environments and workspace data. No interoperability contract, bridge implementation or cross-application acceptance is established by the review tests. No AmberFlow changes are part of this documentation milestone.

The GS25A-07 / `1.2.1.dev0` label below is the retained development identity, not a newly authenticated version or release. This update changes documentation only; it does not establish scientific verification, distribution acceptance or publication readiness.

---

## Historical development records (not current acceptance instructions)

**Current build: GS25A-07 / v1.2.1.dev0 — proposed development identity, pending owner approval; review-mode software qualification only. No release or scientific qualification is implied.**

## GS25A-07 — Current candidate contract

The source baseline is GS25A-06 (base commit `a20be629967f68852dfed7078b9fe9195fbcd0b7` plus cumulative overlay). Backend health, OpenAPI, package version, title, sidebar, About and review launcher use `1.2.1.dev0`; the health milestone header and UI identify `GS25A-07`. API prefix `/api/v1`, existing data contracts, workspace preferences, and review safeguards are unchanged. No scientific implementation, scientific qualification, AmberFlow application changes or stable release promotion are authorized. Review-mode qualification uses `bash scripts/check.sh`; `bash scripts/qualify.sh` additionally requires exact distribution integrity. The manifests remain stale by design until source freeze; do not install this candidate as a permanent release. Owner and independent acceptance remain pending.

GS25A-06 supplied qualification: 242/242 frontend, 286/287 backend, 13/18 distribution (including 5/5 launcher); 541/547 overall. Historical results are not new test executions. See `docs/GS25A-07-QUALIFICATION.md` for this candidate's evidence.

This identity update does not implement a handoff or change either application’s interoperability contract.

---

Historical GS24A and earlier records (not current instructions):

**Current build: GS24A / v1.0.0 — Review and Visualization Edition, unaccepted distribution candidate. Recorded labels do not establish ownership. Scientific execution remains disabled by default and unauthorized; `execution_verified`, `association_verified` and `scientifically_validated` remain false.**

## GS24A — Permanent installation and release identity

Version 1.0.0, **Review and Visualization Edition**, is assigned to this candidate for qualification only; no stable release acceptance or Git checkpoint is asserted. The existing GS23B source and 489 applicable regression cases are retained, with release identity expectations updated. The annotation presentation contract, offline Mol*, frontend layout, database schema, execution restrictions and all three false verification flags are unchanged. `backend/config.py` defines current version and milestone; static UI and packaging labels are regression-checked. Health returns version `1.0.0` and `X-Studio-Milestone: GS24A`; neither establishes scientific readiness. The new permanent installer verifies exact source inventory and hashes, creates a version-specific application directory plus two version-specific shortcuts, and never overwrites existing releases or workspaces. See INSTALL.md and UPGRADE-ROLLBACK.md. ProLIF remains disconnected and unqualified; AmberFlow remains independent. Owner acceptance, including dependency consistency and interactive desktop/browser checks, is required before promotion. Proposed tag: `gs24a-v1.0.0-verified` (not created). Historical sections below describe prior builds, not current instructions.

## Historical GS23B — Versioned educational annotation presentation

Frozen frontend architecture, v1.0.0-RC1 candidate. The existing explicitly selected JSON illustration preview now accepts a bounded `gs-annotation-presentation-v1` envelope, with a unique recorded ID, exact active-project reference, source/version, recorded SHA-256 declarations, purpose and required unverified association/false flags. See [contract](ANNOTATION-PRESENTATION-V1.md) for fields and limitations. The prior static format remains unchanged. Reject missing provenance, unsupported versions, ambiguous identities and conflicting metadata. Exports recheck the current record; mandatory visible source and unverified labels survive optional visibility preferences. Full declarations appear in SVG metadata; PNG retains visible labels. The fixture is inert geometry, not calculated or inferred scientific annotations. No API routes, storage schema, engine, dependency or viewer architecture changes. Health milestone header, title, sidebar and About now identify GS23B; release version is unchanged. No ProLIF integration; prior compatibility assessment retained, owner-reported metadata distinct from tested compatibility. GS23A owner acceptance 19/19 reported, not independently reproduced by Builder. GS23B acceptance pending. Expected distinct applicable regressions: 272 Python, 207 Node, 10 distribution (489 total: 474 retained + 15 new). Unified qualification and strict inventory gates unchanged. See external evidence for actual results. All three scientific verification flags remain false.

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

No changes to AmberFlow, REINVENT4, ProLIF, scientific environments, execution or interoperability. The RC1 refinement is application-owned UI only; the existing review launcher and scientific safeguards are unchanged.

## Historical GS18A — Consolidated review distribution

No AmberFlow, REINVENT4, scientific dependency or interoperability changes. ProLIF 2.2.1 remains owner-reported in a separate base Conda environment and unqualified for this application. The distribution review launcher maintains application-local Python isolation and does not edit other environments.

## Historical GS16A — Environment compatibility and release preparation

No interoperability or external-environment changes. Existing base-environment ProLIF 2.2.1 installation is owner-reported and has not been inspected or qualified for the dedicated application environment. Application-local isolation deliberately prevents inherited Amber24/PLUMED Python paths from affecting supported review commands. Compatibility is undetermined; future interoperability requires separately reviewed dependency and evidence boundaries. No scientific processing, AmberFlow or REINVENT4 modifications.

## Historical GS15D — Figure export and existing-file downloads

No interoperability changes, AmberFlow or REINVENT4 modifications. Contextual downloads of existing files and archives do not establish an interoperability contract or scientific validation. Owner-reported ProLIF availability remains recorded only; no environment or scientific dependency changes.

## Historical GS15C — Scientific figure presentation

No AmberFlow or REINVENT4 changes. Static figure exports do not introduce an interoperability contract or independently verified scientific evidence. ProLIF availability is owner-reported only; no environment changes or integration.

## Historical GS15B-FIX03 — Unchanged interoperability boundaries

Presentation-only correction. AmberFlow and REINVENT4 remain separate and unchanged. ProLIF 2.2.1 availability in the base environment is owner-reported; no installation, copying, invocation or integration. No scientific execution or verification changes.

## Historical GS15B-FIX02 — GS15B-FIX02 / v0.8.2

Presentation-only subsection correction. AmberFlow and REINVENT4 remain separate and unchanged. No scientific integrations or dependencies, including ProLIF, are installed or used by this correction.

## Historical GS15B-FIX01 / v0.8.2

Frontend-only declutter; no AmberFlow, REINVENT4 or scientific dependency integration. ProLIF availability remains owner-reported. Existing boundaries and all false verification flags remain unchanged.

## GS15B / v0.8.2

Visualization layout and inert illustration presentation only. No AmberFlow or REINVENT4 changes, shared workspace, manifest exchange, calculation or scientific association. No integration of owner-reported ProLIF availability. Existing boundaries and false verification flags remain.

## GS15A / v0.8.1

Visualization presentation is local to GNINA Studio. No shared workspace, exchange contract, scientific association, AmberFlow source or REINVENT4 changes. No new dependencies or scientific verification. Existing integration restrictions remain in force.

OP-QA01-F01 corrections cover the local browser record-transfer guard and general saved-project server validation. They do not qualify any execution-linked association. No cross-application association or exchange is implemented; no AmberFlow source or workspace changes.
Goal: one workspace, two modules — docking (GNINA Studio) feeding MD (AmberFlow/AMMW) — with shared provenance. Nothing here is implemented yet. GS-07B3 (0.4.4, software acceptance approved) is a historical baseline and preserves generic file-record bytes locally; GS-07C (0.4.6, owner-reported accepted) adds targeted browser isolation protections. GS-08A (0.5.0, owner-confirmed) adds standalone synthetic job records; GS-08B (0.5.1, candidate) adds cancellation only. Neither authorizes integration or changes to AmberFlow source or workspace. The shared workspace described below is a future proposal; keep the applications and workspaces separate now.

GS-10A / v0.6.1 adds only local opaque manual byte archives. No handoff or interoperability contract is implemented; all scientific verification flags remain false. GS-09D operational qualification remains outstanding.

## Integration style (recommended)
Start with **file/manifest handoff**, not code merging. Merge code only after both apps have stable module boundaries.

1. **Shared contract:** `studio-handoff/v1` JSON manifest written by GNINA Studio, read by AmberFlow.
2. **Shared workspace root:** one `Studio-Workspace/` with `projects/<uuid>/docking/` and `projects/<uuid>/md/`.
3. **Shared design tokens:** the amber theme in one CSS file used by both UIs.
4. **Later:** one FastAPI gateway mounting `/api/v1/docking/*` and `/api/v1/md/*` routers; one job runner and GPU lock shared by both.

## Handoff manifest (draft, to be finalised)
- schema_version, project_id, job_id, created (UTC)
- receptor: file name, SHA-256 of original bytes
- ligand pose: file name, SHA-256, source job_id, pose rank, record index, recorded scores (CNNscore, CNNaffinity, minimizedAffinity) with units noted
- gnina version, command line, seed
- flags: execution_verified, association_verified, scientifically_validated (copied, never upgraded)
- limitations text

## Responsibilities
- GNINA Studio: docking, pose selection, validation, complex export (receptor + pose).
- AmberFlow: ligand parametrisation, solvation, MD, analysis, free-energy post-processing.
- Back-link: MD results reference the originating pose `job_id` + `pose rank`.

## Preconditions before building the bridge
- GS-10/11 done (real jobs with association).
- AmberFlow's frontend plan applied (see its own design plan) and R0 migration base stable.
- Decide ownership of ligand preparation (one module only, to avoid duplicate logic).

## Hosting notes
- `TrustedHostMiddleware` is currently hard-coded to 127.0.0.1/localhost; make it configurable (env var) at GS-15.
- Multi-user hosting needs auth, per-user workspaces, container sandboxing, quotas. Single-user local remains default.

GS-09B (0.6.0) adds a default-off GNINA execution core. It does not change this plan: no AmberFlow bridge exists, and no result parsing or association exists yet.

## GS-11-DEV-01 (v0.7.0)

GS-11-DEV-01 introduces no AmberFlow changes or exchange capability. Existing interoperability exclusions remain.

## GS11-FULLINPUT-FIX01 boundary

General data-integrity correction only. No handoff contract, shared workspace, AmberFlow source or interoperability changes. The supplied FullInput candidate remains unqualified, and all scientific verification flags remain false.

## GS14A / v0.8.0 — stability candidate

Authenticated owner source commit `08e82d6bf76707283a8f91ee097821f0933135ad`; archive SHA-256 `2e4b2ffb36f303c7e75ad24fac4e8a1ddce5894b47dc089cbd01e625f7317f8c`. Untracked local launcher excluded and untouched. Review-mode software candidate only; no operational qualification, scientific execution, scientific verification, dependency changes or cross-application integration. All three scientific verification flags remain false.

GS14A project backups are local GNINA Studio recovery artifacts only, not interoperability manifests. They do not establish scientific ownership or qualification and must not be used as an AmberFlow/REINVENT4 exchange contract.
