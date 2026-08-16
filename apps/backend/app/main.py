"""FastAPI sidecar application for Cozy Corner.

Invariants:
- Health endpoint (/health): process liveness only (HTTP 200).
- Readiness endpoint (/ready): HTTP 503 before database readiness, HTTP 200 with persisted schema_version once ready.
- Workspace endpoints: GET /api/v1/workspaces and POST /api/v1/workspaces.
- Conversation endpoints: GET/POST /api/v1/workspaces/{workspace_id}/conversations.
- Message endpoints: GET/POST /api/v1/workspaces/{workspace_id}/conversations/{conversation_id}/messages.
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
from app.repository import ConversationRepository, MessageRepository, WorkspaceRepository
from app.schemas import (
    ConversationCreate,
    ConversationResponse,
    MessageCreate,
    MessageResponse,
    WorkspaceCreate,
    WorkspaceResponse,
)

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
        app.state.conversation_repo = ConversationRepository(db_manager)
        app.state.message_repo = MessageRepository(db_manager)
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

    def ensure_workspace_exists(workspace_id: str) -> None:
        db_manager: DatabaseManager | None = getattr(application.state, "db_manager", None)
        if db_manager is None or not db_manager.is_initialized:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not ready")

        rows = db_manager.execute_query("SELECT 1 FROM workspaces WHERE id = ? LIMIT 1;", (workspace_id,))
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")

    def ensure_conversation_owned_by_workspace(conversation_id: str, workspace_id: str) -> None:
        """Verify conversation exists and belongs to the given workspace.

        Raises HTTP 404 in all failure cases — never leaks raw FK errors.
        """
        db_manager: DatabaseManager | None = getattr(application.state, "db_manager", None)
        if db_manager is None or not db_manager.is_initialized:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not ready")

        rows = db_manager.execute_query(
            "SELECT workspace_id FROM conversations WHERE id = ? LIMIT 1;",
            (conversation_id,),
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

        if rows[0][0] != workspace_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    @application.get(
        "/api/v1/workspaces/{workspace_id}/conversations",
        response_model=list[ConversationResponse],
        status_code=status.HTTP_200_OK,
        summary="List conversations",
        description="Retrieve conversations for an existing workspace in chronological order.",
    )
    async def list_conversations(workspace_id: str) -> list[ConversationResponse]:
        """List conversations for a workspace."""
        repo: ConversationRepository | None = getattr(application.state, "conversation_repo", None)
        if repo is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Conversation repository not ready",
            )

        ensure_workspace_exists(workspace_id)
        records = repo.list_by_workspace(workspace_id)
        return [ConversationResponse(**record) for record in records]

    @application.post(
        "/api/v1/workspaces/{workspace_id}/conversations",
        response_model=ConversationResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Create conversation",
        description="Create and persist a conversation with backend-generated UUID4 for an existing workspace.",
    )
    async def create_conversation(workspace_id: str, payload: ConversationCreate) -> ConversationResponse:
        """Create a conversation for a workspace."""
        repo: ConversationRepository | None = getattr(application.state, "conversation_repo", None)
        if repo is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Conversation repository not ready",
            )

        ensure_workspace_exists(workspace_id)
        record = repo.create(workspace_id=workspace_id, title=payload.title.strip())
        return ConversationResponse(**record)

    @application.get(
        "/api/v1/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
        response_model=list[MessageResponse],
        status_code=status.HTTP_200_OK,
        summary="List messages",
        description="Retrieve messages for an existing conversation in chronological order.",
    )
    async def list_messages(workspace_id: str, conversation_id: str) -> list[MessageResponse]:
        """List messages for a conversation."""
        repo: MessageRepository | None = getattr(application.state, "message_repo", None)
        if repo is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Message repository not ready",
            )

        ensure_workspace_exists(workspace_id)
        ensure_conversation_owned_by_workspace(conversation_id, workspace_id)
        records = repo.list_by_conversation(conversation_id)
        return [MessageResponse(**record) for record in records]

    @application.post(
        "/api/v1/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
        response_model=MessageResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Create message",
        description="Create and persist a message with backend-generated UUID4 for an existing conversation.",
    )
    async def create_message(
        workspace_id: str, conversation_id: str, payload: MessageCreate
    ) -> MessageResponse:
        """Create a message for a conversation."""
        repo: MessageRepository | None = getattr(application.state, "message_repo", None)
        if repo is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Message repository not ready",
            )

        ensure_workspace_exists(workspace_id)
        ensure_conversation_owned_by_workspace(conversation_id, workspace_id)
        record = repo.create(
            conversation_id=conversation_id,
            role=payload.role,
            content=payload.content.strip(),
        )
        return MessageResponse(**record)

    return application


# Top-level instance for ASGI runners (uvicorn app.main:app)
app = create_app()


if __name__ == "__main__":
    cfg = load_config()
    app = create_app(cfg)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")
