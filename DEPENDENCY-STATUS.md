# Dependency status — GS25A-07 (recorded, not a lockfile)

**Development candidate only — owner version approval pending.** See `docs/GS25A-07-QUALIFICATION.md` for current evidence and acceptance commands. Use a disposable source copy and `bash scripts/check.sh` in the dedicated environment; strict `bash scripts/qualify.sh` remains blocked until source freeze and manifest regeneration. No dependency changes, permanent installation, data migration or scientific qualification are authorized by this milestone.

---

## Historical record (not current installation or acceptance instructions)

# Dependency status — recorded, not a lockfile

Existing application requirements: Python >=3.12; FastAPI, Uvicorn, Pydantic; HTTPX and pytest for review tests. Node runs existing built-in test harness; no npm installation required. Reuse the dedicated `gnina-studio` environment only if compatible. Do not install new packages under GS23A.

GS17A measured Linux, Python 3.13.5, Node 22.16.0, FastAPI 0.128.2, Uvicorn 0.48.0, Pydantic 2.13.5, HTTPX 0.28.1, pytest 9.0.2. Shared development environment only, not an owner environment inventory or tested installation lock. The previous MoviePy/Pillow conflict remained unresolved. Record the actual owner environment through `scripts/environment-status.sh` and `scripts/check.sh`; preserve outputs with the acceptance evidence. No package installation, remediation or compatibility claim. Existing ProLIF 2.2.1 in base Conda is owner-reported and unqualified. Do not share environments via inherited PYTHONPATH.

## GS19A owner report

ProLIF 2.2.1 in base Conda (Python 3.12.10); dependency consistency reportedly passed in that environment. GNINA Studio Python 3.12.16 is also owner-reported. Neither environment was independently inspected here. No integration or compatibility claim; see `release/PROLIF-COMPATIBILITY.md`. Builder dependency results are separate.

## GS20A

Shared Linux test environment: Python 3.13.5 and Node 22.16.0; environment isolation command passed using simulated Conda prefix metadata. `pip check` still fails on MoviePy 2.2.1 / Pillow 12.3.0. No dependency changes. The owner-reported base Conda installation is not evidence of GNINA Studio environment compatibility. Installed (reported), compatible (unqualified), connected (no), scientifically validated (no) are separate states. See `release/PROLIF-COMPATIBILITY.md`.

## GS21A

Environment status command passed in shared Linux Python 3.13.5; dependency check failed on the same MoviePy 2.2.1 / Pillow 12.3.0 conflict and cache warning. Actual owner environment not inspected. No package changes.

## GS22A — recorded warning and environment status

Owner-provided historical GS08B terminal output (125 Python cases passed, one warning) reported `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` Preserve this exact diagnostic as historical owner evidence, not a fresh finding or an instruction to install anything. GS22A shared-environment review pytest reported 271 passed and no warning summary. The development environment reports Python 3.13.5, Node 22.16.0, FastAPI 0.128.2, Uvicorn 0.48.0, Pydantic 2.13.5, HTTPX 0.28.1 and pytest 9.0.2. `pip check` exited 1 on MoviePy 2.2.1 requiring Pillow <12.0,>=9.2.0 while 12.3.0 is installed; pip cache warning also recorded. Environment status exited 0 using simulated Conda prefix metadata. No demonstrated Starlette/httpx compatibility defect in the exercised review-mode tests and no dependency installation, pin change, suppression or remediation. Owner gnina-studio dependency and warning readback remain required; do not equate owner-reported base Conda pass with Studio qualification.

## GS23A

No dependency version changes. Unified qualification runs the existing isolated Python with explicit `-E -B -s`, records `pip check` and collects all review/distribution gates without ignoring a failure. The historical Starlette/httpx warning above is retained without warning suppression or dependency changes. See actual GS23A environment metadata and exit logs.
