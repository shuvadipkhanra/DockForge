# Development status — GS25A-07 (1.2.1.dev0)

## General review software qualification — 2026-12-14

**Recorded baseline:** `GNINA-Studio-Scientific-Dev`, branch `main`, owner-reported commit `734ad03`. **Review gate: PASS — 541 tests** (286 general Python + 1 separate restart + 254 general Node); no reported failures. Python 3.12.16, Node.js 20.20.2; dependency consistency passed. The owner executed the suite; the supplied logs were reviewed, not independently rerun. See the [dated qualification record](GENERAL-REVIEW-QUALIFICATION-2026-12-14.md) for evidence and limitations.

The owner reported a clean tree on `main` at `734ad03` before qualification. The dated qualification record consolidates the actual review results and selected manual evidence; post-test source identity has not been independently authenticated. No general regression failure was reported. Documentation synchronization is prepared for owner review; a documentation checkpoint has not yet been created. Do not equate this milestone with a stable release or scientific qualification.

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

GS18A-FIX01 is the corrected full RC1 distribution, still unaccepted. No version increment. The UI refinement preserves all existing data, backend and distribution behavior. GS18A source identity is checked against its retained ZIP digest and internal manifest; exact new source and regression evidence are separate deliverables. Dependency consistency, local browser/desktop acceptance, reported Python warning and stale-project notification, physical recovery and public licensing gates remain open until evidenced. No operational readiness or final release promotion.

## Historical GS18A — Consolidated review distribution

GS18A packages the authenticated 87-file GS16A v0.8.5 source, with release identity and distribution-only changes. GS17A recorded 428 passing review regressions, but did not close dependency, browser or owner acceptance gates. RC1 remains unaccepted. No new features, scientific implementation or Git checkpoint. Final distribution acceptance is outstanding.

## Historical GS16A — Environment compatibility and release preparation

GS16A / v0.8.5 is an unqualified Builder candidate. Scope: review startup isolation and local environment metadata, with no dependency changes, scientific execution changes, frontend redesign or schema changes. GS15D presentation and download functionality is retained. All three scientific verification flags remain false. Builder review regressions: 428 passed (271 Python, 157 Node). Disposable review startup and restart passed. Shared-container dependency consistency failed due to the pre-existing MoviePy/Pillow conflict. Independent/local qualification and owner dependency consistency remain outstanding; no release promotion.

## Historical GS15D — Figure export and existing-file downloads

GS15D / 0.8.4 is a Builder candidate, not accepted. GS15C was reconstructed against all retained source hashes. Actual Builder regression: 264 Python and 157 Node passed (421 total, including all 407 retained). Browser navigation was blocked before page load; genuine screenshots and native downloads remain unqualified. New download and figure-export protections are frontend-only; existing server-side archive authorization and immutable records remain unchanged. Owner acceptance, independent review and operational qualification remain separate. The complex option requires an explicitly stored complex record with original bytes; if none exists, it stays disabled. No new structure classification or generation workflow.

## Historical GS15C — Scientific figure presentation

GS15C / 0.8.3 is a Builder candidate, not accepted. FIX03 source identity is verified against its retained manifest. The new example is static educational geometry only; no interaction calculations, new processing or scientific validation. Builder review-mode tests: 264 Python and 143 Node passed (407 total). Browser acceptance and independent review remain required; Chromium navigation was blocked before page load. ProLIF 2.2.1 in the owner’s base Conda is owner-reported, not independently checked or integrated.

## Historical GS15B-FIX03 — GS15B-FIX03 / v0.8.2 refinement candidate

Frontend-only clean navigation and existing-record display refinement. Retained Builder baseline: 81/81 hashes match. Cumulative review-mode regression: 264 Python + 136 Node = 400 passed (389 retained, 11 new). Browser policy blocked navigation, so genuine screenshots and all three desktop-size acceptance checks remain outstanding. No operational readiness, independent acceptance, final promotion or Git checkpoint. The previous GS15B-FIX02 candidate remains unchanged.

## Historical GS15B-FIX02 — GS15B-FIX02 / v0.8.2 refinement candidate

The mixed layout is superseded by dedicated Docking project and Pose View presentations. All 80 baseline digests matched. Full review-mode results: 264 Python and 125 Node (389). Five new targeted cases; retained tests unchanged. Browser policy prevented navigation, so genuine screenshots and the requested three-resolution acceptance remain outstanding. Candidate not promoted; no owner checkpoint or independent qualification. Scientific execution and the three verification flags remain restricted.

## Historical GS15B-FIX01 / v0.8.2 — refinement candidate

All 79 baseline digests match retained GS15B Builder source. Frontend declutter and seven new regression tests; 264 Python and 120 Node pass (384). No backend, schema, dependency or scientific changes. Browser navigation blocked; 3D/2D/Split screenshots and local interactive acceptance outstanding. No new owner checkpoint or independent acceptance.

## GS15B / v0.8.2 — candidate, not accepted

All 78 GS15A source digests matched the retained candidate manifest. Builder implementation adds a compact toolbar, collapsible input/structure/settings panels, draggable and keyboard split divider, aspect ratio lock and bounded static illustration presentation with category styles. Fixed project-mode event scoping to avoid unwanted project state changes from visualization actions. Existing Mol* mount and offline assets remain unchanged. Complete review-mode regression: 264 Python and 113 Node passed (377 total; 368 retained, nine added). Actual browser navigation blocked by administrator policy; screenshot deliverables and local browser acceptance remain outstanding. No operational or scientific qualification, execution change or Git checkpoint. ProLIF availability remains owner-reported only.

## GS15A / v0.8.1 — candidate, not accepted

GS14A source reproduced byte-exactly against its 77-file manifest. Changes cover three viewing modes, responsive split, existing Mol* display controls, bounded static/recorded annotation presentation, figure appearance and local preferences. No calculated interactions, verified association, operational qualification, scientific execution activation or new Git checkpoint. Live browser navigation was blocked; real screenshots and browser acceptance remain outstanding. Final review-mode totals: 264 Python and 104 Node passed (368 total; 355 retained plus 13 new). Exact fingerprints are recorded in the separate handoff and evidence package. ProLIF 2.2.1 in owner base Conda is recorded as owner-reported only, not used. Previous GS14A test evidence below is historical.

OP-FIX02 corrects explicit saved-project reference validation on the general server snapshot boundary. Final Builder evidence: 237 Python and 83 Node passed (320 total, 28 additional focused cases); all 292 retained assertions are unchanged. Independent closure, live browser and operational qualification: Not run. Separate execution-linked associations and independently verified ownership remain unestablished. No new Git checkpoint.

Historical OP-FIX01 correction candidate: seven new inert frontend tests and three superseding rejection expectations. Builder review-mode results: 209 Python and 83 Node (292 total); 23 focused frontend cases pass. Independent closure, browser acceptance and engine-specific qualification: Not run. Existing v0.5.1 rollback unchanged.

**GS-08B passed independent audit and owner software acceptance. Scientific validation is not verified.** Owner baseline GS-08A (0.5.0), commit `8ccb325`, tag `gs08a-verified` (owner-confirmed). No new commit or tag authorized or created.

## Historical evidence
GS-07A: Builder-01 recorded 22 Python / 5 Node passed; independent audit reproduced both. GS-07B1 (0.4.1): 29 Python / 5 Node passed in Builder-01 and GS07B2-AUDIT-01. Reconciliation candidate (still 0.4.1): Builder-01 and Builder-02 baseline reported 31 Python / 5 Node passed. Earlier GS-06 counts are historical, not current. The Independent Auditor nevertheless rejected GS-07B1 for five Major and four Minor findings (GS07B2-AUDIT-01, 3 Dec 2026). The supervisor rejected the reconciliation candidate for milestone acceptance; the original audit report was recovered before GS07B2-BUILDER-02 resumed.

## GS07B2-BUILDER-02
Corrective runtime version 0.4.2, cumulative incremental overlay against supplied GS-07A. Tests-first coverage for AUD-01–09, metadata and order semantics, malformed-record rejection, request caps and stale comparison responses. See TESTING for actual evidence and local acceptance. No engine, database schema, dependency, workspace migration, hosting or AmberFlow implementation changes. Existing verification flags remain false. Builder evidence is not independent audit closure. GS07B2-AUDIT-02 independently reproduced 69 Python and 9 Node passes, validated synthetic legacy records and actual process restart, and closed AUD-01–09 within tested scope. It rejected 0.4.2 for AUD2-03 (archive recovery) and AUD2-04 (ambiguous comparison version).

## GS07B2-BUILDER-03
Targeted 0.4.3 candidate: historical archive read-only recovery even if the current payload is invalid, unchanged archive manifest v1, comparison response v2, controlled UI rejection of historical v1 and malformed reports. Original protections and false scientific flags retained. See TESTING and the Builder-03 evidence package. AUDIT-03 passed and owner local acceptance was approved. Final Git checkpoint authorized subject to regression checks.

## GS-07B2 (0.4.3) — Local qualification

Date: 2026-12-03

- Independent audit: GS07B2-AUDIT-03 PASS.
- All 11 actionable audit findings closed within tested scope.
- Owner dependency check: no broken requirements.
- Owner Python tests: 77 passed in 8.17 seconds.
- Owner Node tests: 16 passed, zero failures.
- Owner-reported browser acceptance: 10/10 passed.
- Candidate ZIP checksum matched.
- Accepted source promoted from GS-07A.
- Scientific execution remains disabled.
- Scientific validation remains unestablished.
- Real research workspace compatibility remains unqualified.
- Git checkpoint authorized following final checks.

## GS07B3-BUILDER-01 — original bytes (2026-12-04)

Authorized task: generic original-file bytes and checksum integrity; no scientific execution, optimization, AmberFlow changes or redesign. Supplied full-source ZIP matches the owner-provided SHA-256 `4c3888ecb1381f3f93ca03b1510aac554e164567bc9c4997a0217585287175c7`. Git commit/tag authentication is not independently established by a ZIP or its comment. The original source is kept separate. Raw bytes, preview and checksums are persisted together in existing workspace JSON, with strict validation, optional extension and legacy shape preservation; no migration/new dependencies. Original bytes for retained file IDs cannot silently disappear on save. Existing archive recovery, guards, limits and false scientific flags retained. The full-scope baseline regressions and new synthetic regression output are recorded in TESTING and the evidence package. Independent audit and owner browser acceptance passed. No new commit or tag created or authorized by Builder. No subsequent milestone started.

## GS-07B3 owner qualification — 2026-12-04

- Independent AUDIT-01: PASS.
- Mandatory defects: zero.
- Local dependency check: PASS.
- Python: 103 passed in 3.25 seconds.
- Node: 22 passed, zero failures.
- Owner-reported manual acceptance: 10/10.
- Baseline and overlay SHA-256 matched.
- Scientific execution disabled; scientific validation unestablished.

## GS07C-BUILDER-01 — 2026-12-04
Baseline ZIP SHA-256 matches `ff902c9c67b7653a823733800737dd5fe8b8a8af353d699f53147ddf0fdd136f`. Existing storage isolation passed targeted tests; no storage or backend route changes were necessary. Targeted browser guards address stale imports, navigation, file actions, archive ownership and pending writes. A proposed metadata-index rejection was dropped after the revised fast-track scope: existing invalid UUID access is rejected and intact projects should not be hidden. See TESTING and evidence package. No owner install or Git checkpoint authorized. Next development priority: simulated generic job management, subject to a separate task order; no implementation in this milestone.

## GS07C-BUILDER-02 — 2026-12-04
Supervisor-authorized target 0.4.6; only GS07C-AUD-01 startup restoration race. The prior candidate 0.4.5 had 107 Python and 41 Node passing in the Builder's reconstruction. Corrected startup guard prioritizes nonempty import selection; all retained tests and six new Node tests pass (107 Python, 47 Node). Independent reproduction report was not available in this session; Builder reproduced the reported behavior with synthetic tests before the fix. Independent focused re-audit and owner-reported local software acceptance subsequently passed. No backend behavior or scientific execution change.


## GS-07C final qualification (recorded in owner baseline)

- AUDIT-02: PASS; zero mandatory defects.
- Owner-reported manual acceptance: 6/6.
- Final checkpoint conditional on 107 Python and 47 Node passes.
- Scientific execution disabled; scientific validation not verified.

## GS-07C disposition / GS08A-BUILDER-01

GS07C-AUDIT-02 reported PASS within tested software scope, 107 Python and 47 Node, including separately written timing probes. The GS-08A task order reports owner checkpoint `d68520b` / `gs07c-verified`. The supplied owner ZIP matches the expected SHA-256 `249cd77b10d7d104c8aea5e97d0149db3bbe2f8d057987ec399c4684ca1543f1`. Initial development used the audited reconstruction; the owner archive has the same 38 file paths and differs only in six documentation files. Owner qualification history is retained. Git history/tag authentication is outside the ZIP evidence. Standalone synthetic demonstration jobs only, no project association, scientific execution, optimization, new dependencies or AmberFlow changes. All prior scientific flags remain false. New job database is separate; no review database schema migration. The baseline blocker is resolved; see the fresh owner-baseline and final-overlay logs in reconciliation evidence. See TESTING and handoff for results and outstanding acceptance.

Development result on the reconstructed source: 125 Python and 47 Node passed, including 18 new tests; real local-server restart probe passed. No milestone verification or Git checkpoint.

## GS-08A software qualification

- Independent audit: PASS.
- Local regression: 125 Python and 47 Node tests passed.
- Targeted backend retest: 18 passed.
- Browser startup confirmed.
- TestClient deprecation warning deferred.
- Live backend restart acceptance: Not run locally.
- Scientific execution remains disabled.

## GS-08B — owner authorization and candidate evidence (2026-12-05)

Owner confirmed OA-GS08-01 sections 2A/2B, retained section 3 exclusions and specifically approved transactional migration of the demonstration database. The full authorization document was not supplied; the approval and scope restrictions were supplied in the conversation. Supervisor clarification restricts the assignment to cancellation only. No simulation UI, new workloads, engine or AmberFlow changes. The 0.5.0 owner source fingerprint is authenticated; owner Git commit/tag are reported, not independently inspected.

Baseline qualification: owner-provided terminal output shows 125 Python passed and clean dependency check in the dedicated Python 3.12 environment, with one Starlette TestClient deprecation warning. Owner reports 47 Node passed, backup recovery passed and standalone startup confirmed; underlying logs for those latter claims were not independently examined in this cycle. No rerun of the historical baseline.

Builder executed 143 Python and 47 Node tests against the 0.5.1 candidate, both exit 0 (18 added Python cases). All 172 baseline cases retained; only release-identity expectations changed in existing tests. No new dependency; shared development-container pip check remains non-clean due to the unrelated MoviePy/Pillow conflict. Named owner environment, physical backup restoration, live process/browser acceptance and independent audit of GS-08B: Not run. All scientific flags remain false. No new Git checkpoint or milestone approval.

## GS-08B final software acceptance — 2026-12-05

- Independent audit: PASS.
- Owner Python: 143 passed in 11.83 seconds.
- Owner Node: 47 passed.
- Owner-reported manual acceptance: 4/4.
- Starlette deprecation warning deferred.
- Physical backup restoration for GS-08B: Not run.
- Scientific execution disabled.
- Scientific validation unestablished.

## GS-09B (0.6.0) — Builder candidate (2026-12-05)
Built under the Supervisor's GS-09B Builder Task Order: the default-off GNINA execution core described in `docs/API.md` and `docs/ARCHITECTURE.md`. **Historical Builder status at delivery: not audited, not accepted, not verified.**

Builder evidence (environment: Python 3.12.3; FastAPI, pytest and httpx were NOT available; no GNINA; no GPU):
- 36 new engine-core tests (`tests/test_engine_core.py`, unittest style, fake GNINA stub): 36 passed. Two mutation checks (leader-only kill; hash check removed) made the relevant tests fail, as intended.
- 47 existing Node tests on the patched tree: 47 passed.
- A throwaway logic smoke test of the API router and lifespan using a minimal FastAPI shim and the real request helpers: 31 of 31 checks passed. This is not a substitute for the real test client.
- **Not run by the Builder:** the full Python suite under pytest, including the 7 new API tests (`tests/test_engine_api.py`) and the 143 existing Python tests with the version-lock updates; any real GNINA run; any GPU use.

Known limitations (to be reviewed by the auditor and Supervisor):
1. The pinned-binary hash is checked immediately before start, then the binary is executed by path; a same-account process replacing it in between is not prevented.
2. Cleanup assumes children stay in the job's process group; a child that starts its own session would escape. After a crash, only a leader process verified by start time and command line is stopped.
3. The GPU precheck proves the configured UUID exists and pins the job with `CUDA_VISIBLE_DEVICES`; it does not prove which GPU the process used. The owner confirms with `nvidia-smi` during the first real run.
4. Seed, pose-count and thread options are not exposed until the owner's `gnina --help` output confirms them, so runs are not seed-controlled and repeatability (ER-R1) cannot yet be tested. The seed is not recorded.
5. The flag names and the `.sdf.gz` output name come from public GNINA examples, not from the installed binary; they must be confirmed against `gnina --help` and the first real run.
6. Input checks are shallow (extension, size, NUL or gzip signature). There is no chemistry validation and no check of output chemistry.
7. Output is stored and hashed only; no scores are parsed and `association_verified` stays false.
8. The binary is hashed at each job start (seconds for a large binary), during which other engine calls wait.
9. No job deletion or clean-up route exists; the store stops at 200 jobs.
10. Linux only (`/proc`).
11. Physical backup restoration and any local acceptance for GS-09B: Not run.
12. Scientific execution disabled by default. Scientific validation unestablished.

## GS-09C — computing capability documentation (2026-12-05)
The workflow checkpoint reports GS-09B review acceptance, 143/143 Python and 47/47 Node tests, browser/manual acceptance and closure of GS09B-SW-01. These are reported historical results, not tests run for GS-09C. Engine-specific qualification remains Not run. The previous Builder expectation of 186 Python tests is not reconciled by these reported 143 results; no claim is made that the complete engine-specific suite passed. The last fully qualified baseline remains GS-08B (0.5.1).

GS-09C changes capability documentation only. No computing-mode UI, runtime, tests, dependencies, storage or integration changes; no scientific execution or hardware performance verification. See README for mode classifications. All scientific verification flags remain false.

## GS-10A / 0.6.1 candidate

Scoped manual byte archive API added, independent of execution. Existing review storage and archive behavior retained, except that explicit project deletion also removes the new owned records. No new dependencies, scientific computation, engine configuration changes, scientific association, or AmberFlow work. Current candidate requires focused audit, Supervisor assessment and local owner acceptance; no Git checkpoint created. GS-09D remains outstanding. See TESTING for actual review-only results and unexecuted checks.

## SEC-INT-FIX-01 — v0.6.1 storage correction candidate

The supplied Reference package records Supervisor-reported review-mode acceptance of 166 Python / 47 Node cases; exact owner-source identity and final owner logs were not independently established. This correction retains v0.6.1 and addresses only F01 (linked workspace/database/sidecar confinement) and F02 (sanitized storage-unavailable responses). Actual Builder checks: 30 targeted cases (26 failed / 4 passed before, 30 passed after), 196 Python review-mode and 47 Node tests passed after correction. Independent focused audit and owner acceptance remain pending. Engine tests and operational qualification: Not run. Scientific execution remains disabled by default; all three scientific verification flags remain false. No new Git checkpoint.

## GS-11-DEV-01 (v0.7.0)

GS-11-DEV-01 / 0.7.0 candidate: review-workspace save status and bounded local server status refresh only. The recorded SEC-INT-FIX01 baseline remains a rollback reference. No scientific execution, engine qualification, self-approval or checkpoint.

Builder review-suite results: 196 Python + 55 Node = 251 passed (243 retained + 8 added). Independent review, owner browser acceptance and operational qualification remain Not run.

## GS13-A — General project reporting (v0.7.0 retained)

The focused reviewer reported 32/32 independent frontend passes for GS11-DEV-01; cumulative independent reproduction and browser acceptance remain outstanding. GS-11 is not complete. GS13-A adds only a saved-project metadata download combining existing checked file summaries and manual archive metadata. Builder: 11 tests-first failures, 11 focused passes, 207 Python + 55 Node review-mode passes (262 total); source reconstructed from prior verified archive fingerprints/manifests, not independently authenticated owner Git. Candidate remains unqualified pending focused review and owner acceptance. Scientific execution remains disabled by default and all three scientific flags remain false. Engine-specific qualification: Not run. No version promotion or Git checkpoint.

## GS11-FULLINPUT-FIX01 (v0.7.0 retained)

Unqualified correction of the supplied FullInput archive, not GS-11 completion. Archive CRC and measured source fingerprint checked. Browser selection and output provenance fail closed for omissions, substitutions, errors and conflicting records; existing processing errors no longer ignored. No new capability or dependencies. Builder review-mode tests: 209 Python and 76 Node passed, including 18 new cases. Original baseline Node two cross-context equality failures corrected at the test harness boundary without altering expected field values. All four engine-specific Python suites, operational qualification, interactive browser acceptance and owner acceptance Not run. GS-08B v0.5.1 owner-confirmed rollback (`43e99fd`, `gs08b-verified`) unchanged. See TESTING and evidence. No version increment, self-approval or Git checkpoint.

## GS14A / v0.8.0 — stability candidate

Authenticated owner source commit `08e82d6bf76707283a8f91ee097821f0933135ad`; archive SHA-256 `2e4b2ffb36f303c7e75ad24fac4e8a1ddce5894b47dc089cbd01e625f7317f8c`. Untracked local launcher excluded and untouched. Review-mode software candidate only; no operational qualification, scientific execution, scientific verification, dependency changes or cross-application integration. All three scientific verification flags remain false.

Actual Builder results: 264 Python + 91 Node = 355 review-mode cases passed (320 retained, 35 added). Candidate requires focused independent review and owner acceptance. No engine-specific suites, physical cold restoration or browser acceptance executed. No owner workspace modification or Git checkpoint.

### GS25A-02 candidate — general project storage

Prepared against the v1.2.0-scientific archive and the R1 storage patch, not the owner's newer Settings Centre source. Isolated general storage regression: 206 Python passes, including nine preference tests and an actual loopback Uvicorn stop/start. Archived frontend workspace tests: 17 Node passes. No native scientific tests, browser-clearing UI test, full distribution qualification or owner checkpoint. The current installed Settings Centre must be reconciled and accepted locally. Release manifests remain unchanged. AmberFlow remains separate.
