import base64
import gzip
from pathlib import Path
from uuid import uuid4
import pytest

from backend.engine.screening import (
    ScreeningStore,
    default_vsw_preset,
    prepare_and_triage_ligands,
    select_tier_survivors,
)


def _b64(text: str) -> str:
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def _make_sdf(names: list[str]) -> str:
    blocks = []
    for nm in names:
        blocks.append(
            f"{nm}\n  RDKit\n\n  1  0  0  0  0  0  0  0  0  0999 V2000\n"
            "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
            "M  END\n$$$$\n"
        )
    return "".join(blocks)


class FakeEngineStore:
    """In-memory sequential EngineJobStore stand-in for fast 3-tier funnel tests."""

    def __init__(self, tmp_path: Path, score_map: dict[str, float]):
        self.root = tmp_path / "jobs"
        self.root.mkdir(parents=True, exist_ok=True)
        self.score_map = score_map
        self.jobs: dict[str, dict] = {}
        self.submitted_specs: list = []

    def _job_dir(self, ident: str) -> Path:
        return self.root / ident

    def create(self, spec):
        # Verify strict sequentiality: no other job may still be running
        active = [j for j in self.jobs.values() if j["status"] in ("queued", "running")]
        assert not active, f"Parallel execution violated: {active}"
        jid = str(uuid4())
        jdir = self._job_dir(jid)
        (jdir / "output").mkdir(parents=True, exist_ok=True)
        lig_name = spec.files["ligand"].original_name
        # Derive deterministic affinity from ligand filename + engine
        base_score = self.score_map.get(lig_name, -6.0)
        if spec.engine == "gnina":
            base_score -= 0.5
        sdf = (
            f"{lig_name}\n  DockForge\n\n  1  0  0  0  0  0  0  0  0  0999 V2000\n"
            "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
            f"M  END\n> <minimizedAffinity>\n{base_score:.3f}\n> <CNNscore>\n0.85\n$$$$\n"
        )
        with gzip.open(jdir / "output" / "docked.sdf.gz", "wt", encoding="utf-8") as fh:
            fh.write(sdf)
        rec = {"id": jid, "status": "running", "spec": spec.public()}
        self.jobs[jid] = rec
        self.submitted_specs.append(spec)
        return rec

    def complete_active(self):
        for j in self.jobs.values():
            if j["status"] == "running":
                j["status"] = "succeeded"

    def get(self, ident: str):
        return self.jobs.get(ident)

    def cancel(self, ident: str):
        if ident in self.jobs:
            self.jobs[ident]["status"] = "cancelled"
        return self.jobs.get(ident)


def test_default_vsw_preset_has_three_glide_tiers():
    preset = default_vsw_preset()
    assert preset["mode"] == "vsw_funnel"
    assert len(preset["tiers"]) == 3
    assert [t["tier"] for t in preset["tiers"]] == [1, 2, 3]
    assert preset["tiers"][0]["engine"] == "vina"
    assert preset["tiers"][1]["engine"] == "gnina"
    assert preset["tiers"][2]["cnn_scoring"] == "rescore"
    assert preset["tiers"][1]["rank_by"] == "cnn_vs"
    assert preset["tiers"][2]["rank_by"] == "cnn_vs"


def test_select_tier_survivors_percent_and_top_n():
    scored = [
        {"id": 1, "idx": 1, "score": -6.0},
        {"id": 2, "idx": 2, "score": -9.2},
        {"id": 3, "idx": 3, "score": -7.5},
        {"id": 4, "idx": 4, "score": -8.1},
    ]
    surv, elim = select_tier_survivors(scored, keep_percent=50.0)
    assert surv == [2, 4]
    assert elim == [3, 1]

    surv_cap, elim_cap = select_tier_survivors(scored, keep_percent=100.0, keep_top_n=1)
    assert surv_cap == [2]
    assert len(elim_cap) == 3


def test_stage0_sdf_ingestion_and_smiles_guard():
    ligs = prepare_and_triage_ligands(
        ligand_sdf=_make_sdf(["molA", "molB"]),
        prefilter={"enabled": False},
    )
    assert [l["name"] for l in ligs] == ["molA", "molB"]
    assert all(l["triage_status"] == "passed" for l in ligs)


def test_stage0_triage_filters_invalid_smiles():
    from backend.engine.screening import ScreeningError
    try:
        ligs = prepare_and_triage_ligands(
            smiles_records=[
                {"name": "aspirin", "smiles": "CC(=O)Oc1ccccc1C(=O)O"},
                {"name": "broken_mol", "smiles": "NOT_A_SMILES!!!"},
            ],
            prefilter={"enabled": True, "max_mw": 500.0, "exclude_pains": True},
        )
    except ScreeningError as exc:
        if "RDKit is required" in str(exc):
            pytest.skip("RDKit not available in isolated test environment")
        raise
    assert len(ligs) == 2
    assert ligs[0]["triage_status"] == "passed"
    assert ligs[0]["sdf_text"].strip().endswith("$$$$")
    assert ligs[1]["triage_status"] == "filtered"
    assert "Invalid SMILES" in ligs[1]["triage_reason"]


def test_sequential_three_tier_funnel_and_pause_resume(tmp_path):
    store = ScreeningStore(tmp_path)
    store.initialize()
    fake_engine = FakeEngineStore(
        tmp_path,
        {"lig_1.sdf": -6.1, "lig_2.sdf": -9.4, "lig_3.sdf": -7.0, "lig_4.sdf": -8.5},
    )
    camp = store.create_campaign({
        "name": "Test 3-Tier Funnel",
        "mode": "vsw_funnel",
        "receptor": {"name": "rec.pdb", "data_base64": _b64("ATOM      1  CA  ALA A   1       0.000   0.000   0.000\n")},
        "box": {"center_x": 0, "center_y": 0, "center_z": 0, "size_x": 20, "size_y": 20, "size_z": 20},
        "ligand_sdf": _make_sdf(["molA", "molB", "molC", "molD"]),
        "prefilter": {"enabled": False},
        "tiers": [
            {"tier": 1, "name": "HTVS", "enabled": True, "engine": "vina", "exhaustiveness": 4, "num_modes": 3, "keep_percent": 50.0},
            {"tier": 2, "name": "SP", "enabled": True, "engine": "gnina", "exhaustiveness": 8, "num_modes": 5, "cnn_scoring": "rescore", "keep_percent": 50.0},
            {"tier": 3, "name": "XP", "enabled": True, "engine": "gnina", "exhaustiveness": 16, "num_modes": 5, "cnn_scoring": "refinement", "keep_top_n": 1},
        ],
    })
    cid = camp["id"]
    assert camp["counts"]["total"] == 4

    # Pause & Resume check
    paused = store.pause_campaign(cid)
    assert paused["status"] == "paused"
    assert store.tick(fake_engine) is False
    resumed = store.resume_campaign(cid)
    assert resumed["status"] == "running"

    # Drive sequential ticks until campaign finishes: 4 (T1) + 2 (T2) + 1 (T3) = 7 jobs
    for _ in range(40):
        store.tick(fake_engine)
        fake_engine.complete_active()
        cur = store.get_campaign(cid)
        if cur["status"] == "succeeded":
            break

    final = store.get_campaign(cid)
    assert final["status"] == "succeeded"
    assert final["current_stage"] == 3
    assert len(fake_engine.submitted_specs) == 7

    by_name = {l["name"]: l for l in final["ligands"]}
    assert by_name["molB"]["stage_reached"] == 3
    assert by_name["molB"]["status"] == "succeeded"
    assert by_name["molD"]["stage_reached"] == 2
    assert by_name["molD"]["status"] == "eliminated"
    assert by_name["molA"]["stage_reached"] == 1
    assert by_name["molA"]["status"] == "eliminated"

    exported_sdf = store.export_top_hits_sdf(cid)
    assert "DockForge_Tier3_Affinity" in exported_sdf
    assert "molB" in exported_sdf


def test_select_tier_survivors_ranks_by_cnn_vs():
    scored = [
        {"id": 1, "idx": 1, "score": -9.5, "cnn_score": 0.30, "cnn_affinity": 7.0},  # CNN_VS = 2.10 (wrong pose)
        {"id": 2, "idx": 2, "score": -7.8, "cnn_score": 0.90, "cnn_affinity": 6.8},  # CNN_VS = 6.12 (true pose)
    ]
    surv, elim = select_tier_survivors(scored, keep_percent=50.0, rank_by="cnn_vs")
    assert surv == [2]
    assert elim == [1]


def test_vina_hydrogen_detection_distinguishes_raw_and_protonated_pdb(tmp_path):
    from backend.engine.vina import _structure_has_hydrogens

    raw_pdb = tmp_path / "raw.pdb"
    raw_pdb.write_text("ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\n")
    assert _structure_has_hydrogens(raw_pdb) is False

    h_pdb = tmp_path / "with_h.pdb"
    h_pdb.write_text(
        "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\n"
        "ATOM      2  H   ALA A   1       1.000   0.000   0.000  1.00  0.00           H\n"
    )
    assert _structure_has_hydrogens(h_pdb) is True
