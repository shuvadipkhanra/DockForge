#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${CONDA_DEFAULT_ENV:-}" != gnina-studio ]]; then
  echo 'Activate gnina-studio first: conda activate gnina-studio' >&2
  exit 1
fi

GNINA_BIN="${GNINA_STUDIO_GNINA_PATH:-}"
if [[ -z "${GNINA_BIN}" ]]; then
  for candidate in     "$(command -v gnina 2>/dev/null || true)"     "${HOME}/bin/gnina"     "${CONDA_PREFIX:-}/bin/gnina"     "/usr/local/bin/gnina"     "/opt/gnina/gnina"; do
    if [[ -n "${candidate}" && -x "${candidate}" ]]; then
      GNINA_BIN="${candidate}"
      break
    fi
  done
fi

if [[ -z "${GNINA_BIN}" || ! -x "${GNINA_BIN}" ]]; then
  echo 'gnina executable not found. Pass GNINA_STUDIO_GNINA_PATH=/path/to/gnina bash scripts/run-engine.sh' >&2
  exit 1
fi

GNINA_RESOLVED="$(readlink -f "${GNINA_BIN}")"
GNINA_SHA="${GNINA_STUDIO_GNINA_SHA256:-$(sha256sum "${GNINA_RESOLVED}" | awk '{print $1}')}"
GPU_UUID="${GNINA_STUDIO_GPU_UUID:-$(nvidia-smi --query-gpu=uuid --format=csv,noheader 2>/dev/null | head -n1 | tr -d '[:space:]')}"
if [[ -z "${GPU_UUID}" ]]; then
  echo 'No NVIDIA GPU UUID detected via nvidia-smi.' >&2
  exit 1
fi

export GNINA_STUDIO_ENGINE_ENABLED=1
export GNINA_STUDIO_GNINA_PATH="${GNINA_RESOLVED}"
export GNINA_STUDIO_GNINA_SHA256="${GNINA_SHA}"
export GNINA_STUDIO_GPU_UUID="${GPU_UUID}"

echo "============================================================"
echo " GNINA Studio — ENGINE MODE ENABLED"
echo " Binary : ${GNINA_RESOLVED}"
echo " SHA256 : ${GNINA_SHA}"
echo " GPU    : ${GPU_UUID}"
echo " URL    : http://127.0.0.1:8505"
echo "============================================================"
exec env -u PYTHONPATH PYTHONNOUSERSITE=1 python -m uvicorn backend.main:app --host 127.0.0.1 --port 8505
