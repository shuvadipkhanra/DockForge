#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS_DIR="$REPO_DIR/.tools/bin"
ENV_NAME="${DOCKFORGE_ENV:-dockforge}"
GNINA_URL="https://github.com/gnina/gnina/releases/download/v1.3.3/gnina.cuda12.8.static"
VINA_URL="https://github.com/ccsb-scripps/AutoDock-Vina/releases/download/v1.2.7/vina_1.2.7_linux_x86_64"

mkdir -p "$TOOLS_DIR"

download_fast() {
  local url="$1" dir="$2" name="$3"
  if command -v aria2c >/dev/null 2>&1; then
    aria2c -x 16 -s 16 -k 1M -c -d "$dir" -o "$name" "$url"
  else
    curl -fL -C - -o "$dir/$name" "$url"
  fi
}

echo "==> [1/5] Checking Conda / Miniforge..."
CONDA_BASE=""
for cand in "$HOME/miniforge3" "$HOME/mambaforge" "$HOME/miniconda3" /opt/conda; do
  [ -f "$cand/etc/profile.d/conda.sh" ] && CONDA_BASE="$cand" && break
done
if [ -z "$CONDA_BASE" ]; then
  download_fast "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh" /tmp miniforge.sh
  bash /tmp/miniforge.sh -b -p "$HOME/miniforge3"
  rm -f /tmp/miniforge.sh
  CONDA_BASE="$HOME/miniforge3"
fi
source "$CONDA_BASE/etc/profile.d/conda.sh"

echo "==> [2/5] Setting up '$ENV_NAME' environment & core scientific stack..."
if ! conda env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  conda create -n "$ENV_NAME" -c conda-forge python=3.12 -y
fi
conda activate "$ENV_NAME"

PKG_MGR="conda"; command -v mamba >/dev/null 2>&1 && PKG_MGR="mamba"
"$PKG_MGR" install -c conda-forge -y \
  numpy scipy pandas matplotlib pillow rdkit prolif mdanalysis openbabel \
  fastapi uvicorn-standard pydantic httpx python-multipart reportlab pymol-open-source

python -m pip install --upgrade pandamap meeko
python -m pip install --upgrade posebusters atomdockexplain 2>/dev/null || true
python -m pip install --upgrade posebusters atomdockexplain 2>/dev/null || true
[ -f "$REPO_DIR/requirements.txt" ] && python -m pip install -r "$REPO_DIR/requirements.txt"

echo "==> [3/5] Ensuring GNINA (static v1.3.3) & AutoDock Vina (v1.2.7)..."
GNINA_BIN="$TOOLS_DIR/gnina"
if [ ! -x "$GNINA_BIN" ]; then
  if [ -x "$HOME/bin/gnina" ]; then
    ln -sf "$HOME/bin/gnina" "$GNINA_BIN"
  else
    download_fast "$GNINA_URL" "$TOOLS_DIR" gnina
    chmod +x "$GNINA_BIN"
  fi
fi

VINA_BIN="$CONDA_PREFIX/bin/vina"
if [ ! -x "$VINA_BIN" ]; then
  download_fast "$VINA_URL" "$CONDA_PREFIX/bin" vina
  chmod +x "$VINA_BIN"
fi

echo "==> [4/5] Writing zero-config launcher (run_dockforge.sh)..."
cat << LAUNCHER > "$REPO_DIR/run_dockforge.sh"
#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="\$(cd "\$(dirname "\${BASH_SOURCE[0]}")" && pwd)"
source "$CONDA_BASE/etc/profile.d/conda.sh"
conda activate "$ENV_NAME"

export PATH="\$REPO_DIR/.tools/bin:\$HOME/bin:\$PATH"
export GNINA_STUDIO_ENGINE_ENABLED=1
export GNINA_STUDIO_GNINA_PATH="\$(readlink -f "\$REPO_DIR/.tools/bin/gnina")"
export GNINA_STUDIO_GNINA_SHA256="\$(sha256sum "\$GNINA_STUDIO_GNINA_PATH" | awk '{print \$1}')"
export GNINA_STUDIO_PROLIF_PYTHON="\$CONDA_PREFIX/bin/python"
export GNINA_STUDIO_PANDAMAP_BIN="\$CONDA_PREFIX/bin/pandamap"

if command -v pymol >/dev/null 2>&1; then
  export DOCKFORGE_PYMOL_BIN="\$(command -v pymol)"
fi

if command -v nvidia-smi >/dev/null 2>&1; then
  export GNINA_STUDIO_NVIDIA_SMI="\$(command -v nvidia-smi)"
  GPU_UUID="\$(nvidia-smi --query-gpu=uuid --format=csv,noheader 2>/dev/null | head -n 1 | tr -d '[:space:]' || true)"
  [ -n "\$GPU_UUID" ] && export GNINA_STUDIO_GPU_UUID="\$GPU_UUID"
fi

export GNINA_STUDIO_WORKSPACE="\${GNINA_STUDIO_WORKSPACE:-\${DOCKFORGE_STORAGE_DIR:-\$REPO_DIR/workspace}}"
mkdir -p "\$GNINA_STUDIO_WORKSPACE"

cd "\$REPO_DIR"
exec bash start_dockforge.sh
LAUNCHER
chmod +x "$REPO_DIR/run_dockforge.sh"

echo "==> [5/5] Verifying full capability stack..."
export PATH="$TOOLS_DIR:$PATH"
"$GNINA_BIN" --version || echo "WARNING: gnina binary failed check (verify download completed)"
vina --version
obabel -V
python -c "import fastapi, uvicorn, pydantic, httpx, reportlab, matplotlib, PIL, rdkit, prolif, MDAnalysis, pandamap, meeko; print('Python stack: OK')"
cd "$REPO_DIR"
python -c "
from backend.engine.registry import discover_engines
res = discover_engines(gnina_binary='$GNINA_BIN')
for e in res['engines']:
    if e['implemented']:
        print(f\"{e['id']:6s} ready={e['ready']} bin={e['binary']}\")
"
echo "Setup complete. Start anytime with: bash $REPO_DIR/run_dockforge.sh"
