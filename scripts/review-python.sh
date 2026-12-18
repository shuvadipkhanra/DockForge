#!/usr/bin/env bash
# Sourced by application-local review commands. Never edits Conda or parent shells.
review_python_init() {
  if [[ "${CONDA_DEFAULT_ENV:-}" != gnina-studio || "${CONDA_PREFIX:-}" != /* ]]; then
    echo 'Activate the dedicated gnina-studio Conda environment first (prefix required).' >&2
    return 1
  fi
  REVIEW_PYTHON="$CONDA_PREFIX/bin/python"
  if [[ ! -x "$REVIEW_PYTHON" ]]; then
    echo 'The gnina-studio environment Python is unavailable; check the active prefix.' >&2
    return 1
  fi
  # Protect child processes as well as the immediate Python invocation.
  unset PYTHONPATH PYTHONHOME PYTHONUSERBASE PYTHONSTARTUP
  export PYTHONNOUSERSITE=1
  # A matching environment name alone is insufficient; reject inconsistent prefixes.
  if ! "$REVIEW_PYTHON" -E -B -s -c 'import os, sys; sys.exit(os.path.realpath(sys.prefix) != os.path.realpath(sys.argv[1]))' "$CONDA_PREFIX" >/dev/null 2>&1; then
    echo 'The gnina-studio Python prefix does not match the active environment.' >&2
    return 1
  fi
}

review_python() (
  review_python_init || exit 1
  exec "$REVIEW_PYTHON" -E -B -s "$@"
)
