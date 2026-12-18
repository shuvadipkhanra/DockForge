#!/usr/bin/env bash
# User-level, version-specific installation. Does not install dependencies.
set -euo pipefail
cd "$(dirname -- "$0")/.."
source scripts/review-python.sh
review_python distribution/permanent.py "$@"
