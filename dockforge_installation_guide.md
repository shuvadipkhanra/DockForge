# DockForge — Complete Installation & Verification Guide

This guide sets up **DockForge** in full Scientific Mode on **Linux** or **Windows (WSL2 Ubuntu)** so every module works out of the box:

| DockForge Feature | Backend Tool / Package |
| :--- | :--- |
| Deep-learning docking & CNN rescoring | `gnina` (`v1.3.3`) + CUDA 12.8 runtime libs |
| Classical docking | AutoDock `vina` (`v1.2.7`) |
| Format conversion & PDBQT preparation | `obabel` (Open Babel), `meeko` |
| Cheminformatics & pose QC | `rdkit` |
| Interaction fingerprints (IFP / Current Pose) | `prolif`, `MDAnalysis` |
| 2D interaction diagrams | `pandamap` |
| 3D rendering & publication figures | `pymol` |
| Per-residue energy attribution (Residue Energy / ADE) | `atomdockexplain` |

---

## Quickstart (Automated)

For a fresh Linux or WSL2 Ubuntu environment:

```bash
git clone https://github.com/shuvadipkhanra/DockForge.git
cd DockForge
bash install_full.sh
```

Launch with `bash ~/DockForge/run_dockforge.sh` (or double-click `DockForge.bat` on Windows) and open **`http://127.0.0.1:8000`**.

---

## Manual Step-by-Step Installation

### 1. Prerequisites & Environment

Install `git`, `curl`, `wget`, and [Miniforge3](https://github.com/conda-forge/miniforge) on Ubuntu 22.04/24.04 (native Linux or WSL2):

```bash
sudo apt update && sudo apt install -y git curl wget
git clone https://github.com/shuvadipkhanra/DockForge.git
cd DockForge

source "$HOME/miniforge3/etc/profile.d/conda.sh"
conda create -n dockforge python=3.12 -y
conda activate dockforge

conda install -c conda-forge \
  rdkit openbabel vina pymol-open-source \
  prolif mdanalysis meeko \
  fastapi uvicorn pydantic reportlab matplotlib numpy pandas scipy \
  -y

pip install pandamap
```

*(If a `requirements.txt` file is present, also run `pip install -r requirements.txt`.)*

---

### 2. GNINA (`v1.3.3`) & CUDA 12.8 Runtime Libraries

The `gnina.cuda12.8.static` binary dynamically loads NVIDIA CUDA/cuDNN shared libraries at runtime. Install them in one pass with `CONDA_OVERRIDE_CUDA="12.8"` so Conda does not downgrade to CUDA 11.x on older host drivers:

```bash
CONDA_OVERRIDE_CUDA="12.8" conda install -c conda-forge \
  "cuda-version=12.8" \
  cudnn cuda-cudart libcublas libcusparse libcufft "libcusolver=11.*" \
  -y
```

Download GNINA and create a wrapper so subprocesses always see Conda's CUDA 12.8 libraries:

```bash
mkdir -p "$HOME/bin" "$HOME/DockForge/.tools/bin"

wget -O "$HOME/bin/gnina.bin" \
  "https://github.com/gnina/gnina/releases/download/v1.3.3/gnina.cuda12.8.static"
chmod +x "$HOME/bin/gnina.bin"

cat << WRAP > "$HOME/bin/gnina"
#!/usr/bin/env bash
export LD_LIBRARY_PATH="${CONDA_PREFIX}/lib:\${LD_LIBRARY_PATH:-}"
exec "\$HOME/bin/gnina.bin" "\$@"
WRAP
chmod +x "$HOME/bin/gnina"
ln -sf "$HOME/bin/gnina" "$HOME/DockForge/.tools/bin/gnina"

"$HOME/bin/gnina" --version
```

---

### 3. AtomDockExplain (ADE — Residue Energy Tab)

```bash
conda activate dockforge
pip install "git+https://github.com/pritampanda15/AtomicDockExplain.git"
python3 -c "import atomdockexplain; print('ADE:', getattr(atomdockexplain, '__version__', 'OK'))"
```

---

### 4. Environment Variables & Launch

Ensure `run_dockforge.sh` exports:

```bash
export GNINA_STUDIO_ENGINE_ENABLED=1
export GNINA_STUDIO_GNINA_PATH="$HOME/bin/gnina"
export GNINA_STUDIO_PROLIF_PYTHON="$CONDA_PREFIX/bin/python"
export GNINA_STUDIO_ATOMDOCK_PYTHON="$CONDA_PREFIX/bin/python"
export LD_LIBRARY_PATH="$CONDA_PREFIX/lib:${LD_LIBRARY_PATH:-}"
```

Start the server:

```bash
bash ~/DockForge/run_dockforge.sh
```

---

## Full Stack Verification

Run this inside the `(dockforge)` environment—every binary should resolve and every Python module should print `OK`:

```bash
python3 -c '
import shutil, subprocess
for b in ["gnina", "vina", "obabel", "pymol", "mk_prepare_receptor.py", "mk_prepare_ligand.py"]:
    print(f"BIN {b:24s}: {shutil.which(b)}")
for m in ["rdkit", "prolif", "MDAnalysis", "pandamap", "meeko", "pymol", "atomdockexplain"]:
    try: __import__(m); print(f"PY  {m:24s}: OK")
    except Exception as e: print(f"PY  {m:24s}: FAIL ({e})")
p = subprocess.run(["gnina", "--version"], capture_output=True, text=True)
print("GNINA:", (p.stdout or p.stderr).strip())
'
```

---

## Troubleshooting

* **`libcudnn.so.9` / `libcusolver.so.11` not found:** Confirm `~/bin/gnina` is the wrapper script (not a direct symlink to `gnina.bin`) and check missing libraries with `LD_LIBRARY_PATH="$CONDA_PREFIX/lib" ldd ~/bin/gnina.bin | grep "not found"`.
* **GNINA CUDA driver mismatch on older GPUs:** Enable CPU mode (`--no_gpu`) in the **Advanced** tab or update your host NVIDIA driver for CUDA 12.8.
* **AutoDock Vina `PDBQT parsing error: Unknown or inappropriate tag`:** Handled automatically in `backend/engine/vina.py` via `_sanitize_rigid_receptor_pdbqt()`, which strips non-standard PDB metadata records (`HEADER`, `TITLE`, etc.) before running Vina.
* **`AtomDockExplain runtime not configured` (`ADE: unset`):** Verify `atomdockexplain` is installed in `dockforge` and `GNINA_STUDIO_ATOMDOCK_PYTHON` points to `$CONDA_PREFIX/bin/python`.