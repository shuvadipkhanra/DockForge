#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")/.."
source scripts/review-python.sh
review_python distribution/desktop.py "$@"
