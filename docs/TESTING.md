# Verification — GS25A-07 (1.2.1.dev0)

## General review software qualification — 2026-12-14

**Recorded baseline:** `GNINA-Studio-Scientific-Dev`, branch `main`, owner-reported commit `734ad03`. **Review gate: PASS — 541 tests** (286 general Python + 1 separate restart + 254 general Node); no reported failures. Python 3.12.16, Node.js 20.20.2; dependency consistency passed. The owner executed the suite; the supplied logs were reviewed, not independently rerun. See the [dated qualification record](GENERAL-REVIEW-QUALIFICATION-2026-12-14.md) for evidence and limitations.

The actual entry point was `bash scripts/check.sh`; `scripts/review-suite.sh` is a sourced helper, not a standalone runner. The Python general gate reported 286 passed, 1 deselected (18.07 s); the separately executed restart gate reported 1 passed (1.94 s). Node reported 254 passed, 0 failures, skips or cancellations (631.972151 ms). The recorded terminal exit code was 0. Both Python gates emitted a non-blocking Starlette/httpx TestClient deprecation warning; do not change dependencies solely to suppress it. Distribution and comprehensive browser acceptance are separate and were not established by this run.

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

Expected applicable suites: 271 Python, 165 Node, five separate packaging checks (441 total). All prior cases remain represented; the single old Docking-manual-only expectation in `test_smart_navigation.cjs` is intentionally superseded by a stronger automatic-display and 2D-deferral assertion. Eight new frontend checks cover normal automatic display, stale/ambiguous rejection, compact layout contracts, local icons, archive disclosure keyboard behavior, fullscreen state, nonredundant selector rendering and settings-icon persistence. Tests-first and final logs belong to GS18A-FIX01-Evidence.zip. Live browser/viewport checks remain separate; passing Node tests are not screenshots or native browser qualification. Five engine-specific suites remain excluded from review qualification.

## Historical GS18A — Consolidated review distribution

Retained review coverage is 271 Python plus 157 Node cases (428 total); the five engine-specific suites are retained but excluded from review qualification. Release identity assertions are updated only for the new candidate label. Distribution-specific launcher tests are separate; actual clean-extraction logs are in GS18A-Evidence.zip. GS17A passed 428/428 but dependency consistency failed and browser acceptance was blocked. Do not infer that the owner environment or native browser behavior is qualified.

## Historical GS16A — Environment compatibility and release preparation

GS16A review-mode checks use the isolated Python helper. New inert tests cover poisoned Python paths, wrong PATH interpreter, prefix validation, local metadata reporting, and dependency-check failure preventing test execution. Five existing engine-specific suites remain excluded from review-mode qualification; no test is deleted. Dependency consistency must be reported separately, not inferred from passing tests. Builder results on Linux, Python 3.13.5 and Node 22.16.0: nine input archives and 84 GS15D source hashes matched. Seven tests failed before implementation, then all seven passed. Final review suite: **271 Python + 157 Node = 428 passed**, including 421 retained and seven new; both exit 0, no Python test warnings shown. Actual startup and restart with inherited synthetic foreign Python paths passed, health reported review mode and engine_execution false, offline asset bytes matched, and the disposable project database checksum was unchanged after reopening. The application-local environment status command passed. `pip check` exited 1 because of the pre-existing shared-container MoviePy/Pillow conflict (MoviePy 2.2.1 requires Pillow <12.0; installed 12.3.0); a pip cache warning was also printed. The check script stopped before tests, as intended; review regression suites ran separately using the isolated interpreter flags. The container uses a Python virtual environment with simulated Conda activation variables; actual owner Conda qualification, browser acceptance, scientific dependency compatibility and engine-specific tests: Not run. No installations.

## Historical GS15D — Figure export and existing-file downloads

All eight input archive fingerprints and 83 GS15C source hashes matched. Ten initial tests failed on the unchanged baseline, then passed; three follow-up menu/export tests passed, and an XML-character test failed before its correction. Final review-mode suite: **264 Python + 157 Node = 421 passed** (407 retained, 14 new), both exit 0, Python output shows no warnings. Static renderer SVGs parsed successfully and independently rasterized to white/dark/transparent 2000 × 1500 and minimum-size 640 × 480 PNGs with matching corner RGBA. Live review health returned v0.8.4, review mode, engine_execution false. Ordinary Chromium navigation returned ERR_BLOCKED_BY_ADMINISTRATOR before page load. Genuine screenshots, native browser downloads, live viewer and viewport measurements: Not run. Existing behavioral assertions remain unchanged; three release-identity test files updated only for v0.8.4. Engine-specific suites are excluded from review-mode verification. No scientific processing or dependency installation.

## Historical GS15C — Scientific figure presentation

All 82 FIX03 files and seven archive fingerprints matched the retained manifests. Tests-first: six failures, one pass. Focused visualization suite: 29/29 passed. Full review-mode suite: **264 Python + 143 Node = 407 passed**, including all 400 retained cases and seven new. Both exit 0; Python reported no warnings. Only release-identity literals changed in three existing test files. Static renderer SVGs were parsed and independently rasterized with white, dark, transparent and minimum-size backgrounds; dimensions and expected corner RGBA passed. Review-server health returned v0.8.3, mode review, engine_execution false. Ordinary Chromium navigation failed before page load with ERR_BLOCKED_BY_ADMINISTRATOR. Genuine screenshots and live native controls/browser export: Not run. No dependency check or installation. Live browser rendering and native viewer controls require local acceptance. Existing mocked SVG/PNG export and project-isolation tests are retained. The seven new tests check fresh background, native CSS scope, static geometry and identification, aspect scaling, small-canvas bounds, label offsets and project isolation. Engine-specific tests are excluded from review-mode verification.

## Historical GS15B-FIX03 — Actual verification

All 81 FIX02 source SHA-256 entries matched. Eight new tests failed on the unchanged baseline; two further edge tests failed after the initial correction and were resolved (a third navigation check already passed). The final focused suite passed 72/72. Full review-mode results: **264 Python and 136 Node passed (400 total; 389 retained and 11 new)**, exit 0. Existing tests unchanged. Python output contained no warnings. Ordinary Chromium navigation returned ERR_BLOCKED_BY_ADMINISTRATOR before page load. Genuine screenshots, requested live viewport measurements, Mol* interaction and live export/browser acceptance: Not run. The bundled native controls were inspected statically, not live-tested. Five engine-specific Python suites and dependency check: Not run. No installations. See handoff for commands and evidence.

## Historical GS15B-FIX02 — GS15B-FIX02 verification

All 80 baseline source digests matched the retained FIX01 manifest. Five new tests failed before implementation; final focused suite 34/34 passed. Complete review-mode regression: **264 Python and 125 Node passed (389 total; 384 retained and five new)**. Existing test files and assertions remain unchanged. Review-only server health: v0.8.2, mode review, engine_execution false. Ordinary Chromium navigation returned ERR_BLOCKED_BY_ADMINISTRATOR before page load; genuine screenshots, desktop layout measurements at the requested sizes, live Mol* and native browser checks: Not run. Five engine-specific Python suites: Not run. No dependency changes or installations. See handoff for the actual evidence and local acceptance.

## Historical GS15B-FIX01 verification

Reconstructed all 79 GS15B files against the retained manifest. Tests-first: seven failures on the unchanged baseline. Corrected focused visualization tests: 29/29 passed. Full review-mode suite: **264 Python and 120 Node passed (384 total; 377 retained and seven new)**. Existing test files are unchanged. Review health returned version 0.8.2, mode review and engine_execution false. Chromium navigation was blocked by administrator policy (ERR_BLOCKED_BY_ADMINISTRATOR). Genuine mode screenshots, live Mol* and native browser exports: Not run. Engine-specific tests: Not run. No new dependencies or installation. Existing browser export mocks are retained.

## Historical GS15B candidate verification

GS15A reconstructed source matches all 78 retained manifest entries; baseline review-mode results 264 Python and 104 Node passed (368). Eight tests written before implementation failed; after implementation all 21 focused new/retained tests passed. A follow-up project-mode selector test failed before correction; final focused suite 22/22 passed. Complete review-mode regression: **264 Python and 113 Node passed (377 total; 368 retained plus nine new)**. Only release identity literals were updated in the three existing release test files. The exact review-only server returned healthy version 0.8.2, mode review and engine_execution false. Chromium navigation failed with `ERR_BLOCKED_BY_ADMINISTRATOR`; no genuine application screenshots or actual browser canvas exports were produced. Static renderer checks parsed the generated SVG and independently rasterized white/dark/transparent examples at 2000 × 1500 pixels; expected corner color/alpha passed. Retained mocked PNG and project-switch checks pass. Five engine-specific suites, live browser acceptance, native Mol* rendering and operational qualification: Not run. No dependency changes. The shared environment still reports the unrelated MoviePy/Pillow conflict. See GS15B handoff and logs for reproduction.

## Historical GS15A candidate verification

Starting GS14A source reconstructed from the authenticated owner archive and GS14A overlay; all 77 source digests matched the retained candidate manifest. Original tests-first run: 10 failed. Initial targeted corrected run: 10 passed. Three additional tests (same-source position preservation, bounded mocked PNG export, project-switch suppression of pending PNG downloads) gave one failure and two passes before the follow-up correction; final focused Node suite 13/13. Intermediate full run: 263 Python passed, one release-document identity failure; 101 Node passed. Final cumulative review-mode results: 264 Python and 104 Node passed (368 total; all 355 retained cases plus 13 new). Raw evidence is included in the Builder handoff package. Release-identity literals only were updated in three existing test files; all other assertions retained. Tests use inert fixtures, not scientific execution. Browser attempt failed at navigation with `ERR_BLOCKED_BY_ADMINISTRATOR`; no genuine application screenshots, live browser PNG, Mol* rendering or fullscreen/resize qualification claimed. Independent static renderer verified code-generated white/transparent 900 × 650 SVGs and 1800 × 1300 PNGs; those examples are not browser captures. Five engine-specific suites, owner acceptance and operational qualification: Not run. No dependency modifications. See GS15A handoff for local review-only steps and limits.

## Historical GS14A review-mode qualification

Authenticated owner baseline: 237 Python and 83 Node passed (320 retained). Initial tests-first suite: 20 Python failures and one pass; five Node failures. Six follow-up Python tests exposed two additional defects before their corrections; three follow-up Node tests exposed one additional defect. Final new focused suites: 27 Python and eight Node passed. Complete review-mode suite: **264 Python and 91 Node passed (355 total)**, both exit 0, Linux Python 3.13.5 / Node 22.16.0. All previous assertions retained except literal release identity updated to v0.8.0 / GS-14A. No new dependencies. Shared container pip check exit 1: unrelated MoviePy/Pillow version conflict; owner environment check Not run. No warnings in the final pytest summary. The five engine-specific Python suites, actual browser acceptance, real workspace compatibility, cold physical recovery and operational qualification: Not run. Test data were inert synthetic records in disposable workspaces. See Builder handoff and raw logs.

## Historical GS11-OP-FIX02 review qualification

Exact Operational + OP-FIX01 baseline reconstructed from supplied archives, all 72 source hashes match the previous candidate manifest. Linux, Python 3.13.5, Node 22.16.0. The first 25 new tests were written before implementation: 23 failed and two passed. The finalized 28-case suite, including three additional coverage cases, was also run against a separate unchanged baseline: 24 failed and four passed. Corrected focused suite: 28/28 passed. Full review-mode suite: **237 Python and 83 Node passed (320 total)**, retaining all 292 baseline cases without altering their assertions. Synthetic tests use direct API calls, a disposable SQLite workspace, and compare unchanged database bytes on rejection. No engine activation, browser acceptance, operational qualification or independent acceptance: Not run. See the handoff and raw evidence for scope and reproduction.

## Historical GS11-OP-FIX01 review qualification (retained evidence)

Exact Operational ZIP SHA-256 `4fe079c69a1817771a32a5be87d99274db423cb97c0c400307a5af8df0d4fa6b` matches QA01 evidence. Linux, Python 3.13.5, Node 22.16.0. Tests-first focused run on unchanged UI: 13 passed, 10 failed. An intermediate test extraction issue was corrected by moving the message helper within the tested source slice; the final focused run passed 23/23. Complete review-mode regression: **209 Python and 83 Node passed (292 total)**. Seven new cases; three of the 76 previous Node cases now require rejection rather than the superseded output-import behavior. Original tests are preserved in evidence. Other 282 prior cases retain their assertions. Inert test records only; no scientific execution. Five engine-specific suites, browser acceptance, operational qualification and independent acceptance: Not run.

Use a disposable workspace with execution disabled. Current review-only commands (not historical commands below):

```bash
python -m pytest -q -p no:cacheprovider --ignore=tests/test_engine_api.py --ignore=tests/test_engine_core.py --ignore=tests/test_engine_full_inputs.py --ignore=tests/test_engine_output_api.py --ignore=tests/test_engine_project_link.py
node --test tests/*.cjs
```

Historical OP-FIX02 focused: `python -m pytest -q -p no:cacheprovider tests/test_project_record_association.py`. Prior frontend-focused command: `node --test tests/test_fullinput_integrity_ui.cjs tests/test_unverified_record_ui.cjs`. See the evidence handoff for isolation and installation prerequisites.

## Historical GS11-FULLINPUT-FIX01 review qualification (superseded)

Builder Linux container, Python 3.13.5, Node v22.16.0, pytest 9.0.2. Supplied FullInput ZIP SHA-256 `1cfa9d8a3a1f70f5bdfe4b4b38f8a6082b128ae8f380ae51e224028b0ec2f38c`; measured fingerprint, not authenticated against an independent owner manifest. The unchanged supplied baseline Node suite had 58 passes and two failures due to VM cross-realm object equality (identical serialized values). Exact expected field comparisons are retained using a JSON round-trip. The initial 13 new frontend tests on unchanged source gave 12 failures, one pass; the two new inert processing error tests failed. Three additional preview-provenance tests failed on the intermediate correction before their implementation. Final focused frontend tests 16/16; inert Python error tests 2/2. Final review-mode suites **209 Python and 76 Node passed** (207 existing Python and 60 existing Node cases, plus 18 new cases). No previous DEV03 reconstruction or historical test restoration; the FullInput archive has different coverage. Existing storage tests ran in disposable fixtures. Real processing, external executables, scientific tests, browser acceptance and owner acceptance: **Not run**. `pip check` in the shared development container exited 1 (unrelated MoviePy/Pillow conflict); no dependencies installed or changed.

The following historical commands are retained as dated evidence, not current instructions.

```bash
python -m pytest -q --ignore=tests/test_engine_api.py --ignore=tests/test_engine_core.py --ignore=tests/test_engine_full_inputs.py --ignore=tests/test_engine_output_api.py
node --test tests/*.cjs
```

Focused: `python -m pytest -q tests/test_fullinput_error_integrity.py` and `node --test tests/test_fullinput_integrity_ui.cjs`. The Python tests inject inert stubs, not real molecular operations. The frontend tests use synthetic text and mocked API responses only. See handoff for numbered acceptance and rollback instructions.

## Historical evidence — not current test counts
GS07B2-BUILDER-02 reconstructed the supplied GS-07A + GS-07B1 + reconciliation source. The expanded tests were written before correction and executed against the rejected 0.4.1 candidate. Python: 35 failed, 34 passed (exit 1); Node: 3 failed, 6 passed (exit 1). The prior 31 Python and 5 Node tests were among the passes. Some new checks already passed and are retained. The release and documentation regressions target the supervisor's 0.4.2 corrective contract; prior reconciliation already corrected some historical issues. Final corrected suite: **69 Python passed (exit 0), 9 Node passed (exit 0)**. The supplied GS-07A was also rerun (22 Python / 5 Node), and the unchanged rejected reconciliation candidate was rerun (31 Python / 5 Node), all exit 0. Inline JavaScript syntax check passed. The separate evidence bundle includes complete before/after outputs and a compatibility probe: GS-07A created a synthetic legacy project/archive, 0.4.2 read identical project and archive with unchanged database SHA-256, and comparison flags stayed false. The probe also confirmed 4096-byte capture accepted, 4097 bytes rejected, a chunked oversized request rejected early, cross-origin 403, wrong media type 415, invalid JSON 422; rejected requests left the DB unchanged. All records used by tests are disposable synthetic records. No new dependencies.

Environment: Linux x86_64, Python 3.13.5, FastAPI 0.128.2, Pydantic 2.13.5, HTTPX 0.28.1, pytest 9.0.2, Uvicorn 0.48.0, SQLite 3.46.1, Node v22.16.0. Shared container pip check exit 1: unrelated MoviePy 2.2.1 requires Pillow <12.0; installed 12.3.0. No packages installed or changed. Full named-Conda `scripts/check.sh`: Not run here. Workstation qualification requires a clean dependency check. Actual Git commit/tag authentication is not possible from the ZIP alone. Process restart of 0.4.2 was independently passed by AUDIT-02, which reproduced 69 Python and 9 Node passes and closed the original nine findings within tested scope but rejected that candidate for AUD2-03 and AUD2-04.

## GS07B2-BUILDER-03 actual evidence
Reconstructed exact 0.4.2 from GS-07A and its cumulative corrective ZIP. Baseline: 69 Python and 9 Node passed, exit 0. Corrected tests-first expectations and added 8 Python cases and 7 Node cases (including follow-up toolbar wiring and malformed JSON regressions). On unchanged 0.4.2 with final expanded tests: 15 failed, 62 passed (Python); 7 failed, 9 passed (Node), exit 1 in each suite. Initial tests-first logs and the follow-up test-before-fix logs are retained. The new tests cover invalid current identity/schema/checksum, valid historical archive retrieval and exact equality, archive corruption, project scope, absent/invalid IDs, manifest v1 and comparison v2, saved-project recovery, failed preview with available export, toolbar binding, malformed and unsupported response versions and non-JSON error handling. Updated current-corruption assertions preserve the five current-content rejections and permit the two archive reads. Release expectations intentionally target 0.4.3. No dependencies installed. Final corrected source: **77 Python and 16 Node passed, both exit 0**, in the Linux development container (same component versions as historical evidence above). Shared environment pip check remains exit 1 for the unrelated MoviePy/Pillow conflict; named Conda check not run. Complete logs, test sources and fresh ZIP reapplication evidence are in the evidence package.

## Historical GS-08A local acceptance procedure (retained reference)

Stop the server and back up source and workspace. First obtain the owner GS-07C full-source archive and verify its expected SHA-256 `249cd77b10d7d104c8aea5e97d0149db3bbe2f8d057987ec399c4684ca1543f1`; compare the complete extracted source inventory against `owner-baseline.sha256` in the reconciliation evidence. Only after a match and Supervisor authorization apply `GNINA-Studio-GS08A-Final.zip` directly over GS-07C (0.4.6). If the source differs from the authenticated owner inventory, stop. Do not test on valuable projects. Activate the existing environment and run from the application root:

```bash
conda activate gnina-studio
bash scripts/check.sh
node --test tests/*.cjs
```

Expected: pip check reports no broken requirements; 125 Python tests and 47 Node tests pass. Record actual output and stop qualification if any fail. For the inline syntax check:

```bash
python - <<'PY'
from pathlib import Path
from html.parser import HTMLParser
import tempfile, subprocess
class Scripts(HTMLParser):
    def __init__(self):
        super().__init__(); self.active = False; self.scripts = []
    def handle_starttag(self, tag, attrs):
        if tag == 'script' and 'src' not in dict(attrs):
            self.active = True; self.scripts.append('')
    def handle_data(self, data):
        if self.active: self.scripts[-1] += data
    def handle_endtag(self, tag):
        if tag == 'script': self.active = False
p = Scripts(); p.feed(Path('frontend/index.html').read_text(encoding='utf-8'))
assert len(p.scripts) == 1
with tempfile.TemporaryDirectory() as d:
    path = Path(d) / 'inline.js'
    path.write_text(p.scripts[0], encoding='utf-8')
    subprocess.run(['node', '--check', str(path)], check=True)
PY
```

Use a disposable workspace; keep the same shell and value across server restarts. Open a private browser window to avoid restoring browser-local projects from the real workspace.

```bash
export GNINA_STUDIO_WORKSPACE="$(mktemp -d)"
printf 'Acceptance workspace: %s\n' "$GNINA_STUDIO_WORKSPACE"
bash scripts/start.sh
```

1. [ ] Open http://127.0.0.1:8505 and hard refresh. Check title and rail GS-08A / 0.5.0; health and OpenAPI version 0.5.0, health mode review, engine_execution false.
2. [ ] Create a named disposable project; import a harmless synthetic text fixture through the generic Files input, save, reopen, rename and save. Check retained project behavior and separate legacy browser copy functionality using only disposable browser records if available.
3. [ ] Open Archives, capture saved snapshot, export archive JSON; compare with saved project. Expect unchanged file and review content, identical snapshot, all three comparison verification flags false; comparison JSON schema_version 2, archive manifest schema_version 1.
4. [ ] Edit notes without saving, then compare. Expect comparison to use the saved snapshot, not unsaved browser edits. Save notes and compare again; expect notes changed and original archive unchanged.
5. [ ] Export comparison JSON, compare its IDs and hashes against archive and saved records; check it distinguishes stored-text and optional raw-byte hashes and opaque rows, not scientific verification. Export original archive again and confirm the exact snapshot string and digest match the original export.
6. [ ] Create a second disposable project; its archive list must not contain the first project's archive. Return to the first project and compare again.
7. [ ] Stop server with Ctrl+C, restart with the same disposable workspace and reopen project in a private browser window; repeat archive retrieval and comparison.
8. [ ] With internet unavailable but loopback accessible, verify the existing local Mol* viewer loads a benign already-available visualization fixture and normal controls work. Check local JS/CSS requests and browser console. No molecular computation is requested.
9. [ ] Export needed disposable records before testing project deletion (archives cascade); ensure the second project is unaffected. Verify demo labels when using existing synthetic demo records.
10. [ ] Run retained and new integrity regressions with synthetic fixtures only: changed size/extra metadata, relative file order, timestamp-only equality, invalid stored records (409, unchanged database), invalid file fields (422), request caps (413) and latest comparison request wins. Do not directly edit real workspace databases.
11. [ ] Recovery: using only a disposable synthetic fixture, capture/export a valid archive, then use the evidence-package recovery fixture (creates its own fresh disposable workspace) to simulate a damaged current project. In a fresh private browser session, Projects → View archives → Export archive JSON must work without opening the damaged project or changing the workspace. If the damaged current project is already open, workspace Archives must display historical archives and a preview error; capture unavailable, compare disabled. Compare exported snapshot and manifest with the pre-damage export. Current GET/preview/capture/save/comparison must still fail (409), archive checksum/identity failures remain 409, cross-project retrieval 404. Do not delete the damaged project or edit a real workspace.
12. [ ] Run comparison VM tests for unsupported historical v1, unknown version, missing fields, non-JSON and false verification flags; controlled error with archive view preserved and no comparison export. Live mixed-version behavior is not qualified.
13. [ ] Original-byte acceptance: in a disposable directory, create `synthetic.bin` with the literal bytes `EF BB BF 41 0D 0A FF 00` (e.g. `python -c "from pathlib import Path; Path('synthetic.bin').write_bytes(bytes.fromhex('efbbbf410d0aff00'))"`). In Files, import via the generic extra-file input. Save, reopen and download original; compare original and downloaded bytes using `cmp` and SHA-256 using `sha256sum` (choose actual download path). Verify text preview separately, check the displayed original SHA-256, and compare the archive's `original_bytes.sha256` and decoded base64 against the same input. Confirm legacy fixtures show Download stored text only. Test a failed or oversized save without losing prior saved content; do not corrupt a real workspace. Confirm replacement/removal does not leave orphan byte records and old archive still exports the original.
14. [ ] Project isolation: in disposable projects A and B, save distinct harmless text under the same filename; check each project’s own files and archives. With an import or save in progress, switch projects and check that no stale response overwrites the active workspace or enables another project’s archive controls. Reopen both saved records and verify the original content; test stale actions in Node VM regressions.
15. [ ] Startup restore race: use disposable records, delay startup saved-project response, select a harmless file or parser-only input before it completes; verify the pending import finishes in the current workspace and restore does not switch it. With no selection, restore should still succeed. Repeat Node tests for deterministic timing.
16. [ ] Record actual results, screenshots/exports where useful, command outputs, environment and any failures. Stop server; unset the workspace override when finished (`unset GNINA_STUDIO_WORKSPACE`). Keep the disposable workspace until evidence is reviewed. Submit to Independent Auditor and Senior Supervisor. No tag or approval before local qualification and authorization.

## Not run / not established
real-world database compatibility, full-scale 32 MiB valid project boundary, physical 15/45 MiB file boundaries, twenty full-size archives, default-journal high-contention SQLite stress, disk-full/interrupted-write recovery, backup/restore, cross-platform permissions, legacy browser migration: Not run. Scientific validation: outside scope, not performed. See Builder handoff for additional limitations. AUD-10 is addressed for generic file-record imports (candidate; parser-only imports excluded and legacy bytes unavailable); AUD-11 semantics remain explicit; AUD-12–14 remain observations. Physical aggregate storage capacity with raw-byte duplication and browser memory behavior remain unqualified. No scientific flags upgraded.

## Historical GS-07B2 owner qualification — 2026-12-03

- Independent AUDIT-03: PASS.
- Local dependency check: PASS.
- Python: 77 passed in 8.17 seconds.
- Node: 16 passed, zero failures.
- Owner-reported manual acceptance: 10/10.


## GS07B3-BUILDER-01 — historical evidence

Baseline supplied GS-07B2 SHA-256 matched; reconstructed 0.4.3 baseline: 77 Python and 16 Node passed, exit 0. Initial tests-first suite on unchanged runtime: 74 passed, 27 failed (Python), 16 passed, 4 failed (Node), exit 1. This included intentional release expectations. Intermediate runtime: 100 Python passed with one documentation failure; 20 Node passed. Follow-up tests identified ambiguous hash-basis wording and incomplete original-byte UI shape validation (25 passed / 1 failed Python targeted, 13 passed / 1 failed Node targeted), then both targeted suites passed (26 and 14 respectively) after correction. Final corrected suite: **103 Python passed and 22 Node passed**, both exit 0 in the Linux development container. Full actual logs and fresh overlay reapplication evidence are in the GS-07B3 evidence package. All records are disposable synthetic fixtures. No new dependencies. Shared container dependency check remains nonclean (MoviePy/Pillow conflict); see environment log. Named Conda script and owner/browser acceptance not run. No scientific validation or engine execution.

Supplemental compatibility probe: actual 0.4.3 ASGI subprocess created a legacy synthetic project/archive; 0.4.4 read exact legacy payload and archive manifest/snapshot without database byte or schema changes, saved a mixed snapshot and archive, and a fresh 0.4.4 ASGI subprocess returned identical records/comparison and database SHA-256. Exit 0. This is separate-process ASGI persistence, not a live Uvicorn restart. A Node TextDecoder/Python preview equivalence probe passed for 66,797 deterministic synthetic sequences (all one-/two-byte sequences, BOM cases and seeded longer inputs); it is not exhaustive.

## GS-07B3 owner qualification — 2026-12-04

- Independent AUDIT-01: PASS.
- Mandatory defects: zero.
- Local dependency check: PASS.
- Python: 103 passed in 3.25 seconds.
- Node: 22 passed, zero failures.
- Owner-reported manual acceptance: 10/10.
- Baseline and overlay SHA-256 matched.
- Scientific execution disabled; scientific validation unestablished.

## GS07C-BUILDER-01 actual evidence
Baseline: 103 Python and 22 Node passed. Initial expanded tests against unchanged 0.4.4: 101 Python passed / 5 failed, including release and proposed index expectations; 22 Node passed / 13 failed in the 35-case run. Final expanded tests on unchanged 0.4.4: 103 Python passed / 4 failed; Node 22 passed / 16 failed / 3 cancelled (41 cases). The proposed index-wide 409 was withdrawn under revised fast-track scope; existing direct invalid identifier rejection is tested instead. The new server isolation probes pass without runtime changes. The candidate adds four Python and nineteen Node cases to the baseline; existing UI fixtures now include expected response ownership, and release tests target 0.4.6. Final candidate: **107 Python and 41 Node passed (exit 0)**. Final test output and reapplication evidence are included in the evidence ZIP. No new dependencies. Live browser and owner acceptance, cross-tab concurrency, full physical limits, filesystem/backup recovery and scientific validation are not qualified.

## GS07C-BUILDER-02 — targeted startup restoration correction
Reconstructed 0.4.5 from verified-source ZIP GS-07B3 and submitted GS-07C overlay; both SHA-256 values matched the supplied fingerprints. Actual baseline: 107 Python and 41 Node passed. Independent audit reproduction attachment was not accessible; the Builder reproduced the user-reported race directly. Six tests added before the fix: five startup/import races failed and the empty-selection control passed (42 passed / 5 failed, exit 1). One initial test syntax error was corrected before the reproduction run. After the narrow navigation-generation guard, all 47 Node tests passed. Final 0.4.6: 107 Python and 47 Node passed (exit 0). Existing test cases retained; test fixture supplies navigation generation, release assertions updated. Only backend version metadata changed; routes and data handling unchanged. See corrected overlay evidence package for raw logs. Owner-reported browser acceptance and independent closure subsequently passed.


## GS-07C final qualification (recorded in owner baseline)

- AUDIT-02: PASS; zero mandatory defects.
- Owner-reported manual acceptance: 6/6.
- Final checkpoint conditional on 107 Python and 47 Node passes.
- Scientific execution disabled; scientific validation not verified.

## GS08A-BUILDER-01 — targeted demonstration tests and local checklist

Baseline reconstruction: 107 Python / 47 Node passed. Tests-first expanded suite on unchanged reconstructed 0.4.6 (only test files added/release assertions changed): 22 failed, 103 passed Python; 47 Node passed. The initial test-first run had 20 failures and 103 passes; two further checks cover removal of the demo database during service and workspace isolation. Removal test exposed SQLite's implicit file recreation, reproduced before the narrow read/write-existing correction. Targeted after run: 18 Python passed. See evidence for complete logs, final counts, actual environment and reconstruction. Existing 154 regression cases retained; only version assertions updated. All tests use synthetic data. No new packages. Historical initial runs used the reconstructed baseline; reconciliation runs are recorded below. No claim of independent milestone acceptance.

Additional owner checklist after exact baseline verification and approval:

1. [ ] Activate existing environment; run dependency check, 125 Python and 47 Node tests, inline script syntax check. Check 0.5.0 release surfaces and existing review health flags.
2. [ ] Start against a fresh disposable workspace (`export GNINA_STUDIO_WORKSPACE="$(mktemp -d)"` before startup). Open normal review interface; preserve prior browser isolation, archive, original-byte, and offline viewer acceptance as applicable. No job UI is added.
3. [ ] Use API examples in API.md: create one success and one failure job; verify UUIDs, queued/running/terminal lifecycle, FIFO, progress, fixed logs and false scientific flags. Never supply real data or arbitrary commands.
4. [ ] Inspect `demo-jobs.sqlite3` separately from project DB. Verify normal jobs do not affect review snapshots. Run protected-write, body limit, malformed input, unknown UUID and workspace isolation tests in `tests/test_demo_jobs.py`.
5. [ ] Stop during an unfinished demo and restart against the same disposable workspace; verify it becomes interrupted with retained progress/logs and terminal records remain unchanged. Run the included automated restart and invalid-storage tests. Do not manipulate a real workspace.
6. [ ] Record actual outputs and unresolved failures. Stop service, unset workspace override and retain disposable evidence for review. No tag until acceptance and authorization.

Not run: owner Conda/browser qualification, real research workspace compatibility, hostile filesystem races, multiple concurrent service processes, disk-full and physical storage boundaries. No scientific engine execution or validation. Historical at time of GS-08A Builder delivery; subsequent owner qualification is recorded below.

Actual 0.5.0 development result: **125 Python and 47 Node passed (both exit 0)**, including 18 added Python tests and all 154 retained cases. A separate real Uvicorn process probe created a completed record and queued/running records, abruptly stopped the server, then restarted with the same disposable workspace. Completed record identical; unfinished records interrupted; all scientific flags false; no project database created. Probe exit 0. See raw logs and source in evidence.

## Owner baseline reconciliation

The supplied GS-07C full-source ZIP matches the expected SHA-256 `249cd77b10d7d104c8aea5e97d0149db3bbe2f8d057987ec399c4684ca1543f1`. Its 38 file paths match the original development reconstruction; six documentation files differ and all 32 other files are byte-identical. No runtime or test source changed relative to the provisional 0.5.0 overlay. See the reconciliation evidence for fresh baseline and packaged candidate test outputs.

Fresh reconciliation run: owner 0.4.6 baseline **107 Python / 47 Node passed**; reapplied 0.5.0 overlay **125 Python / 47 Node passed**, exit 0 in both suites. See raw logs.

## GS-08B — historical qualification (0.5.1)

Owner baseline: GS-08A (0.5.0), `8ccb325` / `gs08a-verified` owner-confirmed. Owner's full-source ZIP embedded in the supplied release archive matched expected SHA-256 `8b269a6920d1e18148aae0102db2e5e7e11aebe607aaab6b9ca0ad0706fc1a51`. Owner terminal output: 125 Python passed, dependency check passed, one Starlette TestClient deprecation warning; owner-reported Node 47/47, backup recovery pass and standalone startup. These are baseline evidence only. No baseline regression rerun in this cycle.

Actual Builder runs: initial new tests against unchanged cancellation implementation (legacy GS-08A): 12 failed / 3 passed; later reverse-alias tests before correction: 2 failed / 16 passed. Initial expanded regression run: 142 passed / 1 failed (remaining old release-identity assertion); corrected that assertion only. Final: **143 Python / 47 Node passed**, both exit 0. Added 18 cases; retained 125 Python and 47 Node. Cases exercise legacy migration with exact terminal rows and log prefixes, transaction rollback after DDL and a restart state update, unknown schemas/versions and corrupt logs, project aliases, cancellation at every reachable active progress for both workloads, conflict without record changes, request guards, restart, and cancellation/completion race. Actual logs are in GS08B-Evidence.zip. The shared development environment's pip check has an unrelated MoviePy/Pillow conflict; no dependency changes made. Named Conda candidate check, physical disk/backup drill, real process/browser qualification and independent review: Not run.

### Historical GS-08B acceptance and rollback procedure

1. After Supervisor authorization, stop all GNINA Studio instances with Ctrl+C and confirm they have exited. Back up the entire source and workspace separately; preserve any SQLite sidecars. Do not back up a live SQLite file by itself. Determine the actual workspace path from `GNINA_STUDIO_WORKSPACE` (default: `GNINA-Studio-Workspace` alongside the source directory). Use an existing cold backup tool or `cp -a -- "$workspace" "$backup/workspace"` with actual absolute paths; choose a new backup directory outside the workspace. Record a SHA-256 inventory in the backup directory and verify it there. Never delete the only copy.
2. Authenticate the owner source ZIP and compare the clean source inventory to `baseline.sha256` in the evidence. Verify the overlay ZIP checksum, extract into that source directory, check `changed.sha256` from the evidence against the result. Do not apply over a release distribution with independent manifests without separately reconciling those manifests.
3. Activate the existing `gnina-studio` environment. Run `bash scripts/check.sh` and `node --test tests/*.cjs`. Expect 143 Python / 47 Node plus a clean dependency check. No new packages. Record output.
4. With the old release stopped, clone an existing disposable GS-08A demo workspace into a new directory. Save the pre-migration DB and project DB hashes. Start 0.5.1 using `GNINA_STUDIO_WORKSPACE` set to that clone. Confirm migration leaves terminal demo records identical and interrupts previous queued/running records as before; use `python -m pytest -q tests/test_demo_cancellation.py` for deterministic cancellation timing, repeated 409, race, rollback and alias cases. Check project database hash unchanged before opening any review routes that might legitimately write it. Never inject corruption into a real workspace.
5. In a fresh disposable workspace, start the service with `bash scripts/start.sh`. Check health version 0.5.1 and engine_execution false; normal review UI and offline assets still work. Submit only the existing fixed synthetic workloads; protected cancellation uses an empty-body POST to `/api/v1/demo-jobs/{identifier}/cancel`. Because jobs are brief, rely on the deterministic automated cases for active-state timing, not manual clicking. GET history retains the cancelled entry and logs; terminal cancellation returns 409. Restart the same workspace and confirm cancelled records remain unchanged and other unfinished records become interrupted. No job dashboard is added.
6. Cold rollback drill on the disposable clone: stop the candidate; archive the complete newer demonstration DB and all its sidecars separately, with checksums, before replacing anything. Restore the old source and the original cold demonstration DB and its matching sidecars from backup, only into an isolated copy. Do not restore mismatched sidecars or overwrite the live project database. Verify restored file hashes before startup, then use the old release to read the disposable restored records. The prior source cannot interpret cancelled rows; no direct downgrade or merging post-migration history into old storage is supported. Newer history remains archived, not silently lost. If migration itself fails, the SQLite transaction rolls back and demo routes return 503; investigate the cause without attempting automatic repair. Review routes remain available.
7. Record evidence and submit to the Supervisor for focused audit/acceptance. Do not create a new tag or claim scientific validation.

Additional actual cross-version probe: the authenticated GS-08A store generated a succeeded, running and queued synthetic record. GS-08B migrated them, preserved the terminal record exactly and interrupted the active records with prior log prefixes. A new cancellation persisted across store reinitialization; project sentinel database SHA-256 unchanged, `user_version=2` and SQLite `integrity_check=ok`. This was a store-level probe, not a live server or physical backup test.

## GS-08B final software acceptance — 2026-12-05

- Independent audit: PASS.
- Owner Python: 143 passed in 11.83 seconds.
- Owner Node: 47 passed.
- Owner-reported manual acceptance: 4/4.
- Starlette deprecation warning deferred.
- Physical backup restoration for GS-08B: Not run.
- Scientific execution disabled.
- Scientific validation unestablished.

## GS-09B qualification (0.6.0) — historical Builder plan

The later workflow checkpoint reports review-mode acceptance (143/143 Python, 47/47 Node, browser/manual acceptance). These are reported results, not new GS-09C tests. The 186 Python tests expected below were not confirmed by that report; engine-specific qualification remains Not run. The following historical checklist does not authorize scientific execution; the real-run section is retained as historical reference only.
Expected totals once the owner runs `bash scripts/check.sh`: 186 Python tests (143 existing + 36 in `tests/test_engine_core.py` + 7 in `tests/test_engine_api.py`) and 47 Node tests. These are the Builder's expectations from counting, not results; the owner confirms the actual output. `tests/conftest.py` clears all engine environment variables for every test, so a developer's shell cannot enable the engine under test.

Engine tests use `tests/fixtures/fake_gnina.py`, a stub that is NOT GNINA, and a fake `nvidia-smi` script. They prove runner behavior (argument construction, refusals, timeouts, cancel, process-group cleanup, restart recovery, integrity checks, caps), not GNINA compatibility.

Owner software acceptance (engine disabled, the default):
1. `bash scripts/check.sh` and `node --test tests/*.cjs`; paste both outputs.
2. Start with `bash scripts/start.sh`; confirm health shows version 0.6.0 and `engine_execution` false; `GET /api/v1/engine-jobs` returns 503 "disabled"; no `engine-jobs.sqlite3` or `engine-jobs/` appears in the workspace.
3. Confirm the synthetic demonstration jobs and projects still work as in 0.5.1.

Owner real-run check (only after the above and after the Supervisor/auditor reviews; this is not a Builder claim and not scientific validation):
1. Run `sha256sum` on the official GNINA binary, `nvidia-smi --query-gpu=uuid,name --format=csv`, and `gnina --help`; set the environment variables from the README for the RTX 4090 UUID.
2. Submit one small receptor/ligand pair through `POST /api/v1/engine-jobs`.
3. While it runs, `nvidia-smi` should show the process on the chosen GPU only.
4. Keep the job record, the output file hash and the `nvidia-smi` output as evidence. If any flag is rejected by GNINA, report the log; do not edit the allowlist without a new order.

## GS-10A / 0.6.1 — actual review-only Builder evidence

Development Linux container: Python 3.13.5, FastAPI 0.128.2, pytest 9.0.2, Node v22.16.0. Baseline reconstructed from GS-08B full source + GS09B patch + FIX01 + GS09C documentation overlay; owner Git history and any newer local source are not independently authenticated. Baseline review suite **143 Python / 47 Node passed**. Tests first: 16 newly written archive tests on the unchanged baseline failed (exit 1); the first implementation passed 16/16, then three further storage boundary tests passed in the expanded suite. Final review suite **162 Python / 47 Node passed**, exit 0; 19 new Python cases retained. Test files `tests/test_engine_api.py` and `tests/test_engine_core.py` are unchanged and explicitly excluded from execution. Engine qualification, actual hardware, browser acceptance, physical backup restoration, named Conda environment checks and scientific verification: **Not run**. All test records were harmless synthetic bytes in disposable workspaces. No dependency installations.

### Owner verification (after Supervisor authorization)

1. Stop the service, preserve a source backup and a cold backup of the entire workspace, including SQLite sidecars if present. Compare the source inventory to `baseline-files.sha256` in the evidence bundle before applying; stop if different. Verify the overlay hash and member inventory, then extract it over the reconstructed baseline. Do not apply over a divergent source tree.
2. Activate the existing `gnina-studio` environment. Run `python -m pip check`, then the review-only commands below in the application root; expected 162 Python and 47 Node passes. Do not enable engine execution. No scientific workload is part of this checklist.

```bash
conda activate gnina-studio
python -m pip check
python -m pytest -q --ignore=tests/test_engine_api.py --ignore=tests/test_engine_core.py
node --test tests/*.cjs
```

3. On a disposable workspace only, confirm review interface and release identity, synthetic opaque byte import, exact download, duplicate rejection, project isolation, unchanged saved project/archive rows, and false scientific flags. Automated tests exercise these API checks; browser acceptance is separate. Confirm explicit project deletion cascades to its manual records; never delete a valuable project as a test.
4. For rollback, stop the service and restore backed-up source. The additive table is retained in the workspace by source rollback; older source has no manual archive API. Do not drop it. If restoring a workspace snapshot, preserve post-backup records separately first and restore only after owner approval. Verify checksums and integrity in an isolated restored copy. No migration or restoration on valuable data during qualification.
5. Submit actual output, limitations and acceptance evidence to Supervisor after focused audit. No self-approval or checkpoint.

## SEC-INT-FIX-01 — focused storage-security correction

Reference v0.6.1, no version increment. New `tests/test_storage_security.py` contains 30 synthetic storage cases. Before correction: 26 failed, 4 passed; after correction: 30 passed. Complete review-mode suite: 196 Python (166 retained plus 30 new), 47 Node, all passed in the Linux development container. No engine-specific tests, owner workspace restoration, live browser or operational qualification run. Evidence is provided separately, not substituted for owner acceptance. The tests cover existing and dangling links, linked workspace and ancestor directories, hard-linked and nonregular sidecars, invalid workspace across all 13 project/archive/manual routes, malformed database storage, exact fixed 503 bodies and preservation of existing synthetic records.

For focused verification after Supervisor approval, use a disposable workspace and run `python -m pytest -q tests/test_storage_security.py`. For retained review regression verification, use `python -m pytest -q --ignore=tests/test_engine_api.py --ignore=tests/test_engine_core.py` and `node --test tests/*.cjs`. No execution configuration changes are required.

## GS-11-DEV-01 (v0.7.0)

GS-11-DEV-01 tests cover save feedback/retry, pending startup restore, stale failure isolation, health refresh wiring, failure/recovery, unexpected response, timeout and overlapping request rejection. Use the review-only suites and a disposable workspace. Interactive browser and operational qualification remain Not run; see Builder evidence for actual results.

Actual Builder results on Linux, Python 3.13.5 and Node 22.16.0: focused tests-first run 25 passed / 7 failed (32 cases); final focused run 32 passed. Full review-mode suites: 196 Python and 55 Node passed, including 243 retained and 8 added UI cases. The timeout test fixture was adjusted after the first post-change run to allow cross-context promise scheduling; the final fixture is also exercised on the original UI. No engine tests, actual browser session, owner qualification or dependency installation performed.

## GS13-A — Metadata summary (v0.7.0 retained)

Tests-first: `python -m pytest -q tests/test_project_summary.py` on the unchanged application with the new tests: 11 failed (missing route; the size-limit fixture could not import the not-yet-created module). After implementation: 11 passed. Tests cover exact saved metadata and download headers, original-byte versus legacy text digests, project isolation, empty imports, invalid/missing IDs, three corruption cases, corruption isolated to another project, sanitized unavailable storage, rejected external database link, and response limit. Database byte preservation checked on disposable fixtures. Full review-mode suite: 207 Python and 55 Node passed (251 retained + 11 added = 262) in the Builder Linux environment, Python 3.13.5 and Node 22.16.0. Use the existing review-only commands and disposable workspace. Engine-specific suites, browser/manual acceptance, owner acceptance and physical backup restoration: Not run. No new dependencies installed. Raw logs are in the GS13-A evidence package.

## GS14A / v0.8.0 — stability candidate

Authenticated owner source commit `08e82d6bf76707283a8f91ee097821f0933135ad`; archive SHA-256 `2e4b2ffb36f303c7e75ad24fac4e8a1ddce5894b47dc089cbd01e625f7317f8c`. Untracked local launcher excluded and untouched. Review-mode software candidate only; no operational qualification, scientific execution, scientific verification, dependency changes or cross-application integration. All three scientific verification flags remain false.


### GS25A-R1 candidate — bounded project-storage protection

Baseline: owner-reported `a20be629967f68852dfed7078b9fe9195fbcd0b7`; uploaded Git archive identifies the same commit. Test-first evidence on an isolated extracted copy: eight focused cases, seven failing and one passing before implementation; eight passing after. Broader inert project-storage suite: 143 passed (includes the eight focused cases). Commands and receipts accompany the patch. Python 3.13.5 in the review container; not owner workstation qualification. No native scientific execution, no full distribution qualification, and no release promotion. Existing release manifests remain intentionally unchanged pending a later accepted release baseline.

### GS25A-02 candidate — local project workspace preference

Inert-only regression command: `python -B -m pytest -q -p no:cacheprovider tests/test_workspace_preferences.py tests/test_workspace_persistence.py tests/test_projects.py tests/test_storage_security.py tests/test_project_isolation.py tests/test_archives.py tests/test_imported_records.py tests/test_original_bytes.py tests/test_project_summary.py tests/test_review_integrity.py tests/test_corrective_integrity.py`. New subprocess test restarts the application lifespan in a fresh interpreter/client without browser state. Permission and atomic-replace failures use deterministic fault injection. The default test fixture points preference files to disposable test directories. The optional archived-frontend adapter is checked using `node --test tests/test_workspace_preferences_ui.cjs tests/test_workspace_ui.cjs`. Installed Settings Centre, physical disk/power loss, multiple browser tabs, native execution and release distribution remain unqualified. Do not regenerate release inventory to hide differences.

Final candidate evidence: 206 Python general-storage cases (including nine preference cases and an actual loopback Uvicorn process stop/start), 17 archived-frontend Node workspace cases. Before/after comparison for the initial eight preference tests against R1: one pass and seven failures before the correction. These are partial qualification results, not the full application suite.
