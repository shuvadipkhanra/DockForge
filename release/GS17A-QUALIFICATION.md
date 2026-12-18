# GS17A — Release candidate qualification report

**Disposition: HOLD RC1.** Feature freeze; GS16A v0.8.5 remains the source candidate. Target v0.9.0-RC1 has not been assigned. This is Builder evidence, not independent acceptance or a scientific/operational release declaration.

## Source identity

The ten retained archives (the owner GS14A Git export plus nine overlays through GS16A) were checked against their SHA-256 records and extracted in order into a disposable directory. All 87 source files matched GS16A's candidate-source manifest before and after testing. The manifest and complete inventory accompany this report. GS16A-Evidence.zip matched its supplied SHA-256 and all 27 internal hashes. The historical owner export was tied to `08e82d6bf76707283a8f91ee097821f0933135ad`; no later owner Git checkout or acceptance is established by reconstruction. No application source or test edits; no incremental source ZIP is necessary. Generated Python caches are not part of the source inventory.

## Actual current results (Builder, isolated review-mode checks)

| Gate | Result | Evidence |
|---|---|---|
| Source archive integrity | PASS: 10/10 input archives, 87/87 files | input-archives.log, archive-integrity.log, source-verification.log, post-test-source.log |
| Python review regressions | PASS: 271/271, exit 0 | python.log, python.exit |
| Node regressions | PASS: 157/157, exit 0 | node.log, node.exit |
| Total retained cases | PASS: 428/428; no new cases | same logs |
| Environment status | PASS, exit 0; prefix matches, Python environment variables ignored, user site disabled | environment-status.log |
| Dependency consistency | FAIL, exit 1 | check.log, check.exit |
| Live review startup/restart | PASS, health review / execution false; both shutdowns exit 0 | startup-check.log, startup-first.log, startup-restart.log |
| Persistence | PASS: inert saved record and database SHA-256 unchanged across restart | startup-check.log |
| Backup/restore API | PASS within existing suite: exact roundtrip including original bytes, archives and manual records; corrupted packages, conflicts and guarded writes rejected | python.log; coverage in test_workspace_persistence.py |
| Existing file checksums and project isolation | PASS within existing suite: original bytes, scope checks, rejection without mutation, read-only archive download | python.log, node.log; test_original_bytes.py, test_project_record_association.py, test_project_isolation.py, test_pose_downloads.cjs |
| Docking/Pose View navigation and state | PASS in frontend harness; live browser NOT RUN | node.log; test_pose_view_architecture.cjs, test_smart_navigation.cjs and related UI suites |
| Static SVG/PNG | PASS: four educational static render settings, XML parse, dimensions, corner colors/transparency, mandatory marker | static-export.log and actual figures |
| Native browser export/download | Automated logic PASS; actual browser action NOT RUN | node.log; test_pose_downloads.cjs; browser-check.log |
| Offline delivery | PASS for local viewer JavaScript asset bytes served over loopback; end-to-end disconnected browser NOT RUN | startup-check.log |
| Review safeguards | Existing automated host allowlist, path confinement, write guard, project isolation, sanitized storage error and false verification assertions pass within suite | python.log; test_health.py, test_storage_security.py, test_project_record_association.py, test_workspace_persistence.py |
| Current version/documentation identity | PASS for current release headers, backend, package, frontend and health/schema test; historical manifest noted | documentation-check.log |
| Browser acceptance | BLOCKED: Chromium policy refused navigation before page load | browser-check.log, browser-check.exit, browser-health.json |
| Scientific/operational qualification | Not run; outside scope | five retained engine-specific suites excluded |

All test subsets listed in the table are included in the cumulative 428, not additional cases. The Python run showed no pytest warnings. Linux, Python 3.13.5, Node 22.16.0. This is a shared virtual environment, not the owner's actual Conda environment. No packages installed or altered. The supported review helper was exercised with the container prefix and simulated activation name. The fresh startup check used a fake PATH interpreter and inert foreign Python paths and confirmed no foreign sitecustomize import. No working workspace was touched.

`bash scripts/check.sh` exited before pytest because MoviePy 2.2.1 requires Pillow <12.0, >=9.2.0, but the container has Pillow 12.3.0. Pip also reported an inaccessible cache directory. The full Python review suite was run separately through the isolated helper, preserving exactly the five exclusions in the existing check script. Node ran with `node --test tests/*.cjs`. Passing the separately executed suites does not override the dependency failure. The owner environment has not been inspected or qualified.

The fresh static examples use the existing authored educational renderer. The PNGs were independently rasterized with existing development tools, not exported in a browser. White, dark and transparent examples are 2000 × 1500; minimum is 640 × 480. They are not scientific results or screenshots. The existing automated tests cover provenance, filename sanitization, missing files, digest verification and stale project changes. The browser harness was copied from GS15D evidence. A first port bind failed after restart testing; an alternate free loopback port was used for ordinary browser-only testing (not a policy bypass). The service reported healthy review mode. Chromium returned ERR_BLOCKED_BY_ADMINISTRATOR; no page interaction, viewport measurements or genuine screenshots were possible.

## Documentation and release decision

The seven maintained documents correctly identify the current unqualified GS16A build and scientific restrictions. The root PATCH-MANIFEST.txt identifies its own historical GS-09B patch; it is not a current manifest. Keep that history intact and use a separate current manifest for eventual packaging. The supplied qualification reports supplement, rather than overwrite, source documentation. No new software defect was reproduced in the exercised review cases; this does not establish defect absence. No source modifications, version bump, feature development, self-approval or Git checkpoint. Hold RC1 until the Supervisor reviews the dependency and browser gates and the owner completes acceptance. See KNOWN-LIMITATIONS.md and BROWSER-ACCEPTANCE.md.
