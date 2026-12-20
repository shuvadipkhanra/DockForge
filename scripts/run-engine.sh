#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${CONDA_DEFAULT_ENV:-}" != gnina-studio ]]; then
  echo 'Activate gnina-studio first: conda activate gnina-studio' >&2
  exit 1
fi

GNINA_BIN="${GNINA_STUDIO_GNINA_PATH:-}"
if [[ -z "${GNINA_BIN}" ]]; then
  for candidate in \
    "$(command -v gnina 2>/dev/null || true)" \
    "${HOME}/bin/gnina" \
    "${CONDA_PREFIX:-}/bin/gnina" \
    "/usr/local/bin/gnina" \
    "/opt/gnina/gnina"; do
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

# Auto-discover isolated CUDA 12 / cuDNN 9 library dirs if gnina has unresolved shared libs
ENGINE_LIBS="${GNINA_STUDIO_ENGINE_LIBRARY_PATH:-}"
if [[ -z "${ENGINE_LIBS}" ]] && ldd "${GNINA_RESOLVED}" 2>/dev/null | grep -q "not found"; then
  CONDA_ROOT="$(dirname "$(dirname "${CONDA_PREFIX:-${HOME}/miniconda3/envs/gnina-studio}")")"
  for cudnn_so in "${CONDA_ROOT}"/envs/*/lib/python*/site-packages/nvidia/cudnn/lib/libcudnn.so.9; do
    if [[ -f "${cudnn_so}" ]]; then
      NV_ROOT="$(dirname "$(dirname "$(dirname "${cudnn_so}")")")"
      ENGINE_LIBS="$(find "${NV_ROOT}" -maxdepth 2 -type d -name lib 2>/dev/null | sort | paste -sd: -)"
      break
    fi
  done
fi

# Auto-discover isolated RDKit/ProLIF Python runtime (e.g. Pocket2Mol) for QC, ProLIF & Stage 0 triage
PROLIF_PY="${GNINA_STUDIO_PROLIF_PYTHON:-}"
if [[ -z "${PROLIF_PY}" ]]; then
  CONDA_ROOT="$(dirname "$(dirname "${CONDA_PREFIX:-${HOME}/miniconda3/envs/gnina-studio}")")"
  for candidate_py in "${CONDA_ROOT}/envs/dockforge-sci/bin/python" "${HOME}/miniconda3/envs/dockforge-sci/bin/python" "${CONDA_ROOT}/envs/Pocket2Mol/bin/python" "${HOME}/miniconda3/envs/Pocket2Mol/bin/python"; do
    if [[ -x "${candidate_py}" ]]; then
      PROLIF_PY="${candidate_py}"
      break
    fi
  done
fi

export GNINA_STUDIO_ENGINE_ENABLED=1
export GNINA_STUDIO_GNINA_PATH="${GNINA_RESOLVED}"
export GNINA_STUDIO_GNINA_SHA256="${GNINA_SHA}"
export GNINA_STUDIO_GPU_UUID="${GPU_UUID}"
if [[ -n "${ENGINE_LIBS}" ]]; then
  export GNINA_STUDIO_ENGINE_LIBRARY_PATH="${ENGINE_LIBS}"
fi
if [[ -n "${PROLIF_PY}" ]]; then
  export GNINA_STUDIO_PROLIF_PYTHON="${PROLIF_PY}"
fi

echo "============================================================"
echo " DockForge — ENGINE MODE ENABLED"
echo " Binary : ${GNINA_RESOLVED}"
echo " SHA256 : ${GNINA_SHA}"
echo " GPU    : ${GPU_UUID}"
echo " Libs   : ${ENGINE_LIBS:-<system default>}"
echo " ProLIF : ${PROLIF_PY:-<disabled>}"
echo " URL    : http://127.0.0.1:8505"
echo "============================================================"
exec env -u PYTHONPATH PYTHONNOUSERSITE=1 python -m uvicorn backend.main:app --host 127.0.0.1 --port 8505
