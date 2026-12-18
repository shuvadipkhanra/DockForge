# GS25A-07 — Application identity and qualification consistency

**Candidate for owner approval; not a stable release or independent acceptance.** Proposed development version: `1.2.1.dev0`; milestone: `GS25A-07`. The development branch identity follows the existing v1.2.0-scientific tag and is not a claim that the intended v1.0 product is qualified. API prefix, mode, storage and verification contracts are unchanged. Scientific execution and scientific/association verification are not authorized or qualified by this work. No scientific modules or AmberFlow application files changed.

## Source baseline

Base Git archive comment: `a20be629967f68852dfed7078b9fe9195fbcd0b7` (archive metadata, not cryptographic commit authentication). Base archive SHA-256 `e8e0cb1cdd912be0238ae3e72bd5e163c284862e11a8fa07b10398cbe4761a06`; GS25A-06 cumulative overlay SHA-256 `0955f71adcea882b764a10147a0152d15d26d30e9f902a5bcdb4811091241d23`. All 137 reconstructed baseline file hashes matched the supplied GS25A-06 evidence. Frontend baseline SHA-256 `dc449c29e97f6bf989a66d0e44bd13dc47e20a6f81e87be1866201a62c24fb18`. Use the complete baseline and candidate hash lists in the external evidence bundle. No owner workstation access.

## Identity contract and inventory disposition

| Surface | Candidate contract |
|---|---|
| backend/config.py | APP_NAME GNINA Studio, APP_VERSION 1.2.1.dev0, APP_MILESTONE GS25A-07 |
| health and OpenAPI | Existing JSON/schema, version updated via configuration; health milestone header GS25A-07; review mode unchanged |
| pyproject.toml | Existing package name and dependency list; development version 1.2.1.dev0 (PEP 440) |
| frontend/index.html | Title, sidebar, health compatibility check, shared About content synchronized; no visual redesign |
| distribution/desktop.py | Exact health expectation and shortcut label synchronized |
| distribution/permanent.py | Existing config-derived versioned path and name; no code change |
| master documents and release-facing guides | Current declarations updated; prior build sections explicitly retained as historical |
| tests | Existing health, identity, launcher and installer assertions updated for candidate; new rendered About content regression; review command test expanded, not suppressed |
| SHA256SUMS and release/source-inventory.tsv | Historical strict distribution records remain byte-identical; final regeneration deferred |

Existing static version declarations are deliberately synchronized and checked in regression tests rather than introducing a new runtime/template architecture. Historical comments (e.g. GS25A-04-FIX01 presentation markers), scientific-specific tests, archived release assessment and PATCH-MANIFEST.txt remain historical, not current version sources. The environment-report script's older ProLIF assessment remains unchanged and is not a current scientific capability or validation assessment. The GNINA-side integration planning document is updated only for build identity, not interoperability. See external `identity-inventory.txt` for source locations.

## Actual test evidence

Earlier GS25A-06 supplied evidence: 541/547 total (242 frontend, 286 backend, 13 distribution passed). New candidate-focused tests first failed against the unchanged application: 5 Python failures / 10 passes (41 deselected), 5 Node failures / 8 passes. After implementation: 16 focused Python passes (47 deselected) and 13 focused Node passes, including review script checks. Focused counts overlap the full suite below and are not added to totals.

| Selected distinct general case group | Passed | Failed | Total |
|---|---:|---:|---:|
| Python general non-loopback | 286 | 0 | 286 |
| Live workspace restart | 1 | 0 | 1 |
| General Node | 243 | 0 | 243 |
| Desktop launcher non-live | 4 | 0 | 4 |
| Live desktop launcher | 1 | 0 | 1 |
| Permanent install | 5 | 3 | 8 |
| Distribution hygiene | 3 | 0 | 3 |
| Strict manifest/inventory | 0 | 2 | 2 |
| Total | 543 | 5 | 548 |

The About-dialog regression is corrected. The extra Node case evaluates actual shared About content with an inert DOM stand-in; not interactive browser evidence. Previously passing cases were retained; changed version assertions use the proposed identity. No native execution, scientific-specific suites or browser acceptance were run. Distribution checks remain strict: the two manifest checks and the three permanent-install tests requiring a valid distribution remain failed. The five passing permanent-install tests do not establish installer acceptance with a frozen valid manifest. No manifests were regenerated. A strict qualification invocation stops at the failed initial inventory; separate distribution runs provide the full failure evidence. Logs are outside the source tree. The qualification document records the results after general and launcher execution; no executable files were changed after those runs.

Review container: Linux x86-64, Python 3.13.5, Node 22.16.0, FastAPI 0.128.2, Starlette 0.50.0, Uvicorn 0.48.0, Pydantic 2.13.5, SQLite 3.46.1, HTTPX 0.28.1, pytest 9.0.2. Used the container's `/opt/pyvenv` Python with the review launcher prefix contract for testing; not the owner's Conda installation. Dependency check returned 1 (MoviePy 2.2.1 requires Pillow <12.0, installed 12.3.0); no dependency modifications. `check.sh --diagnostic` ran the regressions while retaining the dependency failure and nonzero overall status. Owner-reported prior Python 3.12.16, Node 20.20.2 and clean dependency check are historical evidence only.

## Qualification commands and acceptance

`bash scripts/check.sh` is the normal general development gate: dedicated prefix isolation, metadata and dependency check, then explicit Python and Node review selections with a separate workspace restart test. Unknown test files fail closed until classified; scientific-specific suites are not run. Workspace and preference paths are isolated in a new disposable directory, engine environment variables are removed, bytecode/cache safeguards retained. `--diagnostic` permits collecting regression evidence after a dependency failure but still exits nonzero. Do not use it to claim acceptance. `bash scripts/qualify.sh` is the strict distribution gate: exact inventory first, the same general command, isolated launcher/installer/hygiene runs and exact inventory again. The initial inventory currently fails intentionally as the source is not frozen; no bypass is authorized.

Use the external local-verification instructions to verify all baseline and candidate checksums in a disposable exact source copy, apply the incremental ZIP only after approval, and run `check.sh` using the actual dedicated Conda environment. Stop existing review servers first. Confirm 287 Python and 243 Node passes, clean dependencies, version agreement in title/sidebar/About, live health JSON and milestone header, save/reopen and restart with inert records. Review browser keyboard/focus, Settings Centre and existing layout separately; these interactive checks are Not run here. Permanent installation/rollback and final exact inventory qualification are deferred until source freeze, with existing protections intact. No Git checkpoint or release promotion until independent and owner acceptance.
