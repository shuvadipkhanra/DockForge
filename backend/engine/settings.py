"""Owner configuration for the execution core. Default: disabled (decision D9)."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil

ENV_ENABLED = 'GNINA_STUDIO_ENGINE_ENABLED'
ENV_BINARY = 'GNINA_STUDIO_GNINA_PATH'
ENV_SHA256 = 'GNINA_STUDIO_GNINA_SHA256'
ENV_GPU = 'GNINA_STUDIO_GPU_UUID'
ENV_TIMEOUT = 'GNINA_STUDIO_ENGINE_TIMEOUT_SECONDS'
ENV_LIBRARY_PATH = 'GNINA_STUDIO_ENGINE_LIBRARY_PATH'
ENV_NVIDIA_SMI = 'GNINA_STUDIO_NVIDIA_SMI'

DISABLED_MESSAGE = 'Scientific execution is disabled; owner configuration required'
SHA256_RE = re.compile(r'^[0-9a-f]{64}$')
GPU_UUID_RE = re.compile(r'^GPU-[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')
DEFAULT_TIMEOUT = 3600
TIMEOUT_RANGE = (1, 7 * 24 * 3600)


class EngineConfigError(Exception):
    """Enabled but misconfigured. Messages are fixed strings; never echo values."""


@dataclass(frozen=True)
class EngineSettings:
    binary: Path
    binary_sha256: str
    gpu_uuid: str
    timeout_seconds: int
    library_path: str
    nvidia_smi: Path


def load_settings(environ=None):
    """Return EngineSettings, or None when disabled. Raise EngineConfigError if enabled but invalid."""
    env = os.environ if environ is None else environ
    if env.get(ENV_ENABLED) != '1':
        return None
    raw = env.get(ENV_BINARY, '')
    if not raw or not os.path.isabs(raw):
        raise EngineConfigError('GNINA binary path must be an absolute path')
    try:
        binary = Path(raw).resolve(strict=True)
    except (OSError, RuntimeError):
        raise EngineConfigError('GNINA binary not found') from None
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise EngineConfigError('GNINA binary is not an executable file')
    digest = env.get(ENV_SHA256, '').strip().lower()
    if not SHA256_RE.match(digest):
        raise EngineConfigError('GNINA binary SHA-256 must be 64 hexadecimal characters')
    gpu = env.get(ENV_GPU, '').strip()
    if not GPU_UUID_RE.match(gpu):
        raise EngineConfigError('GPU must be identified by its UUID (GPU-xxxxxxxx-...)')
    timeout_raw = env.get(ENV_TIMEOUT, str(DEFAULT_TIMEOUT)).strip()
    try:
        timeout = int(timeout_raw)
    except ValueError:
        raise EngineConfigError('Timeout must be a whole number of seconds') from None
    if not TIMEOUT_RANGE[0] <= timeout <= TIMEOUT_RANGE[1]:
        raise EngineConfigError('Timeout out of range')
    libs = env.get(ENV_LIBRARY_PATH, '').strip()
    for part in filter(None, libs.split(':')):
        if not os.path.isabs(part) or not os.path.isdir(part):
            raise EngineConfigError('Library path entries must be existing absolute directories')
    smi_raw = env.get(ENV_NVIDIA_SMI, '').strip() or shutil.which('nvidia-smi') or ''
    if not smi_raw or not os.path.isabs(smi_raw):
        raise EngineConfigError('nvidia-smi not found')
    try:
        smi = Path(smi_raw).resolve(strict=True)
    except (OSError, RuntimeError):
        raise EngineConfigError('nvidia-smi not found') from None
    if not smi.is_file() or not os.access(smi, os.X_OK):
        raise EngineConfigError('nvidia-smi is not an executable file')
    return EngineSettings(binary, digest, gpu, timeout, libs, smi)


def engine_ready(environ=None):
    """True only when enabled and the configuration validates (used by /health)."""
    try:
        return load_settings(environ) is not None
    except EngineConfigError:
        return False
