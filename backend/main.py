from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from backend.config import APP_NAME, APP_VERSION, API_PREFIX, FRONTEND, ROOT
from backend.api.health import router
from backend.api.projects import router as projects_router

from backend.api.archives import router as archives_router
from backend.api.imported_records import router as imported_records_router
from backend.api.project_summary import router as summary_router

from backend.api.review_integrity import router as integrity_router

from backend.api.demo_jobs import router as demo_jobs_router
from backend.api.engine_jobs import router as engine_jobs_router
from backend.api.engines import router as engines_router
from backend.api.consensus import router as consensus_router
from backend.api.copilot import router as copilot_router
from backend.api.screening import router as screening_router
from backend.api.prolif import router as prolif_router
from backend.api.qc import router as qc_router
from backend.api.prep import router as prep_router
from backend.api.depict import router as depict_router
from backend.lifespan import app_lifespan
from backend.api.workspace import router as workspace_router
from backend.api.project_backup import router as backup_router

app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=app_lifespan,
              docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'])
app.include_router(router, prefix=API_PREFIX)
app.include_router(projects_router, prefix=API_PREFIX)
app.include_router(workspace_router, prefix=API_PREFIX)
app.include_router(backup_router, prefix=API_PREFIX)
app.include_router(archives_router, prefix=API_PREFIX)
app.include_router(imported_records_router, prefix=API_PREFIX)
app.include_router(summary_router, prefix=API_PREFIX)
app.include_router(integrity_router, prefix=API_PREFIX)
app.include_router(demo_jobs_router, prefix=API_PREFIX)
app.include_router(engine_jobs_router, prefix=API_PREFIX)
app.include_router(prolif_router, prefix=API_PREFIX)
app.include_router(qc_router, prefix=API_PREFIX)
app.include_router(prep_router, prefix=API_PREFIX)
app.include_router(depict_router, prefix=API_PREFIX)
app.include_router(engines_router, prefix=API_PREFIX)
app.include_router(consensus_router, prefix=API_PREFIX)
app.include_router(copilot_router, prefix=API_PREFIX)
app.include_router(screening_router, prefix=API_PREFIX)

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
