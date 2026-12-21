#!/usr/bin/env python3
"""Automated multi-target publication benchmark runner for DockForge Smart Auto-Calibrate."""
from __future__ import annotations

import argparse, base64, csv, json, shutil, statistics, subprocess, time, urllib.request
from pathlib import Path
from rdkit import Chem
from rdkit.Chem import AllChem

CURATED_TARGETS = [
    ("3ERT", "OHT", "A", "Nuclear Receptor (ER-alpha)"),
    ("1IEP", "STI", "A", "Kinase (Abl / Imatinib)"),
    ("1M17", "AQ4", "A", "Kinase (EGFR / Erlotinib)"),
    ("1KV2", "B96", "A", "Kinase (p38-alpha / BIRB796)"),
    ("4ASD", "BAX", "A", "Kinase (VEGFR2 / Sorafenib)"),
    ("1HSG", "MK1", "AB", "Aspartyl Protease (HIV-1 / Indinavir)"),
    ("1F0R", "815", "A", "Serine Protease (Factor Xa)"),
    ("2BM2", "PM2", "A", "Serine Protease (Thrombin)"),
    ("1EVE", "E20", "A", "Hydrolase (AChE / Donepezil)"),
    ("1XOZ", "CIA", "A", "Phosphodiesterase (PDE5 / Tadalafil)"),
    ("3LN1", "CEL", "A", "Oxidoreductase (COX-2 / Celecoxib)"),
    ("1SQN", "NDR", "A", "Nuclear Receptor (PR)"),
    ("1KE5", "LS1", "A", "Kinase (CDK2)"),
    ("2BR1", "PFP", "A", "Kinase (CHK1)"),
    ("4JX9", "URI", "A", "Shallow Fragment Case Study (AbPth)"),
]

def _obabel() -> str:
    return shutil.which("obabel") or "/usr/bin/obabel"

def prepare_target(pdb_id: str, ccd: str, chains: str, work_dir: Path) -> tuple[Path, Path]:
    tdir = work_dir / pdb_id.lower()
    tdir.mkdir(parents=True, exist_ok=True)
    rec_prep = tdir / f"{pdb_id.lower()}_rec_pH74.pdb"
    lig_prep = tdir / f"{pdb_id.lower()}_{ccd.lower()}_ccd.sdf"
    if rec_prep.exists() and lig_prep.exists():
        return rec_prep, lig_prep
    raw_pdb = tdir / f"{pdb_id}_raw.pdb"
    if not raw_pdb.exists():
        urllib.request.urlretrieve(f"https://files.rcsb.org/download/{pdb_id}.pdb", raw_pdb)
    lines = raw_pdb.read_text(errors="replace").splitlines()
    cset = set(chains)
    rec_lines = [l for l in lines if l.startswith("ATOM  ") and l[21] in cset and l[16] in (" ", "A")]
    lig_lines = [l for l in lines if l.startswith("HETATM") and l[21] in cset and l[17:20].strip() == ccd and l[16] in (" ", "A")]
    if lig_lines:
        first_key = (lig_lines[0][21], lig_lines[0][22:26])
        lig_lines = [l for l in lig_lines if (l[21], l[22:26]) == first_key]
    if not rec_lines or not lig_lines:
        raise RuntimeError(f"Could not extract receptor/ligand {ccd} (chains={chains}) from {pdb_id}")
    rec_raw = tdir / f"{pdb_id.lower()}_apo.pdb"
    lig_pdb = tdir / f"{pdb_id.lower()}_{ccd.lower()}.pdb"
    rec_raw.write_text("\n".join(rec_lines + ["END"]) + "\n")
    lig_pdb.write_text("\n".join(lig_lines + ["END"]) + "\n")
    subprocess.run([_obabel(), "-ipdb", str(rec_raw), "-opdb", "-O", str(rec_prep), "-p", "7.4"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmpl_sdf = tdir / f"{ccd}_ideal.sdf"
    if not tmpl_sdf.exists():
        urllib.request.urlretrieve(f"https://files.rcsb.org/ligands/download/{ccd}_ideal.sdf", tmpl_sdf)
    tmpl = Chem.MolFromMolFile(str(tmpl_sdf), sanitize=True, removeHs=True)
    pdb_mol = Chem.MolFromPDBFile(str(lig_pdb), sanitize=True, removeHs=True)
    if tmpl is not None and pdb_mol is not None:
        try:
            fixed = AllChem.AssignBondOrdersFromTemplate(tmpl, pdb_mol)
            raw_sdf = tdir / f"{pdb_id.lower()}_{ccd.lower()}_noh.sdf"
            Chem.MolToMolFile(fixed, str(raw_sdf))
            subprocess.run([_obabel(), "-isdf", str(raw_sdf), "-osdf", "-O", str(lig_prep), "-p", "7.4"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return rec_prep, lig_prep
        except Exception:
            pass
    subprocess.run([_obabel(), "-ipdb", str(lig_pdb), "-osdf", "-O", str(lig_prep), "-p", "7.4"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return rec_prep, lig_prep

def api_json(url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json", "X-Studio-Request": "review-project"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))

def run_one(base_url: str, pdb_id: str, ccd: str, family: str, rec_path: Path, lig_path: Path, engine: str, cutoff: float, seed: int, audit_dir: Path) -> dict:
    payload = {
        "name": f"Benchmark-{pdb_id}-{engine.upper()}",
        "mode": "auto",
        "engine": engine,
        "cutoff_angstrom": cutoff,
        "unbiased_conformer": True,
        "seed": seed,
        "receptor": {"name": rec_path.name, "data_base64": base64.b64encode(rec_path.read_bytes()).decode("ascii")},
        "reference_ligand": {"name": lig_path.name, "data_base64": base64.b64encode(lig_path.read_bytes()).decode("ascii")},
    }
    t0 = time.monotonic()
    created = api_json(f"{base_url}/api/v1/qc/redock-calibrate", payload)
    cid = created["id"]
    while True:
        time.sleep(2.0)
        rec = api_json(f"{base_url}/api/v1/qc/redock-calibrate/{cid}")
        if rec.get("status") not in ("queued", "running"):
            break
    elapsed = round(time.monotonic() - t0, 1)
    (audit_dir / f"{pdb_id}_{engine}_{cid[:8]}.json").write_text(json.dumps(rec, indent=2))
    try:
        with urllib.request.urlopen(f"{base_url}/api/v1/qc/redock-calibrate/{cid}/overlay.pml", timeout=30) as r:
            (audit_dir / f"{pdb_id}_{engine}_{cid[:8]}.pml").write_text(r.read().decode("utf-8"))
    except Exception:
        pass
    best = rec.get("best_rung") or (rec.get("rungs") or [{}])[-1]
    top1 = best.get("top1_rmsd")
    clashes = best.get("top1_clash_count")
    chiral = best.get("top1_chirality_preserved")
    pb_valid = isinstance(top1, (int, float)) and float(top1) <= cutoff and clashes == 0 and chiral is not False
    return {
        "pdb_id": pdb_id, "ligand": ccd, "family": family, "engine": engine,
        "status": rec.get("status"), "rungs_run": len(rec.get("rungs") or []),
        "winning_rung": (rec.get("locked_config") or {}).get("winning_rung") or best.get("code", ""),
        "top1_rmsd": top1, "best_rmsd": best.get("best_rmsd"),
        "clashes": clashes, "chirality_ok": chiral, "pb_valid": pb_valid,
        "diagnosis": best.get("diagnosis", ""), "runtime_s": elapsed, "calibration_id": cid,
    }

def write_latex_table(rows: list[dict], out_path: Path) -> None:
    lines = [
        r"\begin{table}[ht]", r"\centering",
        r"\caption{DockForge Smart Auto-Calibrate Multi-Target Re-Docking Benchmark (Unbiased ETKDGv3/MMFF94 Start, Cutoff $\le 2.0\,\text{\AA}$).}",
        r"\label{tab:dockforge_benchmark}", r"\begin{tabular}{lllccccc}", r"\toprule",
        r"PDB & Ligand & Engine & Rungs & Top-1 (\AA) & Best-of-N (\AA) & PB-Valid & Diagnosis \\", r"\midrule",
    ]
    for r in rows:
        t1 = f"{r['top1_rmsd']:.2f}" if isinstance(r["top1_rmsd"], (int, float)) else "--"
        bn = f"{r['best_rmsd']:.2f}" if isinstance(r["best_rmsd"], (int, float)) else "--"
        pb = "Yes" if r["pb_valid"] else "No"
        diag = str(r["diagnosis"]).replace("_", r"\_")
        lines.append(f"{r['pdb_id']} & {r['ligand']} & {r['engine'].upper()} & {r['rungs_run']} & {t1} & {bn} & {pb} & {diag} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    out_path.write_text("\n".join(lines) + "\n")

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8505")
    ap.add_argument("--engines", default="gnina,vina")
    ap.add_argument("--targets", default="3ERT,1IEP,4JX9", help="Comma-separated PDB IDs or ALL")
    ap.add_argument("--cutoff", type=float, default=2.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="benchmark_results")
    args = ap.parse_args()

    out_dir = Path(args.out)
    work_dir, audit_dir = out_dir / "inputs", out_dir / "audits"
    work_dir.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)

    wanted = None if args.targets.strip().upper() == "ALL" else {t.strip().upper() for t in args.targets.split(",") if t.strip()}
    targets = [t for t in CURATED_TARGETS if wanted is None or t[0] in wanted]
    engines = [e.strip().lower() for e in args.engines.split(",") if e.strip()]

    rows: list[dict] = []
    for pdb_id, ccd, chains, family in targets:
        print(f"\n=== Preparing {pdb_id} ({ccd}, chains={chains}) ===")
        rec_path, lig_path = prepare_target(pdb_id, ccd, chains, work_dir)
        for eng in engines:
            print(f"  Running Smart Auto-Calibrate [{eng.upper()}] on {pdb_id}...", flush=True)
            res = run_one(args.url.rstrip("/"), pdb_id, ccd, family, rec_path, lig_path, eng, args.cutoff, args.seed, audit_dir)
            rows.append(res)
            print(f"    -> {res['status'].upper():6s} | Top-1={res['top1_rmsd']} A | Best={res['best_rmsd']} A | Clashes={res['clashes']} | Chiral={res['chirality_ok']} | PB={res['pb_valid']} | {res['runtime_s']}s")

    csv_path = out_dir / "benchmark_summary.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    tex_path = out_dir / "benchmark_table.tex"
    write_latex_table(rows, tex_path)

    print("\n================ BENCHMARK SUMMARY ================")
    for eng in engines:
        sub = [r for r in rows if r["engine"] == eng]
        n = len(sub)
        t1_ok = sum(1 for r in sub if isinstance(r["top1_rmsd"], (int, float)) and r["top1_rmsd"] <= args.cutoff)
        bn_ok = sum(1 for r in sub if isinstance(r["best_rmsd"], (int, float)) and r["best_rmsd"] <= args.cutoff)
        pb_ok = sum(1 for r in sub if r["pb_valid"])
        med_t = statistics.median(r["runtime_s"] for r in sub) if sub else 0.0
        print(f"  {eng.upper():5s} (n={n}): Top-1 <= {args.cutoff}A = {t1_ok}/{n} ({100*t1_ok/n:.1f}%) | Best-of-N = {bn_ok}/{n} ({100*bn_ok/n:.1f}%) | PB-Valid = {pb_ok}/{n} ({100*pb_ok/n:.1f}%) | Median time = {med_t:.1f}s")
    print(f"Saved CSV  : {csv_path}\nSaved LaTeX: {tex_path}")

if __name__ == "__main__":
    main()
