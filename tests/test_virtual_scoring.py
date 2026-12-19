import base64
from pathlib import Path
import pytest

from backend.engine.command import build_argv, check_argv
from backend.engine.spec import SpecError, parse_request
from backend.engine.vina import build_vina_argv, check_vina_argv, parse_vina_stdout_affinity


def _b64(text: str) -> str:
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def _base_req(**extra):
    req = {
        'receptor': {'name': 'rec.pdb', 'data_base64': _b64('ATOM      1  CA  ALA A   1       0.000   0.000   0.000\n')},
        'ligand': {'name': 'lig.sdf', 'data_base64': _b64('lig\n\n\n  0  0  0  0  0  0            999 V2000\nM  END\n$$$$\n')},
        'box': {'center_x': 0, 'center_y': 0, 'center_z': 0, 'size_x': 20, 'size_y': 20, 'size_z': 20},
    }
    req.update(extra)
    return req


def test_parse_request_run_mode_valid_and_invalid():
    for mode in ('dock', 'minimize', 'score_only'):
        spec = parse_request(_base_req(run_mode=mode))
        assert spec.run_mode == mode
        assert spec.public()['run_mode'] == mode

    default_spec = parse_request(_base_req())
    assert default_spec.run_mode is None
    assert 'run_mode' not in default_spec.public()

    with pytest.raises(SpecError):
        parse_request(_base_req(run_mode='invalid_mode'))


def test_gnina_build_argv_virtual_scoring(tmp_path):
    for mode, expected_flag in (('minimize', '--minimize'), ('score_only', '--score_only')):
        spec = parse_request(_base_req(run_mode=mode))
        argv = build_argv('/usr/bin/gnina', tmp_path, spec)
        assert expected_flag in argv
        check_argv(argv, '/usr/bin/gnina', tmp_path)

    dock_spec = parse_request(_base_req(run_mode='dock'))
    dock_argv = build_argv('/usr/bin/gnina', tmp_path, dock_spec)
    assert '--minimize' not in dock_argv and '--score_only' not in dock_argv


def test_vina_build_argv_virtual_scoring(tmp_path):
    rec = tmp_path / 'work' / 'rec.pdbqt'
    lig = tmp_path / 'work' / 'lig.pdbqt'
    out = tmp_path / 'work' / 'docked.pdbqt'
    box = {'center_x': 0, 'center_y': 0, 'center_z': 0, 'size_x': 20, 'size_y': 20, 'size_z': 20}

    min_argv = build_vina_argv('/usr/bin/vina', tmp_path, rec, lig, out, box, run_mode='minimize')
    assert '--local_only' in min_argv and '--out' in min_argv
    check_vina_argv(min_argv, '/usr/bin/vina', tmp_path)

    score_argv = build_vina_argv('/usr/bin/vina', tmp_path, rec, lig, out, box, run_mode='score_only')
    assert '--score_only' in score_argv and '--out' not in score_argv
    check_vina_argv(score_argv, '/usr/bin/vina', tmp_path)


def test_parse_vina_stdout_affinity():
    vina12_out = "Estimated Free Energy of Binding   : -7.482 (kcal/mol)\n"
    vina11_out = "Affinity: -6.250 (kcal/mol)\n"
    assert parse_vina_stdout_affinity(vina12_out) == pytest.approx(-7.482)
    assert parse_vina_stdout_affinity(vina11_out) == pytest.approx(-6.250)
    assert parse_vina_stdout_affinity("no score here") is None
