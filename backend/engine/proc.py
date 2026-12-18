"""Process helpers (Linux only, decision D2): clean environment, group signals, identity."""
import os
from pathlib import Path
import signal

SAFE_PATH = '/usr/local/bin:/usr/bin:/bin'


def child_env(settings, work_dir, cpu_only=False):
    env = {'PATH': SAFE_PATH, 'HOME': str(work_dir), 'LANG': 'C.UTF-8',
           'CUDA_VISIBLE_DEVICES': '' if cpu_only else settings.gpu_uuid}
    if settings.library_path:
        env['LD_LIBRARY_PATH'] = settings.library_path
    return env


def start_ticks(pid):
    """Process start time (clock ticks since boot) from /proc, or None if absent."""
    try:
        text = Path(f'/proc/{int(pid)}/stat').read_text(errors='replace')
        return int(text.rsplit(')', 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def process_alive(pid, ticks):
    """True if pid exists with the recorded start time and is not a zombie."""
    try:
        text = Path(f'/proc/{int(pid)}/stat').read_text(errors='replace')
        rest = text.rsplit(')', 1)[1].split()
        return int(rest[19]) == ticks and rest[0] not in ('Z', 'X')
    except (OSError, ValueError, IndexError):
        return False


def cmdline_has(pid, path):
    try:
        raw = Path(f'/proc/{int(pid)}/cmdline').read_bytes()
    except (OSError, ValueError):
        return False
    return str(path).encode() in raw.split(b'\x00')


def signal_group(pgid, sig):
    """Signal a whole process group; False if it no longer exists."""
    if not isinstance(pgid, int) or pgid <= 1:
        return False
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        return False
    except PermissionError:
        return False
    return True


TERM = signal.SIGTERM
KILL = signal.SIGKILL
