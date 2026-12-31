#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"

export GNINA_STUDIO_ENGINE_ENABLED="${GNINA_STUDIO_ENGINE_ENABLED:-1}"
if [[ -z "${GNINA_STUDIO_GNINA_PATH:-}" ]]; then
  if [[ -x "$REPO_DIR/.tools/bin/gnina" ]]; then
    export GNINA_STUDIO_GNINA_PATH="$(readlink -f "$REPO_DIR/.tools/bin/gnina")"
  elif [[ -x "$HOME/bin/gnina-cuda12.sh" ]]; then
    export GNINA_STUDIO_GNINA_PATH="$HOME/bin/gnina-cuda12.sh"
  else
    export GNINA_STUDIO_GNINA_PATH="$(command -v gnina || echo "$HOME/bin/gnina")"
  fi
fi

if [[ -f "$GNINA_STUDIO_GNINA_PATH" ]]; then
  export GNINA_STUDIO_GNINA_SHA256="${GNINA_STUDIO_GNINA_SHA256:-$(sha256sum "$GNINA_STUDIO_GNINA_PATH" | awk '{print $1}')}"
fi

if [[ -z "${GNINA_STUDIO_GPU_UUID:-}" ]] && command -v nvidia-smi >/dev/null 2>&1; then
  export GNINA_STUDIO_GPU_UUID="$(nvidia-smi --query-gpu=uuid --format=csv,noheader 2>/dev/null | head -n 1 | tr -d '[:space:]' || true)"
fi

if [[ -z "${GNINA_STUDIO_PROLIF_PYTHON:-}" ]]; then
  for _py in \
    "${CONDA_PREFIX:+$CONDA_PREFIX/bin/python}" \
    "$HOME/miniconda3/envs/dockforge-sci/bin/python" \
    "$HOME/miniconda3/envs/dockforge/bin/python" \
    "$HOME/miniforge3/envs/dockforge/bin/python"; do
    if [[ -n "$_py" ]] && [[ -x "$_py" ]] && "$_py" -c "import prolif" >/dev/null 2>&1; then
      export GNINA_STUDIO_PROLIF_PYTHON="$_py"
      break
    fi
  done
fi

export DOCKFORGE_AUTH_ENABLED="${DOCKFORGE_AUTH_ENABLED:-1}"
if [[ -z "${UVICORN_BIN:-}" ]]; then
  if [[ -n "${CONDA_PREFIX:-}" ]] && [[ -x "$CONDA_PREFIX/bin/uvicorn" ]]; then
    UVICORN_BIN="$CONDA_PREFIX/bin/uvicorn"
  elif command -v uvicorn >/dev/null 2>&1; then
    UVICORN_BIN="$(command -v uvicorn)"
  elif [[ -x "$HOME/miniconda3/envs/gnina-studio/bin/uvicorn" ]]; then
    UVICORN_BIN="$HOME/miniconda3/envs/gnina-studio/bin/uvicorn"
  else
    echo "ERROR: uvicorn not found. Run: bash install_full.sh" >&2
    exit 1
  fi
fi

if [[ -z "${GNINA_STUDIO_ATOMDOCK_PYTHON:-}" ]]; then
  if [[ -x "$HOME/miniconda3/envs/dock-exp/bin/python" ]]; then
    export GNINA_STUDIO_ATOMDOCK_PYTHON="$HOME/miniconda3/envs/dock-exp/bin/python"
  elif [[ -n "${CONDA_PREFIX:-}" ]] && [[ -x "$CONDA_PREFIX/bin/python" ]]; then
    export GNINA_STUDIO_ATOMDOCK_PYTHON="$CONDA_PREFIX/bin/python"
  fi
fi

exec "$UVICORN_BIN" backend.main:app --host "${DOCKFORGE_HOST:-127.0.0.1}" --port "${DOCKFORGE_PORT:-8000}"
