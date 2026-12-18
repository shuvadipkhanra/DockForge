"""Read-only docking engine discovery endpoint."""
from fastapi import APIRouter, Request

from backend.engine.registry import discover_engines

router = APIRouter()


@router.get('/engines')
def list_engines(request: Request):
    store = getattr(request.app.state, 'engine_jobs', None)
    gnina_bin = getattr(getattr(store, 'settings', None), 'binary', None)
    return discover_engines(gnina_binary=gnina_bin)
