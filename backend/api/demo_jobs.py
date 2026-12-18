"""Local, fixed synthetic workload API. No project binding or command inputs."""
from fastapi import APIRouter, HTTPException, Request

from backend.api.projects import bounded_body, decode_json, project_id, require_json, write_guard
from backend.demo_jobs import JobConflictError, JobLimitError, STORAGE_ERRORS, WORKLOADS

router = APIRouter(tags=['Demonstration jobs (synthetic only)'])
MAX_BODY = 1024


def get_store(request):
    store = getattr(request.app.state, 'demo_jobs', None)
    if store is None:
        raise HTTPException(503, 'Demonstration storage unavailable')
    return store


@router.post('/demo-jobs', status_code=201)
async def create_demo_job(request: Request):
    write_guard(request)
    require_json(request)
    body = await bounded_body(request, MAX_BODY, 'Demonstration request too large')
    try:
        value = decode_json(body)
        if (not isinstance(value, dict) or set(value) != {'workload'}
                or not isinstance(value['workload'], str) or value['workload'] not in WORKLOADS):
            raise ValueError('Invalid workload')
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422, 'Expected a fixed demonstration workload: success or failure') from None
    store = get_store(request)
    if not store.worker_available:
        raise HTTPException(503, 'Demonstration worker unavailable; restart after checking storage')
    try:
        return store.create(value['workload'])
    except JobLimitError as exc:
        raise HTTPException(409, str(exc)) from None
    except STORAGE_ERRORS:
        raise HTTPException(503, 'Demonstration storage unavailable or invalid') from None


@router.get('/demo-jobs')
def list_demo_jobs(request: Request):
    store = get_store(request)
    try:
        return store.list()
    except STORAGE_ERRORS:
        raise HTTPException(503, 'Demonstration storage unavailable or invalid') from None


@router.get('/demo-jobs/{identifier}')
def get_demo_job(identifier: str, request: Request):
    project_id(identifier)  # Same strict canonical UUID syntax, no project lookup.
    store = get_store(request)
    try:
        record = store.get(identifier)
    except STORAGE_ERRORS:
        raise HTTPException(503, 'Demonstration storage unavailable or invalid') from None
    if record is None:
        raise HTTPException(404, 'Demonstration job not found')
    return record


@router.post('/demo-jobs/{identifier}/cancel')
async def cancel_demo_job(identifier: str, request: Request):
    write_guard(request)
    project_id(identifier)
    body = await bounded_body(request, MAX_BODY, 'Demonstration request too large')
    if body:
        raise HTTPException(422, 'Cancellation requires an empty body')
    store = get_store(request)
    try:
        record = store.cancel(identifier)
    except JobConflictError as exc:
        raise HTTPException(409, str(exc)) from None
    except STORAGE_ERRORS:
        raise HTTPException(503, 'Demonstration storage unavailable or invalid') from None
    if record is None:
        raise HTTPException(404, 'Demonstration job not found')
    return record
