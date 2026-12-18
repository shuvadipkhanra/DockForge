# GNINA Studio — Live Scientific Qualification Report (`SCI-04`)

- **Date (UTC):** 2026-12-14 03:22:00 UTC
- **Git Commit:** `ebf9ce3`
- **Receptor:** `/home/shuvadip/Documents/ Dr. Bose/apo.pdb`
- **Native / Reference Ligand:** `/home/shuvadip/Documents/ Dr. Bose/ccl.mol2`
- **GPU Device:** NVIDIA GeForce RTX 3050 Laptop GPU (`GPU-9feb88b8-03e8-0bff-78d2-2a00b27f25ce`)
- **Automated Test Baseline:** 604/604 passing (286 Python general + 1 workspace restart + 257 Node UI + 60 Engine/ProLIF)

## 1. Live Execution & Determinism Matrix

| Run | Mode | Seed | Exhaustiveness | Poses | Time (s) | Top Affinity (kcal/mol) | Top CNNscore | Top CNNaffinity | Output SHA-256 Verified |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| GPU-Run-A | GPU | 42 | 8 | 9 | 14.7 | -5.30687 | 0.8795602918 | 3.6384494305 | Yes |
| GPU-Run-B | GPU | 42 | 8 | 9 | 12.7 | -5.30687 | 0.8795602918 | 3.6384494305 | Yes |
| CPU-Parity | CPU (`--no_gpu`) | 42 | 4 | 5 | 72.1 | -5.30687 | 0.8795815706 | 3.6383521557 | Yes |

- **GPU Determinism (`seed=42`, Run A == Run B top pose & count):** `PASS`
- **Redocking Heavy-Atom RMSD (Run A vs. native `ccl.mol2`):** Pose 1 = `3.829` Å | Best of 9 = `3.829` Å | All poses = `[3.829, 4.382, 4.745, 5.014, 4.337, 4.268, 4.499, 4.605, 4.757]`

## 2. Live ProLIF Interaction Analysis (`ProLIF 2.2.1`)

- **Analyzed Pose:** `4jx9` (Pose 1)
- **Detected Interactions:** 9
- **2D SVG Diagram:** Generated (`8362` bytes, `9` callouts)
- **Top Contacts:** ASN12.A (HBAcceptor, 3.48 Å), ASN12.A (VdWContact, 2.55 Å), HIS22.A (VdWContact, 2.60 Å), TYR68.A (Hydrophobic, 4.20 Å), TYR68.A (VdWContact, 3.30 Å), ASN70.A (HBAcceptor, 3.00 Å), ASN70.A (HBDonor, 3.06 Å), ASN70.A (VdWContact, 3.00 Å), LEU150.A (VdWContact, 2.52 Å)
