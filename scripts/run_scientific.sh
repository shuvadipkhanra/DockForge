#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8505}"
WORKSPACE_DIR="${GNINA_STUDIO_WORKSPACE:-$HOME/GNINA-Studio-Projects}"
mkdir -p "$WORKSPACE_DIR"

if [[ "${CONDA_DEFAULT_ENV:-}" == "gnina-studio" ]] && command -v uvicorn >/dev/null 2>&1; then
  UVICORN_BIN="$(command -v uvicorn)"
elif [[ -x "$HOME/miniconda3/envs/gnina-studio/bin/uvicorn" ]]; then
  UVICORN_BIN="$HOME/miniconda3/envs/gnina-studio/bin/uvicorn"
else
  echo "Error: gnina-studio uvicorn not found. Activate the gnina-studio Conda environment first." >&2
  exit 1
fi

GNINA_BIN="$(readlink -f "${GNINA_STUDIO_GNINA_PATH:-$HOME/bin/gnina}")"
if [[ ! -x "$GNINA_BIN" ]]; then
  echo "Error: GNINA binary not executable at $GNINA_BIN" >&2
  exit 1
fi
GNINA_SHA="$(sha256sum "$GNINA_BIN" | awk '{print $1}')"

GPU_UUID="${GNINA_STUDIO_GPU_UUID:-}"
if [[ -z "$GPU_UUID" ]] && command -v nvidia-smi >/dev/null 2>&1; then
  GPU_UUID="$(nvidia-smi --query-gpu=uuid --format=csv,noheader | head -n1 | tr -d '[:space:]')"
fi

LIB_PATHS="${GNINA_STUDIO_ENGINE_LIBRARY_PATH:-}"
if [[ -z "$LIB_PATHS" ]] && [[ -d "$HOME/miniconda3/envs/reinvent4/lib/python3.10/site-packages/nvidia" ]]; then
  LIB_PATHS="$(find "$HOME/miniconda3/envs/reinvent4/lib/python3.10/site-packages/nvidia" -maxdepth 2 -type d -name lib | paste -sd: -)"
fi

PROLIF_PY="${GNINA_STUDIO_PROLIF_PYTHON:-$HOME/miniconda3/bin/python}"
if [[ ! -x "$PROLIF_PY" ]]; then
  PROLIF_PY=""
fi

echo "=== GNINA Studio Scientific Mode ==="
echo "  URL        : http://${HOST}:${PORT}"
echo "  Workspace  : ${WORKSPACE_DIR}"
echo "  GNINA      : ${GNINA_BIN}"
echo "  SHA-256    : ${GNINA_SHA:0:16}..."
echo "  GPU UUID   : ${GPU_UUID:-none (CPU only)}"
echo "  ProLIF Py  : ${PROLIF_PY:-disabled}"
echo "===================================="

export GNINA_STUDIO_WORKSPACE="$WORKSPACE_DIR"
export GNINA_STUDIO_ENGINE_ENABLED=1
export GNINA_STUDIO_GNINA_PATH="$GNINA_BIN"
export GNINA_STUDIO_GNINA_SHA256="$GNINA_SHA"
[[ -n "$GPU_UUID" ]] && export GNINA_STUDIO_GPU_UUID="$GPU_UUID"
[[ -n "$LIB_PATHS" ]] && export GNINA_STUDIO_ENGINE_LIBRARY_PATH="$LIB_PATHS"
[[ -n "$PROLIF_PY" ]] && export GNINA_STUDIO_PROLIF_PYTHON="$PROLIF_PY"

exec "$UVICORN_BIN" backend.main:app --host "$HOST" --port "$PORT"
