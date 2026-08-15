"""FastAPI sidecar application for Cozy Corner.

Invariants:
- Health endpoint (/health): process liveness only (HTTP 200).
- Readiness endpoint (/ready): HTTP 503 before database readiness, HTTP 200 with persisted schema_version once ready.
- Workspace endpoints: GET /api/v1/workspaces and POST /api/v1/workspaces.
- Lifespan management for deterministic startup and clean SQLite teardown.
- Exact-origin CORS configuration (no wildcards, loopback renderer origin only).
- No POST /shutdown endpoint (parent desktop process owns lifecycle).
- Structured logging tagged with [backend].
"""

from __future__ import annotations

import logging
import sys
import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import uvicorn
from fastapi import FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import BackendConfig, load_config
from app.database import DatabaseManager
from app.repository import WorkspaceRepository
from app.schemas import WorkspaceCreate, WorkspaceResponse

# Setup structured logging format
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("cozy_corner.backend")


class HealthResponse(BaseModel):
    status: str = Field(default="alive", description="Liveness status")


class ReadyResponse(BaseModel):
    status: str = Field(default="ready", description="Readiness status")
    database: str = Field(default="connected", description="Database connection state")
    schema_version: int = Field(description="Actual persisted database schema version")


class NotReadyResponse(BaseModel):
    status: str = Field(default="not_ready", description="Readiness status when uninitialized")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Lifespan context manager orchestrating deterministic startup and graceful teardown."""
    start_time = time.time()
    logger.info("[backend] Starting Cozy Corner backend service...")

    # 1. Load configuration
    config: BackendConfig = getattr(app.state, "config", None) or load_config()
    app.state.config = config
    db_path = config.get_resolved_db_path()
    logger.info(
        "[backend] Configured host=%s, port=%d, db_path=%s, renderer_origin=%s",
        config.host,
        config.port,
        db_path,
        config.renderer_origin or "(none)",
    )

    # 2. Initialize SQLite persistence & run migrations
    db_manager = DatabaseManager(db_path)
    app.state.db_manager = db_manager
    app.state.is_ready = False

    try:
        schema_version = db_manager.initialize()
        app.state.schema_version = schema_version
        app.state.workspace_repo = WorkspaceRepository(db_manager)
        app.state.is_ready = True
        duration_ms = (time.time() - start_time) * 1000
        logger.info(
            "[backend] Startup completed in %.2fms. Backend is READY (schema_version=%d)",
            duration_ms,
            schema_version,
        )
    except Exception as exc:
        logger.error("[backend] Database initialization failed: %s", exc)
        app.state.is_ready = False
        raise

    yield

    # Shutdown teardown
    logger.info("[backend] Shutdown initiated. Cleaning up resources...")
    app.state.is_ready = False
    if hasattr(app.state, "db_manager") and app.state.db_manager:
        app.state.db_manager.close()
    logger.info("[backend] SQLite resources released. Lifespan teardown complete.")


def create_app(config: BackendConfig | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = config or load_config()

    application = FastAPI(
        title="Cozy Corner Backend",
        version="0.1.0",
        description="Local-first AI research workspace service",
        lifespan=lifespan,
    )
    application.state.config = cfg

    # Configure exact-origin CORS if renderer_origin is provided
    if cfg.renderer_origin:
        logger.info("[backend] Enabling exact-origin CORS for: %s", cfg.renderer_origin)
        application.add_middleware(
            CORSMiddleware,
            allow_origins=[cfg.renderer_origin],
            allow_credentials=True,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )

    @application.get(
        "/health",
        response_model=HealthResponse,
        status_code=status.HTTP_200_OK,
        summary="Liveness check",
        description="Indicates process liveness. Does not imply database readiness.",
    )
    async def health() -> HealthResponse:
        """Liveness probe."""
        return HealthResponse(status="alive")

    @application.get(
        "/ready",
        response_model=ReadyResponse | NotReadyResponse,
        responses={
            status.HTTP_200_OK: {"model": ReadyResponse, "description": "Backend and database are ready"},
            status.HTTP_503_SERVICE_UNAVAILABLE: {"model": NotReadyResponse, "description": "Backend not ready"},
        },
        summary="Readiness check",
        description="Indicates application and database readiness with persisted schema version.",
    )
    async def ready(response: Response) -> ReadyResponse | JSONResponse:
        """Readiness probe."""
        is_ready = getattr(application.state, "is_ready", False)
        db_manager: DatabaseManager | None = getattr(application.state, "db_manager", None)

        if not is_ready or db_manager is None or not db_manager.is_initialized:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "not_ready"},
            )

        schema_version = db_manager.get_schema_version()
        return ReadyResponse(
            status="ready",
            database="connected",
            schema_version=schema_version,
        )

    @application.get(
        "/api/v1/workspaces",
        response_model=list[WorkspaceResponse],
        status_code=status.HTTP_200_OK,
        summary="List workspaces",
        description="Retrieve all persisted workspaces in chronological order.",
    )
    async def list_workspaces() -> list[WorkspaceResponse]:
        """List all workspaces."""
        repo: WorkspaceRepository | None = getattr(application.state, "workspace_repo", None)
        if repo is None:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Workspace repository not ready")
        records = repo.list()
        return [WorkspaceResponse(**record) for record in records]

    @application.post(
        "/api/v1/workspaces",
        response_model=WorkspaceResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Create workspace",
        description="Create and persist a new workspace with backend-generated UUID4.",
    )
    async def create_workspace(payload: WorkspaceCreate) -> WorkspaceResponse:
        """Create a new workspace."""
        repo: WorkspaceRepository | None = getattr(application.state, "workspace_repo", None)
        if repo is None:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Workspace repository not ready")
        record = repo.create(name=payload.name.strip())
        return WorkspaceResponse(**record)

    return application


# Top-level instance for ASGI runners (uvicorn app.main:app)
app = create_app()


if __name__ == "__main__":
    cfg = load_config()
    app = create_app(cfg)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")
