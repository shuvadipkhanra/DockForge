import base64
import json
from pathlib import Path
import pytest

from backend.engine.spec import SpecError, parse_request
from backend.engine.redock_provenance import build_fair_provenance_manifest
from backend.engine.store import _diagnose_gnina_stderr


def _b64(text: str) -> str:
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def _minimal_payload(**extra):
    base = {
        'receptor': {'name': '6TFV_apo.pdb', 'data_base64': _b64('ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00 20.00           C\nEND\n')},
        'ligand': {'name': '6TFV_N7Q_ref.pdb', 'data_base64': _b64('HETATM    1  C1  N7Q A1101       1.000   1.000   1.000  1.00 20.00           C\nEND\n')},
        'autobox_ligand': {'name': '6TFV_N7Q_ref.pdb', 'data_base64': _b64('HETATM    1  C1  N7Q A1101       1.000   1.000   1.000  1.00 20.00           C\nEND\n')},
    }
    base.update(extra)
    return base


def test_parse_request_accepts_prep_audit_and_pdb_ligand():
    audit = {
        'source': 'strucora',
        'pdb_id': '6TFV',
        'kept_chains': ['A', 'B'],
        'covalent_links': 2,
    }
    spec = parse_request(_minimal_payload(prep_audit=audit, device='cpu', cpu_threads=4, cnn='dense'))
    pub = spec.public()
    assert pub['prep_audit'] == audit
    assert pub['device'] == 'cpu'
    assert pub['cpu_threads'] == 4
    assert pub['cnn'] == 'dense'


def test_parse_request_rejects_invalid_or_oversized_prep_audit():
    with pytest.raises(SpecError):
        parse_request(_minimal_payload(prep_audit='not-a-dict'))
    with pytest.raises(SpecError):
        parse_request(_minimal_payload(prep_audit={'blob': 'x' * 70000}))


def test_provenance_manifest_embeds_prep_audit_and_gnina_params():
    audit = {'source': 'strucora', 'pdb_id': '6TFV', 'kept_chains': ['A']}
    record = {
        'id': '11111111-1111-1111-1111-111111111111',
        'status': 'succeeded',
        'spec': {
            'engine': 'gnina',
            'run_mode': 'dock',
            'exhaustiveness': 8,
            'num_modes': 9,
            'cnn_scoring': 'rescore',
            'cnn': 'dense',
            'pose_sort_order': 'CNNscore',
            'cpu_threads': 6,
            'device': 'cpu',
            'box': {'center_x': 1.0, 'center_y': 2.0, 'center_z': 3.0, 'size_x': 20.0, 'size_y': 20.0, 'size_z': 20.0},
            'prep_audit': audit,
        },
        'inputs': {'receptor': {'sha256': 'abc123'}},
        'output': {'name': 'docked.sdf.gz', 'sha256': 'def456'},
    }
    manifest = build_fair_provenance_manifest(record)
    assert manifest['preparation_audit'] == audit
    assert manifest['parameters']['cpu'] == 6
    assert manifest['parameters']['no_gpu'] is True
    assert manifest['parameters']['cnn'] == 'dense'
    assert manifest['parameters']['pose_sort_order'] == 'CNNscore'
    assert manifest['parameters']['box']['center_x'] == 1.0
    assert manifest['parameters']['box']['size_z'] == 20.0


def test_diagnose_gnina_stderr_detects_cuda_oom_and_cuda_error(tmp_path: Path):
    logs = tmp_path / 'logs'
    logs.mkdir()
    (logs / 'stderr.log').write_text('CUDA error: out of memory (cudaErrorMemoryAllocation)\n', encoding='utf-8')
    diag = _diagnose_gnina_stderr(tmp_path)
    assert diag is not None
    assert diag['code'] == 'cuda_oom'
    assert '--no_gpu' in diag['hint']

    (logs / 'stderr.log').write_text('CUDNN_STATUS_INTERNAL_ERROR on device 0\n', encoding='utf-8')
    diag2 = _diagnose_gnina_stderr(tmp_path)
    assert diag2 is not None
    assert diag2['code'] == 'cuda_error'
