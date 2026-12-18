"""Local workspace diagnostics and user-controlled workspace switching."""
import os
import tempfile
import logging
from contextlib import contextmanager
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from .projects import db_path, check_workspace, check_database_files, write_guard
from backend.engine.store import EngineStoreError

from backend.config import ROOT
from backend.workspace_preferences import (WORKSPACE_LOCK, WORKSPACE_ENV,
                                           read_selection, staged_selection)

LOGGER = logging.getLogger(__name__)

router = APIRouter(tags=['Workspace'])


class WorkspaceSwitchPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    expected_location: str | None = None


def _workspace_status(path):
    try:
        directory = path.parent
        check_workspace(directory, allow_missing=True)
        check_database_files(path)
        parent = directory
        while not parent.exists():
            parent = parent.parent
        if not os.access(parent, os.R_OK | os.W_OK | os.X_OK):
            raise OSError('Workspace inaccessible')
        if path.exists() and not os.access(path, os.R_OK | os.W_OK):
            raise OSError('Project database inaccessible')
        for suffix in ('-journal', '-wal', '-shm'):
            sidecar = path.with_name(path.name + suffix)
            if sidecar.exists() and not os.access(sidecar, os.R_OK | os.W_OK):
                raise OSError('Project sidecar inaccessible')
        temporary_roots = [Path('/tmp'), Path('/var/tmp'), Path('/dev/shm')]
        if os.environ.get('TMPDIR'):
            temporary_roots.append(Path(os.environ['TMPDIR']).absolute())
        temporary = any(directory.is_relative_to(root) for root in temporary_roots)
        return {'location': str(directory),
                'storage_class': 'temporary-location' if temporary else 'persistent-designated',
                'state': 'accessible' if directory.exists() else 'creatable'}
    except (OSError, ValueError):
        raise HTTPException(503, 'Workspace unavailable; check configured directory and permissions') from None


def _check_writable_directory(target):
    # Actual create/remove probe; never open or migrate an existing project database.
    fd, name = tempfile.mkstemp(prefix='.studio-write-check-', dir=target)
    try:
        os.close(fd)
    finally:
        os.unlink(name)


def _restore_environment(previous):
    if previous is None:
        os.environ.pop(WORKSPACE_ENV, None)
    else:
        os.environ[WORKSPACE_ENV] = previous


@contextmanager
def workspace_preference_lifespan():
    """Restore the selected directory before other application components start."""
    previous = os.environ.get(WORKSPACE_ENV)
    try:
        selected = read_selection()
        if selected is not None:
            # Do not silently recreate a disappeared selection or use a different workspace.
            if selected.is_relative_to(ROOT):
                raise OSError("Saved workspace is inside application directory")
            check_workspace(selected)
            _workspace_status(selected / 'projects.sqlite3')
            _check_writable_directory(selected)
            os.environ[WORKSPACE_ENV] = str(selected)
    except (OSError, ValueError, RuntimeError, HTTPException):
        raise RuntimeError('Saved workspace unavailable or configuration invalid. Restore the selected directory or explicitly move the workspace preference file aside before restarting.') from None
    try:
        yield
    finally:
        _restore_environment(previous)


@router.get('/workspace')
def workspace_status():
    with WORKSPACE_LOCK:
        status = _workspace_status(db_path().absolute())
        try:
            selected = read_selection()
        except (OSError, ValueError):
            raise HTTPException(503, 'Workspace configuration unavailable or invalid') from None
        if selected is not None:
            if selected != db_path().absolute().parent or status['state'] != 'accessible':
                raise HTTPException(503, 'Saved workspace unavailable; restart or restore the selected directory')
            status['configuration_persisted'] = True
        return status


@router.post('/workspace')
def switch_workspace(payload: WorkspaceSwitchPayload, request: Request):
    write_guard(request)
    raw = (payload.path or '').strip()
    if not raw:
        raise HTTPException(400, 'Workspace path is required')
    with WORKSPACE_LOCK:
        previous = os.environ.get(WORKSPACE_ENV)
        old_target = db_path().absolute().parent
        if payload.expected_location is not None and payload.expected_location != str(old_target):
            raise HTTPException(409, 'Active workspace changed; refresh workspace status before retrying')
        try:
            target = Path(raw).expanduser()
            if not target.is_absolute() or '..' in target.parts or '\x00' in str(target):
                raise HTTPException(400, 'Use an absolute workspace path without parent traversal')
            if target.is_relative_to(ROOT):
                raise HTTPException(400, 'Select a workspace outside the application directory')
            candidate = target / 'projects.sqlite3'
            _workspace_status(candidate)
            # Do not overwrite an invalid preference file without explicit recovery.
            read_selection()
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            status = _workspace_status(candidate)
            _check_writable_directory(target)
        except HTTPException:
            raise
        except (OSError, ValueError, RuntimeError):
            raise HTTPException(400, 'Cannot use workspace directory or configuration; check permissions') from None

        # Retain the existing experimental workspace callback, without changing its implementation.
        # Stage the preference before invoking any existing callback; publish only after success.
        store = getattr(request.app.state, 'engine_jobs', None)
        switched = False
        try:
            with staged_selection(target) as publish:
                if store is not None and target != old_target:
                    store.switch_workspace(target)
                    switched = True
                publish()
                os.environ[WORKSPACE_ENV] = str(target)
        except EngineStoreError as exc:
            raise HTTPException(409, str(exc)) from None
        except (OSError, ValueError, RuntimeError):
            if switched:
                try:
                    store.switch_workspace(old_target)
                except Exception:
                    LOGGER.exception('Existing workspace callback rollback failed; restart required')
            _restore_environment(previous)
            raise HTTPException(503, 'Workspace preference could not be saved; previous project workspace retained') from None
        status['configuration_persisted'] = True
        return status
