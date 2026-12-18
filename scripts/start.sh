#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/review-python.sh
review_python_init
exec "$REVIEW_PYTHON" -E -B -s -m uvicorn backend.main:app --host 127.0.0.1 --port 8505
