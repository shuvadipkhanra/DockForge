"""Shared helpers for engine tests: fake GNINA, fake nvidia-smi, request builders."""
import base64
import hashlib
from pathlib import Path
import os
import shutil
import stat

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'fake_gnina.py'
GPU_UUID = 'GPU-12345678-1234-1234-1234-123456789abc'
OTHER_UUID = 'GPU-87654321-4321-4321-4321-cba987654321'


def write_executable(path, text):
    Path(path).write_text(text)
    os.chmod(path, 0o755)


def nvidia_smi(directory, uuid=GPU_UUID):
    path = Path(directory) / 'nvidia-smi'
    write_executable(path, f'#!/bin/sh\necho "0, {uuid}, NVIDIA Test GPU, 999.99, 24564"\n')
    return path


def make_environment(directory, timeout='60'):
    """Create a fake binary and fake nvidia-smi; return the environment mapping that enables the engine."""
    directory = Path(directory)
    binary = directory / 'fake-gnina'
    shutil.copyfile(FIXTURE, binary)
    os.chmod(binary, 0o755)
    smi = nvidia_smi(directory)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    return {'GNINA_STUDIO_ENGINE_ENABLED': '1', 'GNINA_STUDIO_GNINA_PATH': str(binary),
            'GNINA_STUDIO_GNINA_SHA256': digest, 'GNINA_STUDIO_GPU_UUID': GPU_UUID,
            'GNINA_STUDIO_ENGINE_TIMEOUT_SECONDS': timeout, 'GNINA_STUDIO_NVIDIA_SMI': str(smi)}


def b64(data):
    return base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode()


def request_body(mode='ok', **extra):
    body = {
        'receptor': {'name': 'rec.pdb', 'data_base64': b64('ATOM      1  N   ALA A   1\nEND\n')},
        'ligand': {'name': 'lig.sdf', 'data_base64': b64(mode + '\nfake ligand\n$$$$\n')},
        'autobox_ligand': {'name': 'box.sdf', 'data_base64': b64('box\nfake\n$$$$\n')},
    }
    body.update(extra)
    return body


def alive(pid):
    """True if the process exists and is not a zombie."""
    try:
        text = Path(f'/proc/{int(pid)}/stat').read_text()
    except OSError:
        return False
    return text.rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
