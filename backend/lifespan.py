"""Application lifespan: synthetic demo jobs (unchanged) plus the optional engine (default off)."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, suppress
import logging

from backend.api.projects import db_path
from backend.api.workspace import workspace_preference_lifespan
from backend.demo_jobs import demo_lifespan
from backend.engine.settings import DISABLED_MESSAGE, EngineConfigError, load_settings
from backend.engine.store import STORAGE_ERRORS, EngineJobStore, engine_worker

LOGGER = logging.getLogger(__name__)


@asynccontextmanager
async def engine_lifespan(app):
    app.state.engine_jobs = None
    app.state.engine_status = DISABLED_MESSAGE
    task = None
    store = None
    try:
        settings = load_settings()
    except EngineConfigError as exc:
        app.state.engine_status = f'Scientific execution is misconfigured: {exc}'
        LOGGER.error('Engine configuration invalid: %s', exc)
    else:
        if settings is not None:
            try:
                store = EngineJobStore(db_path().parent, settings)
                store.initialize()
            except STORAGE_ERRORS as exc:
                store = None
                app.state.engine_status = 'Engine storage unavailable or invalid'
                LOGGER.error('Engine storage unavailable (%s)', type(exc).__name__)
            else:
                app.state.engine_jobs = store
                task = asyncio.create_task(engine_worker(store))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        if store is not None:
            await asyncio.to_thread(store.shutdown)
        app.state.engine_jobs = None


@asynccontextmanager
async def app_lifespan(app):
    async with AsyncExitStack() as stack:
        stack.enter_context(workspace_preference_lifespan())
        await stack.enter_async_context(demo_lifespan(app))
        await stack.enter_async_context(engine_lifespan(app))
        yield
