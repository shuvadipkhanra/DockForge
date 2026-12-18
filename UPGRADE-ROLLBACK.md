# GS25A-07 — Upgrade and rollback boundaries

**Development candidate only — owner version approval pending.** See `docs/GS25A-07-QUALIFICATION.md` for current evidence and acceptance commands. Use a disposable source copy and `bash scripts/check.sh` in the dedicated environment; strict `bash scripts/qualify.sh` remains blocked until source freeze and manifest regeneration. No dependency changes, permanent installation, data migration or scientific qualification are authorized by this milestone.

---

## Historical record (not current installation or acceptance instructions)

# GS24A — Safe upgrade and rollback

Version 1.0.0 Review and Visualization Edition, candidate pending acceptance. Never migrate a live workspace. No automatic schema migration or data deletion is introduced.

1. Save intended changes, stop all review servers from their own terminals, and record the existing source, workspace and shortcut locations. Keep the previous release directory, installer ZIP and checksum unchanged. Follow INSTALL.md section 4 to create and verify a complete cold workspace backup outside source. Do not use scientific execution.
2. Verify the new external ZIP checksum; extract in a new directory; run both unified qualifications and owner interactive checks in disposable workspaces. The permanent installer copies the exact distribution to a version-specific directory. It refuses existing targets and shortcuts. Do not remove prior versions to force installation.
3. Before selecting existing records, make a separate cold copy of the old workspace and verify the copied hashes. Use that copy with the new review launcher. Check saved projects, IDs, original file bytes/checksums, immutable archives and annotation records. No production workspace reuse until these checks pass. The backend project/storage schema is unchanged from GS23B; compatibility with arbitrary older releases is not established.
4. Install with an explicit backed-up workspace path only after acceptance. Keep the previous shortcut and release. The two versions cannot run concurrently on the same port. Do not run multiple instances against one workspace.
5. To roll back, stop the new review service, retain its workspace and source unchanged, and open the previous accepted release using its existing shortcut **only if it points at a known compatible workspace**. For a safer rollback drill, restore the verified pre-upgrade cold backup into a new directory, and run the previous release's existing review launcher with its original environment prefix and the new copy's absolute path. Verify project IDs, bytes and archive hashes. Never replace current workspace data with the backup. New edits may not be present in the older backup; retain both copies for separate review. No automatic merge.
6. If an install is interrupted, inspect newly created version-specific paths; do not delete or replace any data directory. The installer attempts cleanup of only its newly created source/shortcut files on a caught error; abrupt termination may leave a partial installation requiring manual inspection. Exact integrity verification is required before launch.

Proposed checkpoint after independent and owner acceptance: owner-created commit containing accepted source and documentation; proposed tag `gs24a-v1.0.0-verified`. No commit ID invented and no tag created. ProLIF remains disconnected; all scientific verification flags remain false.
