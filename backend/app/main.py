"""FastAPI application entrypoint with automatic background scheduler worker."""

import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.encryption import validate_encryption_ready
from app.core.logging_config import configure_logging
from app.db.session import SessionLocal, check_database_connection
from app.services.bank_sync_service import run_due_bank_syncs
from app.services.scheduler_service import run_due_scheduled_jobs

configure_logging()
logger = logging.getLogger(__name__)
settings = get_settings()


async def _scheduler_loop(stop_event: asyncio.Event) -> None:
    """Periodic background loop checking due monthly schedules and retries."""
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                run_due_bank_syncs(db)
                run_due_scheduled_jobs(db)
        except Exception as exc:
            logger.warning("Scheduler tick skipped due to error: %s", exc)
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=max(10, settings.SCHEDULER_POLL_SECONDS)
            )
        except asyncio.TimeoutError:
            continue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate production config, start optional scheduler loop, and stop cleanly."""
    active_settings = get_settings()
    active_settings.validate_production_security()
    require_encryption = (
        active_settings.APP_ENV.lower() == "production"
        or bool(active_settings.AA_PROVIDER.strip())
    )
    validate_encryption_ready(required=require_encryption)
    if not check_database_connection():
        logger.error("[ALERT][DATABASE] PostgreSQL connectivity check failed during API startup.")
    stop_event = asyncio.Event()
    task: asyncio.Task[None] | None = None
    if active_settings.SCHEDULER_ENABLED:
        task = asyncio.create_task(_scheduler_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-Powered Personal Finance Analytics & Intelligent Transaction Management System",
    version="1.0.0",
    docs_url=None if (settings.APP_ENV == "production" and not settings.DEBUG) else "/docs",
    redoc_url=None if (settings.APP_ENV == "production" and not settings.DEBUG) else "/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log sanitized error summary without request bodies, tokens, or transaction data."""
    logger.error(
        "Unhandled API error method=%s path=%s exc_type=%s detail=%s",
        request.method,
        request.url.path,
        type(exc).__name__,
        str(exc),
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get("/", tags=["Root"])
def read_root() -> dict[str, str]:
    """Root endpoint confirming API service is running."""
    return {
        "app": settings.APP_NAME,
        "status": "running",
        "docs": "/docs",
    }
