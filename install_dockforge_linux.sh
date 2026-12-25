#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_NAME="${DOCKFORGE_ENV_NAME:-dockforge}"

CONDA_EXE=""
for c in "${CONDA_EXE:-}" "$HOME/miniforge3/bin/conda" "$HOME/mambaforge/bin/conda" "$HOME/miniconda3/bin/conda" "$HOME/anaconda3/bin/conda" "$(command -v conda || true)"; do
  if [[ -n "$c" ]] && [[ -x "$c" ]]; then CONDA_EXE="$c"; break; fi
done
[[ -n "$CONDA_EXE" ]] || { echo "Install Miniforge3 first, then re-run." >&2; exit 1; }

if "$CONDA_EXE" env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  "$CONDA_EXE" env update -n "$ENV_NAME" -f "$DIR/environment-dockforge.yml" --prune
else
  "$CONDA_EXE" env create -n "$ENV_NAME" -f "$DIR/environment-dockforge.yml"
fi

"$CONDA_EXE" run -n "$ENV_NAME" pip install --no-deps pandamap atomdockexplain 2>/dev/null || true
"$CONDA_EXE" run -n "$ENV_NAME" python -c "import fastapi, uvicorn, pydantic, reportlab, PIL, rdkit, prolif, MDAnalysis; print('OK')"

echo "Done. Run:"
echo "  conda activate ${ENV_NAME}"
echo "  cd ${DIR} && bash start_dockforge.sh"
