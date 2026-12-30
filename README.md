<p align="center">
  <img src="frontend/assets/logo-primary.png" alt="DockForge Logo" width="420" />
</p>

<h1 align="center">DockForge</h1>

<p align="center">
  <strong>Local Web Workspace for Molecular Docking, Interaction Profiling, and 500 DPI Reporting</strong>
</p>

## Highlights
- **500 DPI PDF Reports:** Pose QC table, Multi-Pose IFP Matrix, AtomDockExplain residue charts, and ProLIF contact distances.
- **Offline ProLIF:** 12 Å pocket-trimmed OpenBabel protonation via CLI/subprocess and bundled `vis-network.min.js`.
- **Hardened Backend:** Local-first execution (`127.0.0.1`) with 26/26 security and stability checks passed.

## Quick Install (Linux / WSL2)
    unzip DockForge-1.3.0-portable.zip
    cd DockForge-1.3.0
    bash install_dockforge_linux.sh
    conda activate dockforge
    bash start_dockforge.sh

Open `[http://127.0.0.1:8000](http://127.0.0.1:8000)`.

## Checksum (SHA-256)
    f235931ecdf97c7bb5c9d2cfe10927b77dc7bbc4e86ce24902b79e65dd9b30f6  DockForge-1.3.0-portable.zip

**Current build: GS25A-07 / v1.3.0**

## License
MIT License — see `LICENSE` and `THIRD_PARTY_LICENSES.md`.
