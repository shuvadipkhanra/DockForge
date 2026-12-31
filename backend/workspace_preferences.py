"""Per-installation local workspace preference; no project content is stored here."""
import hashlib
import json
import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from backend.config import ROOT

WORKSPACE_LOCK = RLock()
CONFIG_ENV = 'GNINA_STUDIO_WORKSPACE_CONFIG'
WORKSPACE_ENV = 'GNINA_STUDIO_WORKSPACE'
USER_DATA_ENV = 'DOCKFORGE_USER_DATA_DIR'
AUTH_DIR_ENV = 'DOCKFORGE_AUTH_DIR'
PINNED_AUTH_ENV = 'DOCKFORGE_PINNED_AUTH_ROOT'


def default_user_data_dir() -> Path:
    """Stable per-user DockForge data root outside the application directory."""
    override = (os.environ.get(USER_DATA_ENV) or '').strip()
    if override:
        return Path(override).expanduser().absolute()
    if os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA') or (Path.home() / 'AppData' / 'Local'))
        return (base / 'DockForge').expanduser().absolute()
    xdg_raw = (os.environ.get('XDG_DATA_HOME') or '').strip()
    xdg_path = Path(xdg_raw).expanduser() if xdg_raw else None
    base = xdg_path if (xdg_path is not None and xdg_path.is_absolute()) else (Path.home() / '.local' / 'share')
    return (base / 'dockforge').absolute()


def default_workspace_dir() -> Path:
    """Default persistent project workspace under DockForge user data."""
    return default_user_data_dir() / 'workspace'


def config_path():
    override = os.environ.get(CONFIG_ENV)
    if override:
        path = Path(override).expanduser()
    else:
        base = Path(os.environ.get('XDG_CONFIG_HOME') or (Path.home() / '.config'))
        identity = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:24]
        path = base / 'gnina-studio' / identity / 'workspace.json'
    if not path.is_absolute() or '..' in path.parts:
        raise OSError('Workspace configuration must use an absolute path')
    return path


def _check_path(path):
    for directory in reversed(path.parents):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(info.st_mode):
            raise OSError('Unsafe workspace configuration directory')
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise OSError('Unsafe workspace configuration file')
    return True


def read_selection():
    path = config_path()
    if not _check_path(path):
        return None
    with path.open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError('Workspace configuration exceeds size limit')
    record = json.loads(raw)
    if (not isinstance(record, dict) or set(record) != {'schema_version', 'location'}
            or type(record['schema_version']) is not int or record['schema_version'] != 1
            or not isinstance(record['location'], str)):
        raise ValueError('Invalid workspace configuration')
    target = Path(record['location'])
    if not target.is_absolute() or '..' in target.parts or '\x00' in str(target):
        raise ValueError('Invalid configured workspace path')
    return target


@contextmanager
def staged_selection(target):
    """Write and fsync a private candidate before publishing it with atomic replace."""
    path = config_path()
    _check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _check_path(path)
    fd, temporary = tempfile.mkstemp(prefix='.workspace-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(json.dumps({'schema_version': 1, 'location': str(target)},
                                    ensure_ascii=True).encode('utf-8') + b'\n')
            stream.flush()
            os.fsync(stream.fileno())
        def publish():
            _check_path(path)
            os.replace(temporary, path)
        yield publish
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def clear_selection() -> bool:
    """Remove the saved custom workspace preference so DockForge uses default user-data storage."""
    path = config_path()
    if not _check_path(path):
        return False
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False
