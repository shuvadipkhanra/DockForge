# GS-PERF-05 — Limited general performance and stability assessment

Date: 2026-12-14

Baseline: `0eb9845e56b182913527df85bd2654b91f4ed77d` (`0eb9845`)

Disposition: Close the limited assessment; comprehensive performance qualification remains incomplete.

## Scope and evidence

General metadata storage, project and archive listing, and ordinary browser interface operations only. Scientific processing, execution permissions, scientific validation and AmberFlow integration are outside scope. No application source changes are proposed.

The owner previously reported a clean working tree at the baseline. The storage ZIP was checked during consolidation: 12 files, no corrupt ZIP members, embedded Git archive comment matching the baseline and SHA-256 matching the owner-provided value. The three source hashes recorded in the archive benchmark log match the corresponding ZIP members. This establishes consistency of the supplied evidence, not an independent verification of the entire local repository.

## Accepted general regression baseline

The uploaded workstation log records 286 general Python tests, one separately executed restart test and 254 general Node tests passing: 541/541 total. The main Python run deselected the restart test; it was counted only once. The Node suite reported zero failures and zero skipped tests. Dependency consistency passed. The log records Python 3.12.16 and a non-blocking TestClient deprecation warning. The general suite reports PASS and explicitly separates distribution and browser acceptance. These tests preceded the documentation-only checkpoint; no regression rerun occurred during consolidation.

## GS-PERF-01 — Static storage assessment

Prior static review identified potential query ordering costs, archive snapshot allocation, lock duration and intermediate backup serialization. These are hypotheses, not confirmed defects. No production correction was made. The source subset is not a complete runnable application.

## GS-PERF-02 — Project-listing probe

The earlier probe log records direct extracted storage functions, temporary metadata-only fixtures and no HTTP server. Environment recorded: Linux x86-64, Python 3.13.5, SQLite 3.46.1. Fifty timed listings per collection; all 150 returned the expected count and newest identity.

| Projects | Median (ms) | P95 (ms) | Peak traced Python memory (KiB) |
|---:|---:|---:|---:|
| 100 | 0.352 | 0.624 | 34.0 |
| 1,000 | 1.312 | 2.027 | 316.3 |
| 5,000 | 5.426 | 8.114 | 1,598.5 |

The log records a project scan and temporary B-tree for ordering. File descriptor snapshots were 4 before and 4 after each series. This is not evidence of leak absence across all workloads. The original probe harness was not available for this consolidation. Measurements were read from the prior log, not independently reproduced here.

## GS-PERF-03 — Archive-listing probe

The earlier log records a direct archive-listing function test using direct SQL fixture seeding and two restricted test doubles for missing source dependencies. No HTTP server or archive capture API was tested. Environment recorded: Linux x86-64, Python 3.13.5, SQLite 3.46.1, FastAPI 0.128.2, Pydantic 2.13.5. These are not workstation timings.

| Notes per archive (bytes) | Archives | Median (ms) | P95 (ms) | Peak traced Python memory (KiB) |
|---:|---:|---:|---:|---:|
| 1,024 | 1 | 0.409 | 0.572 | 8.3 |
| 1,024 | 10 | 0.848 | 1.065 | 30.0 |
| 1,024 | 20 | 1.147 | 1.649 | 53.7 |
| 262,144 | 1 | 2.012 | 2.714 | 1,092.0 |
| 262,144 | 10 | 23.014 | 25.260 | 3,408.8 |
| 262,144 | 20 | 42.269 | 47.163 | 5,982.0 |

The log reports 180/180 timed listings, 18 additional memory probes, correct ownership and ordering, rejection of a corrupt snapshot (409), continued access to another owner's data, false verification flags, and unchanged descriptor snapshots (4 to 4). Traced Python allocations are not total process RSS. The harness and log were available but were not re-executed during consolidation.

## GS-PERF-04 — Manual browser acceptance

The owner confirmed completion of 100 ordinary interface operations and all five checklist criteria:

1. All operations completed.
2. No progressive slowdown observed.
3. No freezes or unexpected errors observed.
4. No stale project information observed.
5. Saved project content unchanged (owner confirmation, not a new checksum comparison).

No initial or final memory values, browser profiling trace or per-operation latency data were supplied. This is qualitative acceptance only, not quantitative performance or memory-leak qualification.

## GS-PERF-05 — Acceptance decision and exclusions

| Assessment | Disposition |
|---|---|
| Source archive identity and integrity | Checked during consolidation |
| Workstation general regression | 541/541 passed in prior uploaded log |
| Focused project-listing probe | 150/150 reported in prior log |
| Focused archive-listing probe | 180/180 reported in prior log |
| Manual browser stability | 5/5 owner-confirmed |
| Quantitative browser memory and listener/timer profiling | Not run |
| Full HTTP application latency, startup and concurrent load | Not run |
| Extended-duration stability and total process memory | Not run |
| Backup serialization and archive capture performance | Not run |
| Distribution qualification | Deferred / Not run |
| Scientific qualification and AmberFlow | Outside scope |

No reproducible performance defect requiring a production modification is established by these records. No predefined performance budget or cross-machine benchmark was available, so the recorded timings are observations rather than a universal performance pass. Close this limited assessment without speculative optimizations. Retain the existing storage safeguards and qualification evidence. Reopen performance work if a reproducible issue is observed or a broader qualification is explicitly required. Do not claim full performance, memory-leak, scientific or publication qualification.

No new benchmarks, application regression tests, application source changes or dependency installations occurred during GS-PERF-05. This report is an additive documentation record only. Local installation and any documentation commit are not yet verified.

## Evidence checksums

SHA-256 values computed from the available files during consolidation. These identify the evidence bytes; they do not independently certify the measurements.

```text
aae6f2a3fdefb04d9eaa06b273d14dd9325a0fdf408499a6de51a4495ea45a22  GS-PERF-01-storage-baseline.zip
ce3a80173a1e2568eca72da43d43adf63ce77fdbf779046de750f213f7d83425  GS-PERF-01-focused-storage-probe.log
5dcbe3c86495e830d6366b544f24d5a66dbe2d3167429a9f0a81de33ced9b4cf  GS-PERF-03-archive-probe.log
069f3a6becc846981534dea4ce321089d4fd57877a91587a82b45c5be482811b  GS-PERF-03-archive-probe.py
06d143ce63a030b1411581255c52506367e6c1628026c379897d94be96b68074  GNINA-final-review-qualification.log
```
