"""GPU precheck through one fixed nvidia-smi query. No GPU, no run (decision D4)."""
import csv
import io
import subprocess

from backend.engine.proc import SAFE_PATH

QUERY = ('--query-gpu=index,uuid,name,driver_version,memory.total', '--format=csv,noheader,nounits')
MAX_OUTPUT = 64 * 1024


class GpuUnavailableError(Exception):
    pass


def find_gpu(settings, timeout=10):
    """Return identity of the configured GPU or raise GpuUnavailableError."""
    try:
        done = subprocess.run([str(settings.nvidia_smi), *QUERY], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=timeout, check=False, shell=False,
                              env={'PATH': SAFE_PATH, 'LANG': 'C'})
    except (OSError, subprocess.SubprocessError):
        raise GpuUnavailableError('nvidia-smi could not be run') from None
    if done.returncode != 0 or len(done.stdout) > MAX_OUTPUT:
        raise GpuUnavailableError('nvidia-smi query failed')
    text = done.stdout.decode('utf-8', errors='replace')
    for row in csv.reader(io.StringIO(text), skipinitialspace=True):
        if len(row) != 5:
            continue
        index, uuid, name, driver, memory = (item.strip() for item in row)
        if uuid == settings.gpu_uuid:
            return {'index': index, 'uuid': uuid, 'name': name, 'driver_version': driver,
                    'memory_total_mib': memory}
    raise GpuUnavailableError('Configured GPU not present')
