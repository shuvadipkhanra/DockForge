"""Read-only docking engine discovery and hardware profile endpoints."""
from fastapi import APIRouter, Request

from backend.engine.hardware import detect_hardware_profile
from backend.engine.registry import discover_engines

router = APIRouter()


@router.get('/engines')
def list_engines(request: Request):
    store = getattr(request.app.state, 'engine_jobs', None)
    gnina_bin = getattr(getattr(store, 'settings', None), 'binary', None)
    return discover_engines(gnina_binary=gnina_bin)


@router.get('/hardware')
def get_hardware_profile(request: Request):
    store = getattr(request.app.state, 'engine_jobs', None)
    nvidia_smi = getattr(getattr(store, 'settings', None), 'nvidia_smi', None)
    return detect_hardware_profile(nvidia_smi=nvidia_smi)
