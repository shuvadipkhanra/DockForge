from fastapi import APIRouter, Response
from pydantic import BaseModel
from backend.config import APP_NAME, APP_VERSION, APP_MILESTONE
from backend.engine.settings import engine_ready

router = APIRouter(tags=['Diagnostics'])

class HealthResponse(BaseModel):
    status: str
    application: str
    version: str
    mode: str
    engine_execution: bool

@router.get('/health', response_model=HealthResponse)
def health(response: Response):
    response.headers['X-Studio-Milestone'] = APP_MILESTONE
    return HealthResponse(status='healthy', application=APP_NAME,
                          version=APP_VERSION, mode='review',
                          engine_execution=engine_ready())
