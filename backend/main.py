import re
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from backend.api.auth import router as auth_router
from backend.auth import (
    SESSION_COOKIE_NAME,
    get_auth_store,
    is_auth_enabled,
    reset_current_user,
    set_current_user,
)
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware


class _SSESafeGZipMiddleware:
    def __init__(self, app, minimum_size: int = 1024):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send):
        if scope.get('type') == 'http' and str(scope.get('path', '')).endswith('/stream'):
            await self.app(scope, receive, send)
            return
        await self.gzip(scope, receive, send)
from backend.config import APP_NAME, APP_VERSION, API_PREFIX, FRONTEND, ROOT
from backend.api.health import router
from backend.api.projects import router as projects_router

from backend.api.archives import router as archives_router
from backend.api.imported_records import router as imported_records_router
from backend.api.project_summary import router as summary_router
from backend.api.report import router as report_router

from backend.api.review_integrity import router as integrity_router

from backend.api.demo_jobs import router as demo_jobs_router
from backend.api.engine_jobs import router as engine_jobs_router
from backend.api.engines import router as engines_router
from backend.api.consensus import router as consensus_router
from backend.api.copilot import router as copilot_router
from backend.api.screening import router as screening_router
from backend.api.prolif import router as prolif_router
from backend.api.pandamap import router as pandamap_router
from backend.api.qc import router as qc_router
from backend.api.prep import router as prep_router
from backend.api.depict import router as depict_router
from backend.lifespan import app_lifespan
from backend.api.workspace import router as workspace_router
from backend.api.strucora_pdb import router as strucora_pdb_router
from backend.api.project_backup import router as backup_router
from backend.api.analytics import router as analytics_router

app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=app_lifespan,
              docs_url=None, redoc_url=None,
              openapi_url=None if is_auth_enabled() else '/openapi.json')
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'])
app.add_middleware(_SSESafeGZipMiddleware, minimum_size=1024)
app.include_router(router, prefix=API_PREFIX)
app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(projects_router, prefix=API_PREFIX)
app.include_router(workspace_router, prefix=API_PREFIX)
app.include_router(backup_router, prefix=API_PREFIX)
app.include_router(archives_router, prefix=API_PREFIX)
app.include_router(imported_records_router, prefix=API_PREFIX)
app.include_router(summary_router, prefix=API_PREFIX)
app.include_router(report_router, prefix=API_PREFIX)
app.include_router(integrity_router, prefix=API_PREFIX)
app.include_router(demo_jobs_router, prefix=API_PREFIX)
app.include_router(engine_jobs_router, prefix=API_PREFIX)
app.include_router(prolif_router, prefix=API_PREFIX)
app.include_router(pandamap_router, prefix=API_PREFIX)
app.include_router(qc_router, prefix=API_PREFIX)
app.include_router(prep_router, prefix=API_PREFIX)
app.include_router(depict_router, prefix=API_PREFIX)
app.include_router(engines_router, prefix=API_PREFIX)
app.include_router(consensus_router, prefix=API_PREFIX)
app.include_router(copilot_router, prefix=API_PREFIX)
app.include_router(screening_router, prefix=API_PREFIX)
app.include_router(strucora_pdb_router, prefix=API_PREFIX)
app.include_router(analytics_router)


@app.get('/strucora-pdb', include_in_schema=False)
def serve_strucora_pdb_window():
    from fastapi.responses import FileResponse
    ui_file = Path(__file__).resolve().parent.parent / 'frontend' / 'strucora_pdb.html'
    return FileResponse(ui_file, media_type='text/html; charset=utf-8')

@app.middleware('http')
async def auth_context_middleware(request: Request, call_next):
    if not is_auth_enabled():
        return await call_next(request)
    path = request.url.path
    public_prefixes = (
        f'{API_PREFIX}/auth/',
        f'{API_PREFIX}/health',
        '/vendor/',
    )
    is_public = (
        path in ('/', '/favicon.ico')
        or any(path.startswith(p) for p in public_prefixes)
    )
    store = get_auth_store()
    user = store.resolve_session(request.cookies.get(SESSION_COOKIE_NAME))
    if not is_public and path.startswith(f'{API_PREFIX}/') and user is None:
        return JSONResponse(status_code=401, content={'detail': 'Authentication required'})
    token = set_current_user(user)
    try:
        return await call_next(request)
    finally:
        reset_current_user(token)


_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self' blob: data:; "
    "worker-src 'self' blob:; "
    "child-src 'self' blob:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


@app.middleware('http')
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault('Referrer-Policy', 'same-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    response.headers.setdefault('Content-Security-Policy', _CSP_POLICY)
    path = request.url.path
    if path.startswith(f'{API_PREFIX}/auth/') and not path.startswith(f'{API_PREFIX}/auth/logo/'):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Pragma'] = 'no-cache'
    return response


@app.get('/', include_in_schema=False)
def index():
    return FileResponse(FRONTEND / 'index.html', media_type='text/html', headers={'Cache-Control':'no-store'})

@app.get('/favicon.ico', include_in_schema=False)
def favicon():
    return FileResponse(FRONTEND / 'favicon.svg', media_type='image/svg+xml')

@app.get('/vendor/molstar/{asset}', include_in_schema=False)
def molstar_asset(asset: str):
    allowed = {'molstar.js': 'application/javascript', 'molstar.css': 'text/css'}
    if asset not in allowed:
        raise HTTPException(status_code=404, detail='Asset not available')
    root = (ROOT / 'vendor' / 'molstar').resolve()
    path = root / asset
    if not path.is_file() or path.resolve().parent != root:
        raise HTTPException(status_code=404, detail='Local Mol* assets not installed')
    return FileResponse(path, media_type=allowed[asset])
@app.middleware('http')
async def strucora_sameorigin_frame_middleware(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == '/strucora-pdb':
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        csp = response.headers.get('Content-Security-Policy') or response.headers.get('content-security-policy')
        if csp:
            csp = re.sub(r"frame-ancestors\s+'none'", "frame-ancestors 'self'", csp, flags=re.IGNORECASE)
            response.headers['Content-Security-Policy'] = csp
    return response
