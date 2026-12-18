#!/usr/bin/env bash
# Strict review distribution qualification; manifests are never regenerated here.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
source scripts/review-python.sh
review_python_init || exit 1
source scripts/review-suite.sh
# Retain the fail-closed exact-distribution gate before any test execution.
echo '=== Exact inventory BEFORE ==='
review_python distribution/tests/test_manifest.py . || exit 1
validate_review_selection || exit 1
setup_review_workspace || exit 1
trap 'rm -rf -- "$qualification_workspace"' EXIT
failed=0
run_gate 'General review qualification' bash scripts/check.sh
run_gate 'Desktop launcher regressions' run_distribution distribution/tests/test_launcher.py -k 'not test_live_launch_restart_and_preserve'
run_gate 'Live desktop launcher regression' run_distribution distribution/tests/test_launcher.py::PackagingTests::test_live_launch_restart_and_preserve
run_gate 'Permanent installation regressions' run_distribution distribution/tests/test_permanent_install.py
run_gate 'Distribution hygiene regressions' run_distribution distribution/tests/test_manifest_invocation.py distribution/tests/test_qualification.py
run_gate 'Exact inventory AFTER' review_python distribution/tests/test_manifest.py .
if (( failed != 0 )); then echo 'Qualification: FAIL (see failing gates above)' >&2; exit 1; fi
echo 'Automated review qualification: PASS; owner interactive acceptance is separate.'
