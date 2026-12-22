#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

export GNINA_STUDIO_ENGINE_ENABLED="${GNINA_STUDIO_ENGINE_ENABLED:-1}"
if [[ -z "${GNINA_STUDIO_GNINA_PATH:-}" ]]; then
  if [[ -x "$HOME/bin/gnina-cuda12.sh" ]]; then
    export GNINA_STUDIO_GNINA_PATH="$HOME/bin/gnina-cuda12.sh"
  else
    export GNINA_STUDIO_GNINA_PATH="$(command -v gnina || echo "$HOME/bin/gnina")"
  fi
fi

if [[ -f "$GNINA_STUDIO_GNINA_PATH" ]]; then
  export GNINA_STUDIO_GNINA_SHA256="${GNINA_STUDIO_GNINA_SHA256:-$(sha256sum "$GNINA_STUDIO_GNINA_PATH" | awk '{print $1}')}"
fi

if [[ -z "${GNINA_STUDIO_GPU_UUID:-}" ]] && command -v nvidia-smi >/dev/null 2>&1; then
  export GNINA_STUDIO_GPU_UUID="$(nvidia-smi --query-gpu=uuid --format=csv,noheader 2>/dev/null | head -n 1 | tr -d '[:space:]')"
fi

if [[ -z "${GNINA_STUDIO_PROLIF_PYTHON:-}" ]] && [[ -x "$HOME/miniconda3/envs/dockforge-sci/bin/python" ]]; then
  export GNINA_STUDIO_PROLIF_PYTHON="$HOME/miniconda3/envs/dockforge-sci/bin/python"
fi

export DOCKFORGE_AUTH_ENABLED="${DOCKFORGE_AUTH_ENABLED:-1}"
UVICORN_BIN="${UVICORN_BIN:-$HOME/miniconda3/envs/gnina-studio/bin/uvicorn}"
if [[ ! -x "$UVICORN_BIN" ]]; then
  UVICORN_BIN="$(command -v uvicorn)"
fi

if [[ -z "${GNINA_STUDIO_ATOMDOCK_PYTHON:-}" ]] && [[ -x "$HOME/miniconda3/envs/dock-exp/bin/python" ]]; then
  export GNINA_STUDIO_ATOMDOCK_PYTHON="$HOME/miniconda3/envs/dock-exp/bin/python"
fi

echo "Launching DockForge in Scientific Mode:"
echo "  GNINA : ${GNINA_STUDIO_GNINA_PATH:-not found}"
echo "  SHA256: ${GNINA_STUDIO_GNINA_SHA256:-unset}"
echo "  GPU   : ${GNINA_STUDIO_GPU_UUID:-CPU-only}"
echo "  SciPy : ${GNINA_STUDIO_PROLIF_PYTHON:-unset}"
echo "  ADE   : ${GNINA_STUDIO_ATOMDOCK_PYTHON:-unset}"

exec "$UVICORN_BIN" backend.main:app --host "${DOCKFORGE_HOST:-127.0.0.1}" --port "${DOCKFORGE_PORT:-8000}"
