"""Hardware auto-detection and safe sequential execution profiles for DockForge."""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path
import shutil
import subprocess

from backend.core.compute_scheduler import build_compute_plan
from backend.engine.proc import SAFE_PATH

GPU_QUERY = ('--query-gpu=index,uuid,name,driver_version,memory.total', '--format=csv,noheader,nounits')
MAX_GPU_OUTPUT = 64 * 1024


def _read_meminfo_mib() -> tuple[int | None, int | None]:
    """Return (total_mib, available_mib) from /proc/meminfo on Linux, else (None, None)."""
    meminfo = Path('/proc/meminfo')
    if not meminfo.is_file():
        return None, None
    total_kb = None
    avail_kb = None
    try:
        for line in meminfo.read_text(encoding='utf-8', errors='replace').splitlines():
            if line.startswith('MemTotal:'):
                total_kb = int(line.split()[1])
            elif line.startswith('MemAvailable:'):
                avail_kb = int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None, None
    return (
        total_kb // 1024 if total_kb is not None else None,
        avail_kb // 1024 if avail_kb is not None else None,
    )


def _probe_gpus(nvidia_smi: str | Path | None = None, timeout: int = 5) -> list[dict]:
    """Query local NVIDIA GPUs safely without raising when unavailable."""
    exe = str(nvidia_smi) if nvidia_smi else shutil.which('nvidia-smi')
    if not exe:
        return []
    try:
        done = subprocess.run(
            [exe, *GPU_QUERY],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            check=False,
            shell=False,
            env={'PATH': SAFE_PATH, 'LANG': 'C'},
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if done.returncode != 0 or len(done.stdout) > MAX_GPU_OUTPUT:
        return []
    text = done.stdout.decode('utf-8', errors='replace')
    gpus: list[dict] = []
    for row in csv.reader(io.StringIO(text), skipinitialspace=True):
        if len(row) != 5:
            continue
        index, uuid, name, driver, mem = (item.strip() for item in row)
        try:
            mem_mib = int(float(mem))
        except ValueError:
            mem_mib = 0
        gpus.append({
            'index': index,
            'uuid': uuid,
            'name': name,
            'driver_version': driver,
            'memory_total_mib': mem_mib,
        })
    return gpus


def _parse_pos_int(raw: str | None, lo: int, hi: int) -> int | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        val = int(str(raw).strip())
    except ValueError:
        return None
    return max(lo, min(hi, val))


def compute_hardware_profile(
    logical_cpus: int,
    ram_total_mib: int | None,
    ram_available_mib: int | None,
    gpus: list[dict],
    environ: dict[str, str] | None = None,
) -> dict:
    """Compute safe, deterministic docking resource limits from detected hardware."""
    env = os.environ if environ is None else environ
    cpus = max(1, int(logical_cpus or 1))
    max_vram = max((int(g.get('memory_total_mib') or 0) for g in gpus), default=0)
    gpu_available = len(gpus) > 0

    if not gpu_available:
        tier = 'cpu_only'
        gnina_cpu = max(1, min(6, cpus // 2 or 1))
        vina_cpu = max(1, min(8, cpus // 2 or 1))
    elif (
        (ram_total_mib is not None and ram_total_mib < 24576)
        or max_vram <= 6144
        or cpus <= 16
    ):
        tier = 'laptop_safe'
        gnina_cpu = max(2, min(6, cpus // 2))
        vina_cpu = max(2, min(6, cpus // 2))
    else:
        tier = 'workstation'
        gnina_cpu = max(4, min(16, cpus - 4))
        vina_cpu = max(4, min(24, cpus - 4))

    gnina_override = _parse_pos_int(env.get('DOCKFORGE_GNINA_CPU'), 1, 64)
    vina_override = _parse_pos_int(env.get('DOCKFORGE_VINA_CPU'), 1, 64)
    if gnina_override is not None:
        gnina_cpu = gnina_override
    if vina_override is not None:
        vina_cpu = vina_override

    return {
        'tier': tier,
        'sequential_engines': True,
        'max_concurrent_jobs': 1,
        'cpu_logical': cpus,
        'ram_total_mib': ram_total_mib,
        'ram_available_mib': ram_available_mib,
        'gpu_available': gpu_available,
        'gpus': gpus,
        'compute_plan': build_compute_plan(range(cpus)).to_dict(),
        'recommended': {
            'gnina_cpu': gnina_cpu,
            'vina_cpu': vina_cpu,
            'gnina_cnn_scoring': 'rescore',
            'prefer_gpu': gpu_available,
        },
    }


def detect_hardware_profile(nvidia_smi: str | Path | None = None, environ: dict[str, str] | None = None) -> dict:
    """Probe the local host and return its DockForge hardware profile."""
    cpus = os.cpu_count() or 1
    ram_total, ram_avail = _read_meminfo_mib()
    gpus = _probe_gpus(nvidia_smi=nvidia_smi)
    return compute_hardware_profile(cpus, ram_total, ram_avail, gpus, environ=environ)
