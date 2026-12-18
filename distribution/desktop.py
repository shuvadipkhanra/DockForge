"""Linux user-level packaging helper; no scientific operations or package installs."""
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.request

APP = Path(__file__).resolve().parents[1]
URL = 'http://127.0.0.1:8505/'
EXPECTED = dict(status='healthy', application='GNINA Studio', version='1.2.1.dev0',
                mode='review', engine_execution=False)


def plain_path(value):
    # Conservative desktop Exec quoting: spaces and conventional path punctuation
    # are supported; reject expansion characters, control characters and traversal.
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts or not re.fullmatch(r'/[A-Za-z0-9_./ ()-]*', str(path)):
        raise RuntimeError('Choose a conventional absolute path (spaces are supported).')
    return path


def directory(path, *, create=False):
    path = plain_path(path)
    for part in reversed((path, *path.parents)):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if not create:
                raise RuntimeError('Configured directory is missing.') from None
            part.mkdir(mode=0o700)
            info = part.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise RuntimeError('Unsafe directory or filesystem link.')
    return path


def workspace_path(value, *, create=False):
    path = plain_path(value)
    if path == APP or path.is_relative_to(APP) or APP.is_relative_to(path):
        raise RuntimeError('Workspace must be outside, and separate from, the application directory.')
    path = directory(path, create=create)
    if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
        raise RuntimeError('Workspace is inaccessible or not writable.')
    return path


def install(args):
    if len(args) > 1:
        raise RuntimeError('Usage: bash distribution/install-desktop.sh [ABSOLUTE_WORKSPACE]')
    if os.environ.get('CONDA_DEFAULT_ENV') != 'gnina-studio':
        raise RuntimeError('Activate gnina-studio before installing the shortcut.')
    prefix = plain_path(os.environ['CONDA_PREFIX'])
    launcher = plain_path(APP / 'distribution/launch-review.sh')
    icon = plain_path(APP / 'frontend/favicon.svg')
    if not shutil.which('xdg-open'):
        raise RuntimeError('xdg-open unavailable; no dependencies have been installed.')
    data = plain_path(os.environ.get('XDG_DATA_HOME') or str(Path.home()/'.local/share'))
    shortcut = data / 'applications/gnina-studio-review.desktop'
    if shortcut.exists() or shortcut.is_symlink():
        raise RuntimeError('Desktop shortcut already exists; no replacement made.')
    workspace = plain_path(args[0]) if args else data / 'gnina-studio/workspace'
    if not args and workspace.exists() and any(workspace.iterdir()):
        raise RuntimeError('Default workspace already contains files. Explicitly select it or choose a separate directory.')
    workspace = workspace_path(workspace, create=True)
    directory(shortcut.parent, create=True)
    text = ('[Desktop Entry]\nType=Application\nName=GNINA Studio 1.2.1.dev0 (Review)\n'
            'Comment=Start the local review and visualization application\n'
            f'Exec=/bin/bash "{launcher}" "{prefix}" "{workspace}"\nIcon={icon}\n'
            'Terminal=true\nCategories=Education;Science;\nStartupNotify=false\n')
    # Exclusive creation; never overwrite an existing shortcut or its target.
    fd = os.open(shortcut, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as file:
        file.write(text)
    print(f'Installed shortcut: {shortcut}\nWorkspace: {workspace}\nNo existing project data copied or replaced.')
    return 0


def launch(value):
    missing = [name for name in ('fastapi', 'uvicorn', 'pydantic') if importlib.util.find_spec(name) is None]
    if missing:
        raise RuntimeError('Required review dependencies unavailable: ' + ', '.join(missing) + '. Check the existing gnina-studio environment.')
    workspace = workspace_path(value)
    stopped = False

    def request_stop(signum, frame):
        nonlocal stopped
        stopped = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, request_stop)
    # Stable per-user review-launch lock; not part of the project workspace.
    lock_path = Path('/tmp') / f'gnina-studio-review-{os.getuid()}.lock'
    fd = os.open(lock_path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'rb') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise RuntimeError('Unsafe launcher lock; stop and inspect the local launcher state.')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('GNINA Studio launcher is already running.') from None
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(('127.0.0.1', 8505))
            except OSError:
                raise RuntimeError('Port 8505 is in use. Stop the existing service from its own terminal.') from None
        if stopped:
            return 0
        env = dict(os.environ, GNINA_STUDIO_WORKSPACE=str(workspace))
        env.pop('GNINA_STUDIO_ENGINE_ENABLED', None)
        print(f'Workspace: {workspace}\nSave wanted edits, then press Ctrl+C in this terminal to stop.', flush=True)
        server = subprocess.Popen(['/bin/bash', 'scripts/start.sh'], cwd=APP, env=env, start_new_session=True)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 30
            ready = False
            while not stopped and time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError('Review server exited during startup.')
                try:
                    with opener.open(URL + 'api/v1/health', timeout=1) as response:
                        health = json.loads(response.read(4096))
                except (OSError, ValueError):
                    time.sleep(.15)
                    continue
                if health != EXPECTED:
                    raise RuntimeError('Unexpected review health response; browser not opened.')
                ready = True
                break
            if stopped:
                return 0
            if not ready or server.poll() is not None:
                raise RuntimeError('Review server did not become ready; browser not opened.')
            print(f'Review application ready: {URL}', flush=True)
            browser = None
            try:
                browser = subprocess.Popen(['xdg-open', URL], start_new_session=True)
            except OSError:
                print(f'Browser opener unavailable; open {URL} manually.', flush=True)
            while not stopped:
                if server.poll() is not None:
                    raise RuntimeError('Review server stopped unexpectedly.')
                if browser is not None and browser.poll() is not None:
                    if browser.returncode:
                        print(f'Browser opener failed; open {URL} manually.', flush=True)
                    browser = None
                time.sleep(.2)
            return 0
        finally:
            if server.poll() is None:
                print('Stopping the review server gracefully…', flush=True)
                server.send_signal(signal.SIGINT)
                server.wait()
            print('Review server stopped.', flush=True)


def main():
    args = sys.argv[1:]
    if args[:1] == ['--launch']:
        if len(args) != 2:
            raise RuntimeError('Workspace argument required.')
        return launch(args[1])
    return install(args)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError) as exc:
        print(f'GNINA Studio launcher: {exc}', file=sys.stderr, flush=True)
        if sys.stdin.isatty():
            try:
                input('Press Enter to close…')
            except (EOFError, KeyboardInterrupt):
                pass
        sys.exit(1)
