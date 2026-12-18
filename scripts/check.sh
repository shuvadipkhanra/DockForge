#!/usr/bin/env bash
# General review-mode regressions only. Never use the owner's workspace.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
source scripts/review-python.sh
review_python_init || exit 1
source scripts/review-suite.sh
if [[ $# -gt 1 || ( $# -eq 1 && ${1:-} != --diagnostic ) ]]; then
  echo 'Usage: bash scripts/check.sh [--diagnostic]' >&2; exit 2
fi
validate_review_selection || exit 1
setup_review_workspace || exit 1
trap 'rm -rf -- "$qualification_workspace"' EXIT
failed=0
run_gate 'Environment metadata' bash scripts/environment-status.sh
run_gate 'Dependency consistency' review_python -m pip check
if (( failed != 0 )) && [[ ${1:-} != --diagnostic ]]; then
  echo 'General qualification stopped at environment/dependency gate.' >&2; exit 1
fi
printf '\nPython selection:\n%s\n' "${review_python_tests[@]}"
printf '\nNode selection:\n%s\n' "${review_node_tests[@]}"
run_gate 'Python general regressions' review_python -m pytest -q -p no:cacheprovider "${review_python_tests[@]}" -k 'not test_loopback_server_restart'
run_gate 'Workspace restart regression' review_python -m pytest -q -p no:cacheprovider tests/test_workspace_preferences.py::test_loopback_server_restart
run_gate 'Node general regressions' node --test "${review_node_tests[@]}"
if (( failed != 0 )); then echo 'General qualification: FAIL (see gates above)' >&2; exit 1; fi
echo 'General review qualification: PASS; distribution and browser acceptance are separate.'
