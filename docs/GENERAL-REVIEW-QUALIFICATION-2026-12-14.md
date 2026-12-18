# GNINA Studio — General review qualification record

**Date:** 2026-12-14
**Scope:** General review-mode software regression and selected manual data-integrity checks.
**Disposition:** PASS for the recorded automated review scope only.

## 1. Source identity and evidence

- Repository: `GNINA-Studio-Scientific-Dev`.
- Branch: `main`; last owner-reported commit: `734ad03`.
- Working tree: clean in the owner's pre-test terminal transcript. Post-test Git status and full commit hash were not supplied.
- Runner reported by owner: `scripts/check.sh`.
- Evidence: `GNINA-final-review-qualification.log` (uploaded workstation log).
- Evidence SHA-256: `06d143ce63a030b1411581255c52506367e6c1628026c379897d94be96b68074`.
- Overall runner exit code: 0, according to the separate owner terminal transcript.
- The uploaded log was inspected and its 254 successful Node test entries were counted in sequence. Tests were not independently rerun by the reviewing assistant.

## 2. Automated results

| Gate | Result | Recorded elapsed time |
|---|---:|---:|
| Environment metadata | Exit 0 | Not recorded |
| Dependency consistency | Exit 0; no broken requirements found | Not recorded |
| Python general regression | 286 passed; 1 deselected | 18.07 s |
| Separate workspace restart regression | 1 passed | 1.94 s |
| Node general regression | 254 passed; 0 failed, skipped or cancelled | 631.972151 ms |
| **Total executed tests** | **541 passed; 0 reported failures** | — |

The one deselected Python test was handled by the separate restart gate according to the recorded suite structure. No extra test is added to the total for the dependency or environment checks.

Final log message: `General review qualification: PASS; distribution and browser acceptance are separate.`

Python emitted a Starlette deprecation warning regarding httpx and TestClient in each Python gate. This did not fail the suite. No dependency upgrade is warranted solely by this warning.

## 3. Recorded environment

Python 3.12.16; Node.js 20.20.2 (owner's separate terminal transcript). Runtime distribution metadata from the uploaded log: FastAPI 0.165.0, Uvicorn 0.55.0, Pydantic 2.14.4. Test distribution metadata: httpx 0.29.0, pytest 9.2.0. Distribution metadata is not an independent import or compatibility test.

## 4. Selected manual evidence

| Scenario | Evidence status |
|---|---|
| Frontend usability checklist | 8/8 owner-confirmed; not independently executed |
| Project notes save and reopen | Demonstrated in supplied screenshots |
| Workspace switching and project-list separation | Demonstrated across two test workspaces |
| Duplicate backup restoration refusal | Demonstrated |
| Restore into separate workspace | Successful restoration and distinct listing demonstrated; full content/byte equivalence not checked |
| Archive snapshot and comparison | Demonstrated with metadata-only notes changing from Version 2 to Version 3 |
| Archive and comparison JSON downloads | Owner-confirmed; downloaded bytes not inspected |
| Two-tab conflicting update of same project | Stale save refused; unsaved text retained; accepted saved notes preserved on reopen |
| Connection failure and recovery | Unsaved edits retained, followed by successful save and reopen; not an interrupted database commit test |
| Server restart | Automated restart test passed; separate manual server restart not independently established |

## 5. Limits and outstanding checks

- Distribution qualification: Not run in this log.
- Comprehensive browser and assistive-technology qualification: not established; selected manual scenarios above only.
- Physical storage failure, process interruption during database commit and prolonged resource-leak testing: Not run in this manual qualification.
- Scientific execution, scientific association, scientific correctness and publication readiness: not established by this review gate. This record does not authorize changes to scientific verification flags.
- AmberFlow: separate project; no integration changes or qualification claimed.
- Current source files and canonical documentation were not independently inspected at the recorded commit. No code, version constants or existing documentation were modified by this record.

## 6. Documentation synchronization checklist

Use the actual current checkout, not historical overlays. Add references to this record only where relevant, preserving existing content and distinguishing accepted general review results from other scopes.

| File | General documentation update |
|---|---|
| README.md | Date, review scope, 541-test result and link to this record; retain limitations |
| PROJECT-GOALS.md | Record the general review milestone; leave unverified goals open |
| docs/API.md | Reference review regression coverage; do not infer changes to API behavior from test counts |
| docs/ARCHITECTURE.md | Reference demonstrated general storage/isolation behavior; verify existing architecture claims against actual source |
| docs/TESTING.md | Record correct runner, counts, separate restart gate, warning and exclusions |
| docs/DEVELOPMENT-STATUS.md | Record dated baseline, evidence and open qualification scope |
| docs/AMBERFLOW-INTEGRATION.md | Preserve separation; do not infer interoperability readiness |

Before accepting a documentation checkpoint, confirm the live commit and inspect the documentation-only diff. Preserve the raw log separately from application source and project data. A documentation checkpoint records this limited evidence, not scientific validation or distribution approval.

## 7. Documentation synchronization preparation

The owner-supplied eight-file documentation snapshot was inspected on 2026-12-14. The uploaded qualification log SHA-256 and sequential 254 passing Node entries were checked again; no tests were rerun. A localized documentation-only patch was prepared for all seven canonical documents, retaining their historical text and adding the dated general review status. Installation, owner diff review and documentation checkpoint remain pending. The current application source and scientific or distribution qualification were not independently verified.
