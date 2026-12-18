# GNINA Studio v1.2.1.dev0 — Development qualification

**Development candidate only — owner version approval pending.** See `docs/GS25A-07-QUALIFICATION.md` for current evidence and acceptance commands. Use a disposable source copy and `bash scripts/check.sh` in the dedicated environment; strict `bash scripts/qualify.sh` remains blocked until source freeze and manifest regeneration. No dependency changes, permanent installation, data migration or scientific qualification are authorized by this milestone.

---

## Historical record (not current installation or acceptance instructions)

# GNINA Studio v1.0.0 — Review and Visualization Edition

**Unaccepted distribution candidate.** For Linux Mint, using the existing dedicated `gnina-studio` Conda environment. No administrator rights, package installation, scientific execution, environment edits or shell configuration changes are required. This is complete application source with bundled offline viewer, not a bundled Python environment. Do not overwrite the working installation. The 1.0.0 label is provisional; dependency consistency, genuine browser operation and owner acceptance remain release gates.

**GS24A:** Extract this reconciled complete ZIP into a new directory; do not overlay a working installation. The embedded source version is 1.0.0; owner acceptance is pending. Archives, saved-project backup and restore are now in the archive dropdown in the upper toolbar. New project remains the primary global action. The Activity menu previews fixed synthetic UI states only; Review project is the actual review action. The simulated result/error labels open the explanatory activity overlay, not scientific output.

## 1. Extract safely and verify

Place the ZIP and its external `.sha256` file in your download/artifact directory. In a terminal there:

```bash
set -e
sha256sum -c GNINA-Studio-v1.0.0-GS24A.zip.sha256
RC_ROOT=$(mktemp -d "$HOME/GNINA Studio GS24A.XXXXXX")
unzip -q GNINA-Studio-v1.0.0-GS24A.zip -d "$RC_ROOT"
cd "$RC_ROOT/GNINA Studio GS24A"
sha256sum -c SHA256SUMS
conda activate gnina-studio
bash scripts/qualify.sh
```

Run from a clean extraction with port 8505 free. Expected 272 Python review, 207 Node and 18 distribution cases (497 distinct cases). The unified script performs strict pre/post inventory checks and runs all distribution tests together in normal discovery order. It uses explicit `-E -B -s` and disables pytest's cache provider. Any failure returns nonzero; after a valid precheck it reports remaining gates even if `pip check` fails. Capture the output **outside** the extracted application (e.g. `bash scripts/qualify.sh > ../GS24A-qualification.log 2>&1`); do not add log/cache files to the source directory. Repeat the command without cleaning or reordering tests. Do not install packages to work around a failed dependency gate. `scripts/check.sh` remains the narrower dependency-first review Python check. Five retained engine-specific suites are excluded from review qualification and remain Not run. See DEPENDENCY-STATUS.md and ACCEPTANCE.md.

After upgrading, an older unscoped last-project hint is discarded. Choose the intended saved project manually from Projects once; this does not change saved data. Future successful saves/opens associate the browser hint with the confirmed workspace. Missing projects do not cause automatic fallback or a misleading restoration error. Keep workspaces separate.

## 2. Start a disposable acceptance workspace before creating your permanent shortcut

Use a fresh external directory and the currently activated prefix. Port 8505 must be free; stop any previous server from its own terminal. No existing workspace is copied or merged.

```bash
REVIEW_WS=$(mktemp -d "$HOME/GNINA Studio acceptance.XXXXXX")
bash distribution/launch-review.sh "$CONDA_PREFIX" "$REVIEW_WS"
```

The launcher selects that existing prefix's Python, clears inherited Python environment paths, disables execution for the launched review service, waits for the exact review health response, and asks `xdg-open` to open `http://127.0.0.1:8505/`. If the browser does not open, visit that loopback address manually. Keep the terminal open. Save intended edits and press **Ctrl+C in that terminal**, then wait for the server-stopped message. Closing the browser is not shutdown. Never forcibly terminate a process during a save; if shutdown stalls, inspect its terminal and ask for local support. An occupied port or another launcher is refused, not reused or terminated.

Complete `ACCEPTANCE.md` using inert records only. The unified qualification already covers the launcher. If specifically requested for investigation, the isolated harness can also be run separately (ensure no server is running):

```bash
source scripts/review-python.sh
review_python distribution/tests/test_launcher.py
```

This harness uses a disposable HOME, simulated browser opener and inert stored notes; it does not replace a real desktop check.

## 3. Permanent installation after isolated qualification

From the exact verified extraction, activate the existing dedicated environment and run:

```bash
conda activate gnina-studio
bash distribution/install-permanent.sh
```

The default application directory is `${XDG_DATA_HOME:-$HOME/.local/share}/gnina-studio/releases/1.0.0-GS24A`. The persistent workspace is a separate sibling `${XDG_DATA_HOME:-$HOME/.local/share}/gnina-studio/workspace`. The application-menu shortcut and `$HOME/Desktop/gnina-studio-1.0.0-GS24A.desktop` are created exclusively; no previous shortcut or installation is overwritten. If your desktop folder is elsewhere, supply `--desktop-dir /absolute/path`. A nonempty default workspace is never silently reused. To deliberately choose an existing backed-up compatible workspace or a new location:

```bash
bash distribution/install-permanent.sh --workspace "$HOME/GNINA Studio Workspace"
```

Paths containing spaces are supported. Do not use linked or unusual paths. The installer checks the internal exact manifest and inventory before and after copying, but the external ZIP checksum must first be verified as in section 1. It does not install dependencies, edit shell configuration, or change existing records. Repeated installation refuses rather than replacing files. Launch **GNINA Studio 1.0.0 (GS24A Review)** from the menu or Desktop; Linux Mint may ask you to mark the desktop entry trusted. Save and use Ctrl+C in its terminal for graceful shutdown. If the prefix moves or dependencies are unavailable, stop and inspect the environment; no automatic package installation occurs. `distribution/install-desktop.sh` is the retained shortcut-only helper, not the permanent installer. See [UPGRADE-ROLLBACK.md](UPGRADE-ROLLBACK.md) before reusing data or reverting.

## 4. Backup and recovery

Use the existing per-project backup/restore UI for bounded backups; check the original-byte checksums and retained identifiers. Restoration is create-only and conflicts are refused. For a complete cold workspace backup, save, stop the review service, and ensure no other process is using the workspace. Set `WS` to the actual absolute workspace displayed by the launcher. Use a new backup directory outside both source and workspace:

```bash
# Set this to the actual selected workspace, not the application folder.
WS="$HOME/GNINA Studio Workspace"
BACKUP=$(mktemp -d "$HOME/GNINA Studio cold backup.XXXXXX")
cp -a -- "$WS" "$BACKUP/workspace"
(cd "$WS" && find . -type f -print0 | sort -z | xargs -0 -r sha256sum) > "$BACKUP/workspace.sha256"
(cd "$BACKUP/workspace" && sha256sum -c ../workspace.sha256)
```

Inspect for unexpected links and nonregular files first; do not follow them or copy an unsafe workspace. Store the backup securely. To test restoration, copy `BACKUP/workspace` to a new empty directory, verify its manifest, then open it via the review launcher with the copied path. Never replace the working workspace or restore over existing projects. Preserve the original backup unchanged. The in-app backup is not a replacement for a cold workspace backup. A physical owner recovery drill remains required.

## 5. Scope

Review and visualization only. Existing source includes historical engine modules and their tests for preservation, not operational authorization; do not invoke other launchers or engine routes. All three scientific verification flags remain false. ProLIF compatibility is unestablished. No new features or dependencies. Return actual local logs and checklist results before any release acceptance or Git checkpoint.

## GS23B annotation presentation acceptance

Read `docs/ANNOTATION-PRESENTATION-V1.md`. Use only the synthetic test fixture and a disposable workspace. The unified command tests the envelope in an isolated synthetic project object; for local interactive checks, use a disposable project with matching recorded identity, not an existing scientific project. Do not relabel external records to claim verified association. No ProLIF runtime or dependency changes.
