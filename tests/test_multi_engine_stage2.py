"""Tests for Multi-Engine Stage 2: JobSpec engine parameter and end-to-end Vina execution."""
import base64
import gzip
from pathlib import Path
import time
import pytest

from backend.api.engine_jobs import _parse_sdf_poses
from backend.engine.command import output_path
from backend.engine.settings import EngineSettings
from backend.engine.spec import SpecError, parse_request
from backend.engine.store import EngineJobStore

SAMPLE_PDB = (
    'ATOM      1  CA  ALA A   1      10.000  20.000  30.000  1.00 10.00           C\n'
    'END\n'
)
SAMPLE_MOL2 = (
    '@<TRIPOS>MOLECULE\nlig1\n2 1\n@<TRIPOS>ATOM\n'
    '1 C1 10.0 20.0 30.0 C.3 1 LIG 0.0\n'
    '2 C2 12.0 22.0 32.0 C.3 1 LIG 0.0\n'
)


def _b64(text: str) -> str:
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def test_parse_request_engine_validation():
    base = {
        'receptor': {'name': 'rec.pdb', 'data_base64': _b64(SAMPLE_PDB)},
        'ligand': {'name': 'lig.mol2', 'data_base64': _b64(SAMPLE_MOL2)},
        'autobox_ligand': {'name': 'ref.mol2', 'data_base64': _b64(SAMPLE_MOL2)},
    }
    # Default engine is None (omitted from public spec for backward compatibility)
    s_default = parse_request(dict(base))
    assert s_default.engine is None
    assert 'engine' not in s_default.public()

    # Explicit vina engine accepted
    s_vina = parse_request(dict(base, engine='vina', exhaustiveness=4, num_modes=3))
    assert s_vina.engine == 'vina'
    assert s_vina.public()['engine'] == 'vina'

    # Unknown engine rejected
    with pytest.raises(SpecError, match='engine must be one of'):
        parse_request(dict(base, engine='unknown_dock'))


def test_vina_job_runs_end_to_end_and_produces_standardized_sdf(tmp_path: Path, monkeypatch):
    # Create lightweight fake obabel + vina scripts so the full EngineStore pipeline runs in <1s
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()

    fake_gnina = bin_dir / 'gnina'
    fake_gnina.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    fake_gnina.chmod(0o755)

    fake_obabel = bin_dir / 'obabel'
    fake_obabel.write_text(
        '#!/usr/bin/env python3\n'
        'import sys\n'
        'args = sys.argv[1:]\n'
        'out_path = args[args.index("-O") + 1]\n'
        'if "-opdbqt" in args:\n'
        '    open(out_path, "w").write("ATOM      1  C   LIG A   1      10.000  20.000  30.000  1.00  0.00     0.000 C\\n")\n'
        'elif "-osdf" in args:\n'
        '    open(out_path, "w").write("lig1\\n  FakeOB\\n\\n  1  0  0  0  0  0  0  0  0  0999 V2000\\n   10.0000   20.0000   30.0000 C   0  0\\nM  END\\n$$$$\\nlig1\\n  FakeOB\\n\\n  1  0  0  0  0  0  0  0  0  0999 V2000\\n   11.0000   21.0000   31.0000 C   0  0\\nM  END\\n$$$$\\n")\n',
        encoding='utf-8',
    )
    fake_obabel.chmod(0o755)

    fake_vina = bin_dir / 'vina'
    fake_vina.write_text(
        '#!/usr/bin/env python3\n'
        'import sys\n'
        'args = sys.argv[1:]\n'
        'out_path = args[args.index("--out") + 1]\n'
        'print("AutoDock Vina v1.2.5")\n'
        'open(out_path, "w").write(\n'
        '    "MODEL 1\\nREMARK VINA RESULT:   -8.7      0.000      0.000\\nENDMDL\\n"\n'
        '    "MODEL 2\\nREMARK VINA RESULT:   -7.9      1.250      2.410\\nENDMDL\\n"\n'
        ')\n',
        encoding='utf-8',
    )
    fake_vina.chmod(0o755)

    monkeypatch.setenv('GNINA_STUDIO_VINA_PATH', str(fake_vina))
    monkeypatch.setenv('GNINA_STUDIO_OBABEL_PATH', str(fake_obabel))

    ws = tmp_path / 'ws'
    ws.mkdir()
    settings = EngineSettings(
        binary=fake_gnina,
        binary_sha256='0' * 64,
        gpu_uuid='GPU-TEST',
        timeout_seconds=30,
        library_path=None,
        nvidia_smi=Path('/bin/true'),
    )
    store = EngineJobStore(ws, settings)
    store.initialize()

    spec = parse_request({
        'engine': 'vina',
        'receptor': {'name': 'rec.pdb', 'data_base64': _b64(SAMPLE_PDB)},
        'ligand': {'name': 'lig.mol2', 'data_base64': _b64(SAMPLE_MOL2)},
        'autobox_ligand': {'name': 'ref.mol2', 'data_base64': _b64(SAMPLE_MOL2)},
        'autobox_add': 4,
        'exhaustiveness': 4,
        'num_modes': 2,
    })

    rec = store.create(spec)
    assert rec['status'] == 'queued'
    assert rec['spec']['engine'] == 'vina'
    assert rec['gpu']['mode'] == 'cpu'

    # Tick until finished
    deadline = time.monotonic() + 10.0
    cur = rec
    while cur['status'] in ('queued', 'running') and time.monotonic() < deadline:
        store.tick()
        cur = store.get(rec['id'])
        time.sleep(0.05)

    assert cur['status'] == 'succeeded', f"Unexpected status: {cur}"
    assert cur['output'] is not None
    assert 'AutoDock Vina v1.2.5' in (cur['binary'].get('banner') or '')

    sdf_gz = output_path(Path(cur['directory']))
    sdf_text = gzip.decompress(sdf_gz.read_bytes()).decode('utf-8')
    rows = _parse_sdf_poses(sdf_text, output_filename='docked.sdf')
    assert len(rows) == 2
    assert rows[0]['Affinity (kcal/mol)'] == '-8.70000'
    assert rows[0]['Engine'] == 'vina'
    assert rows[0]['Vina_RMSD_LB'] == '0.000'
    assert rows[1]['Affinity (kcal/mol)'] == '-7.90000'
    assert rows[1]['Vina_RMSD_LB'] == '1.250'
