"""Tests for expanded GNINA input formats, manual box, search/flex parameters, and SMILES 3D prep."""
import pytest

import engine_helpers as h
from backend.engine import command
from backend.engine.spec import SpecError, parse_request


def test_manual_box_with_negative_coordinates_and_search_flags():
    body = {
        'receptor': {'name': 'rec.cif', 'data_base64': h.b64('data_test\n')},
        'ligand': {'name': 'lig.mol2', 'data_base64': h.b64('@<TRIPOS>MOLECULE\nlig\n')},
        'box': {
            'center_x': -12.5, 'center_y': 4.25, 'center_z': -0.75,
            'size_x': 20, 'size_y': 22.5, 'size_z': 18,
        },
        'num_modes': 12,
        'exhaustiveness': 16,
        'scoring': 'vinardo',
        'cnn_scoring': 'rescore',
        'cnn': 'default1.0',
        'pose_sort_order': 'CNNaffinity',
        'seed': 42,
        'flexres': 'A:123,A:124',
        'flex_max': 6,
    }
    spec = parse_request(body)
    argv = command.build_argv('/opt/gnina/gnina', '/ws/engine-jobs/job1', spec)
    assert '--center_x' in argv and argv[argv.index('--center_x') + 1] == '-12.5'
    assert '--center_z' in argv and argv[argv.index('--center_z') + 1] == '-0.75'
    assert '--size_y' in argv and argv[argv.index('--size_y') + 1] == '22.5'
    assert '--num_modes' in argv and argv[argv.index('--num_modes') + 1] == '12'
    assert '--scoring' in argv and argv[argv.index('--scoring') + 1] == 'vinardo'
    assert '--cnn_scoring' in argv and argv[argv.index('--cnn_scoring') + 1] == 'rescore'
    assert '--cnn' in argv and argv[argv.index('--cnn') + 1] == 'default1.0'
    assert '--pose_sort_order' in argv and argv[argv.index('--pose_sort_order') + 1] == 'CNNaffinity'
    assert '--seed' in argv and argv[argv.index('--seed') + 1] == '42'
    assert '--flexres' in argv and argv[argv.index('--flexres') + 1] == 'A:123,A:124'
    assert '--flex_max' in argv and argv[argv.index('--flex_max') + 1] == '6'
    assert '--autobox_ligand' not in argv


def test_flexdist_requires_autobox_ligand_and_binds_flexdist_ligand():
    body = h.request_body(flexdist=3.5)
    spec = parse_request(body)
    argv = command.build_argv('/opt/gnina/gnina', '/ws/engine-jobs/job1', spec)
    assert argv[argv.index('--flexdist') + 1] == '3.5'
    assert argv[argv.index('--flexdist_ligand') + 1].endswith('/inputs/autobox.sdf')

    no_autobox = {
        'receptor': {'name': 'rec.pdb', 'data_base64': h.b64('ATOM 1\n')},
        'ligand': {'name': 'lig.sdf', 'data_base64': h.b64('lig\n$$$$\n')},
        'box': {'center_x': 0, 'center_y': 0, 'center_z': 0, 'size_x': 20, 'size_y': 20, 'size_z': 20},
        'flexdist': 3.5,
    }
    with pytest.raises(SpecError):
        parse_request(no_autobox)


def test_smiles_records_preparation_or_clean_error():
    body = {
        'receptor': {'name': 'rec.pdbqt', 'data_base64': h.b64('ATOM 1\n')},
        'smiles_records': [{'name': 'ethanol', 'smiles': 'CCO'}],
        'autobox_ligand': {'name': 'ref.pdbqt', 'data_base64': h.b64('ATOM 2\n')},
    }
    try:
        import rdkit  # noqa: F401
        has_rdkit = True
    except ImportError:
        has_rdkit = False

    if has_rdkit:
        spec = parse_request(body)
        assert spec.files['ligand'].stored_name == 'ligand.sdf'
        assert b'ethanol' in spec.files['ligand'].data
        assert b'$$$$' in spec.files['ligand'].data
    else:
        with pytest.raises(SpecError, match='RDKit is required'):
            parse_request(body)


def test_unsafe_coordinate_and_flexres_rejected():
    with pytest.raises(command.CommandError):
        command.check_argv(
            ['/opt/gnina/gnina', '--center_x', '--evil', '-o', '/ws/engine-jobs/j/output/docked.sdf.gz'],
            '/opt/gnina/gnina',
            '/ws/engine-jobs/j',
        )
    bad_flex = h.request_body(flexres='A:123;rm -rf /')
    with pytest.raises(SpecError):
        parse_request(bad_flex)
