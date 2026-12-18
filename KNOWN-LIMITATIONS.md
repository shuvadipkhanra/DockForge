# GS25A-07 — Known limitations and release gates

**Development candidate only — owner version approval pending.** See `docs/GS25A-07-QUALIFICATION.md` for current evidence and acceptance commands. Use a disposable source copy and `bash scripts/check.sh` in the dedicated environment; strict `bash scripts/qualify.sh` remains blocked until source freeze and manifest regeneration. No dependency changes, permanent installation, data migration or scientific qualification are authorized by this milestone.

---

## Historical record (not current installation or acceptance instructions)

# GS24A — Known limitations and release gates

**Unaccepted v1.0.0, Review and Visualization Edition.**

- Permanent installation: per-user versioned directories and separate shortcuts, no in-place upgrade. No automatic workspace migration or downgrade. Same-account filesystem races are not qualified; use trusted local paths. Explicit workspace reuse requires a verified cold backup and compatibility check on a copy. Actual Linux Mint desktop behavior and owner cold recovery remain Not run.
- Dependency consistency: shared test environment `pip check` exits 1: MoviePy 2.2.1 requires Pillow >=9.2.0,<12.0; installed 12.3.0. A pip cache warning also appears. No remediation. Owner's gnina-studio dependency check is outstanding; base Conda pass is not equivalent.
- Native browser behavior: fresh Chromium navigation returned ERR_BLOCKED_BY_ADMINISTRATOR before page load. Live Mol* background and toolbar appearance, native SVG/PNG and file downloads, viewport measurements, and disconnected browser operation are not qualified. Static rendering and mocked browser regression results are not live screenshots.
- Desktop: 5/5 launcher harness tests passed, including previously interrupted restart case. Existing separate workspace and inert saved database were preserved. Harness simulates Conda metadata and browser opener; actual Linux Mint desktop, actual owner permanent workspace and physical cold recovery are not run.
- ProLIF: owner-reported installed, compatibility unqualified, not connected, not scientifically validated. Static illustrations are not ProLIF-generated. Preserve the GS19A assessment; no integration or environment modification.
- Historical Starlette/httpx warning remains recorded. The stale-project startup 404 and unscoped cross-workspace hint defects have targeted fixes; actual owner reproduction and acceptance remain pending. The old browser hint is discarded without changing saved data.
- Original file/complex download is limited to eligible existing records and byte checks. No complex generation. No scientific meaning inferred from presentation metadata. Existing bounds and same-account filesystem trust limitations remain.
- Five engine-specific test suites, scientific processing, scientific validation, owner environment and independent acceptance: Not run. All three scientific verification flags remain false. No final release promotion or Git checkpoint. Public redistribution licensing remains subject to review.

- GS21A: Activity is an explicitly selected visual preview, not actual jobs, scheduler, persistent history or backend logs. Panel width/collapse and simulated activity are session-only. Live responsive layout, actual keyboard/pointer rendering, viewport equality and all requested screenshots remain unverified because browser navigation was blocked. Ten new targeted frontend regressions passed.

- GS22A: Local consistency checks on recorded annotation file identities do not certify their source, ownership, or relation to a molecular structure. Unlinked figures remain visibly unverified. No scientific data are generated. The existing recorded metadata checks are not a scientific association verification system.
- Distribution inventory verification intentionally requires exact clean contents. GS23A qualification checks before and after normal-order suites; explicit -E -B -s, no pytest cache, isolated launcher copies. No excluded cache files. No global `sys.argv` mutation on import.
- Historical owner terminal output showed `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` This is an upstream deprecation diagnostic, not a recommendation to install or change versions during GS22A. It was not reproduced in fresh Builder review pytest. Owner dependency consistency and warning disposition are open; the specific historical owner warning/notification disposition still needs local confirmation.

- GS23A: remembered navigation is scoped to the last confirmed workspace location and exact ID; the old unscoped hint requires explicit manual selection once. No fallback or ownership certification. A same-location database replacement or concurrent change by the local account is outside this check.
- Builder and owner dependency outcomes are distinct. An automated qualification command reporting a failed gate is not an acceptance; consult exact GS23A logs. Browser screenshots, responsive measurements, live native downloads, actual desktop and physical owner recovery are not established.

- GS23B: Only existing inert educational presentation records, no external-tool bridge. Declared source digests are syntactic records, not independently verified originals; matching IDs do not certify ownership. Uniqueness is scoped to active-project JSON envelopes. Legacy figures are not upgraded. SVG metadata includes declarations; raster exports include visible provenance but no full machine-readable checksum sidecar. Owner-reported GS23A 19/19 acceptance is historical; GS23B local acceptance is outstanding.
