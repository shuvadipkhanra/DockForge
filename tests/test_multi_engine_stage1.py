"""Tests for Multi-Engine Stage 1: engine discovery and AutoDock Vina adapter."""
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.engine.command import CommandError
from backend.engine.registry import discover_engines
from backend.engine.vina import (
    build_vina_argv,
    check_vina_argv,
    compute_autobox_from_file,
    inject_vina_sdf_properties,
    parse_vina_pdbqt_remarks,
)
from backend.main import app


def test_discover_engines_schema():
    info = discover_engines()
    assert isinstance(info['engines'], list)
    ids = [e['id'] for e in info['engines']]
    assert 'gnina' in ids and 'vina' in ids
    gnina = next(e for e in info['engines'] if e['id'] == 'gnina')
    vina = next(e for e in info['engines'] if e['id'] == 'vina')
    assert gnina['capabilities']['cnn_scoring'] is True
    assert vina['capabilities']['cnn_scoring'] is False
    assert vina['capabilities']['needs_pdbqt'] is True


def test_engines_api_endpoint():
    client = TestClient(app, base_url='http://127.0.0.1')
    res = client.get('/api/v1/engines')
    assert res.status_code == 200
    body = res.json()
    assert 'engines' in body and 'default_engine' in body and 'tools' in body


def test_vina_autobox_from_mol2(tmp_path: Path):
    mol2 = tmp_path / 'ref.mol2'
    mol2.write_text(
        '@<TRIPOS>MOLECULE\nref\n2 1\n@<TRIPOS>ATOM\n'
        '1 C1 10.0 20.0 30.0 C.3 1 LIG 0.0\n'
        '2 C2 14.0 26.0 32.0 C.3 1 LIG 0.0\n',
        encoding='utf-8',
    )
    box = compute_autobox_from_file(mol2, padding=4.0)
    assert box == {
        'center_x': 12.0, 'center_y': 23.0, 'center_z': 31.0,
        'size_x': 12.0, 'size_y': 14.0, 'size_z': 10.0,
    }


def test_vina_argv_allowlist_and_path_confinement(tmp_path: Path):
    job_dir = tmp_path / 'job1'
    rec = job_dir / 'inputs' / 'receptor.pdbqt'
    lig = job_dir / 'inputs' / 'ligand.pdbqt'
    out = job_dir / 'output' / 'docked.pdbqt'
    box = {'center_x': -2.5, 'center_y': 15.0, 'center_z': 30.25, 'size_x': 20.0, 'size_y': 20.0, 'size_z': 20.0}
    argv = build_vina_argv(
        '/usr/bin/vina', job_dir, rec, lig, out, box,
        exhaustiveness=8, num_modes=9, seed=42, cpu_threads=4, scoring='vinardo',
    )
    assert argv[0] == '/usr/bin/vina'
    assert '--scoring' in argv and 'vinardo' in argv
    assert '--center_x' in argv and '-2.5' in argv

    # Disallowed flag rejected
    with pytest.raises(CommandError):
        check_vina_argv(['/usr/bin/vina', '--config', str(rec)], '/usr/bin/vina', job_dir)

    # Path escape rejected
    with pytest.raises(CommandError):
        check_vina_argv(['/usr/bin/vina', '--receptor', '/etc/passwd'], '/usr/bin/vina', job_dir)


def test_vina_pdbqt_remarks_and_sdf_property_injection():
    pdbqt = (
        'MODEL 1\nREMARK VINA RESULT:   -8.4      0.000      0.000\nENDMDL\n'
        'MODEL 2\nREMARK VINA RESULT:   -7.9      1.421      2.815\nENDMDL\n'
    )
    scores = parse_vina_pdbqt_remarks(pdbqt)
    assert len(scores) == 2
    assert scores[0]['affinity'] == -8.4
    assert scores[1]['rmsd_lb'] == 1.421

    raw_sdf = 'pose1\nM  END\n$$$$\npose2\nM  END\n$$$$\n'
    enriched = inject_vina_sdf_properties(raw_sdf, scores, engine_id='vina')
    assert '> <minimizedAffinity>\n-8.40000' in enriched
    assert '> <minimizedAffinity>\n-7.90000' in enriched
    assert '> <Vina_RMSD_LB>\n1.421' in enriched
    assert '> <Docking_Engine>\nvina' in enriched
