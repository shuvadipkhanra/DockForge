#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")/.."
if [[ $# != 2 ]]; then
  echo 'Usage: bash distribution/launch-review.sh CONDA_PREFIX WORKSPACE' >&2
  exit 2
fi
# Child process only: use the explicitly selected existing prefix, never PATH Python.
export CONDA_DEFAULT_ENV=gnina-studio CONDA_PREFIX="$1"
unset GNINA_STUDIO_ENGINE_ENABLED
source scripts/review-python.sh
review_python_init
exec "$REVIEW_PYTHON" -E -B -s distribution/desktop.py --launch "$2"
