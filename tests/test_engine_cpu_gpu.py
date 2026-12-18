"""Stage 2 tests: explicit CPU/GPU execution, cuDNN library preservation, no silent fallback."""
import base64
from pathlib import Path
import pytest

from backend.engine.command import build_argv, check_argv
from backend.engine.proc import child_env
from backend.engine.settings import EngineSettings
from backend.engine.spec import SpecError, parse_request


def _b64(text):
    return base64.b64encode(text.encode('utf-8')).decode('ascii')


def _base_payload(**extra):
    payload = {
        'receptor': {'name': 'rec.pdb', 'data_base64': _b64('ATOM      1  CA  ALA A   1       0.000   0.000   0.000\n')},
        'ligand': {'name': 'lig.sdf', 'data_base64': _b64('lig\n\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n')},
        'autobox_ligand': {'name': 'ref.sdf', 'data_base64': _b64('ref\n\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n')},
    }
    payload.update(extra)
    return payload


def test_cpu_mode_spec_and_argv(tmp_path):
    spec = parse_request(_base_payload(device='cpu', cpu_threads=8))
    assert spec.device == 'cpu'
    assert spec.cpu_threads == 8
    assert spec.public()['device'] == 'cpu'
    assert spec.public()['cpu_threads'] == 8

    argv = build_argv(Path('/usr/bin/gnina'), tmp_path, spec)
    assert '--no_gpu' in argv
    assert '--cpu' in argv
    assert argv[argv.index('--cpu') + 1] == '8'
    check_argv(argv, Path('/usr/bin/gnina'), tmp_path)


def test_gpu_default_omits_no_gpu(tmp_path):
    spec = parse_request(_base_payload())
    assert spec.device is None
    argv = build_argv(Path('/usr/bin/gnina'), tmp_path, spec)
    assert '--no_gpu' not in argv
    assert '--cpu' not in argv


def test_invalid_device_and_threads_rejected():
    with pytest.raises(SpecError, match='device'):
        parse_request(_base_payload(device='tpu'))
    with pytest.raises(SpecError, match='cpu_threads'):
        parse_request(_base_payload(device='cpu', cpu_threads=0))
    with pytest.raises(SpecError, match='cpu_threads'):
        parse_request(_base_payload(device='cpu', cpu_threads=True))


def test_child_env_preserves_ld_library_path_in_cpu_mode(tmp_path):
    settings = EngineSettings(
        binary=Path('/usr/bin/gnina'),
        binary_sha256='0' * 64,
        gpu_uuid='GPU-9feb88b8-03e8-0bff-78d2-2a00b27f25ce',
        timeout_seconds=60,
        library_path='/opt/nvidia/cudnn/lib',
        nvidia_smi=Path('/usr/bin/nvidia-smi'),
    )
    gpu_env = child_env(settings, tmp_path, cpu_only=False)
    assert gpu_env['CUDA_VISIBLE_DEVICES'] == settings.gpu_uuid
    assert gpu_env['LD_LIBRARY_PATH'] == '/opt/nvidia/cudnn/lib'

    cpu_env = child_env(settings, tmp_path, cpu_only=True)
    assert cpu_env['CUDA_VISIBLE_DEVICES'] == ''
    assert cpu_env['LD_LIBRARY_PATH'] == '/opt/nvidia/cudnn/lib'
