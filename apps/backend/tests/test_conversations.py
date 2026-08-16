"""Unit and integration tests for conversation persistence and API endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import BackendConfig
from app.database import DatabaseManager
from app.main import create_app
from app.repository import ConversationRepository, WorkspaceRepository


@pytest.mark.asyncio
async def test_conversation_api_flow_and_missing_workspace_404(tmp_path: Path):
    """Test conversation creation, listing, empty lists, and strict workspace 404 semantics."""
    db_file = tmp_path / "conversation_test.db"
    config = BackendConfig(host="127.0.0.1", port=8000, db_path=str(db_file))
    test_app = create_app(config)

    db_manager = DatabaseManager(db_file)
    version = db_manager.initialize()
    assert version >= 3

    test_app.state.db_manager = db_manager
    test_app.state.workspace_repo = WorkspaceRepository(db_manager)
    test_app.state.conversation_repo = ConversationRepository(db_manager)
    test_app.state.is_ready = True

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            missing_id = str(uuid.uuid4())
            missing_list = await client.get(f"/api/v1/workspaces/{missing_id}/conversations")
            assert missing_list.status_code == 404

            missing_create = await client.post(
                f"/api/v1/workspaces/{missing_id}/conversations",
                json={"title": "Should not exist"},
            )
            assert missing_create.status_code == 404

            ws_res = await client.post("/api/v1/workspaces", json={"name": "Quantum Research"})
            assert ws_res.status_code == 201
            workspace_id = ws_res.json()["id"]

            empty_list = await client.get(f"/api/v1/workspaces/{workspace_id}/conversations")
            assert empty_list.status_code == 200
            assert empty_list.json() == []

            create_res = await client.post(
                f"/api/v1/workspaces/{workspace_id}/conversations",
                json={"title": "Literature review"},
            )
            assert create_res.status_code == 201
            conversation = create_res.json()
            assert uuid.UUID(conversation["id"])
            assert conversation["workspace_id"] == workspace_id
            assert conversation["title"] == "Literature review"
            assert "created_at" in conversation
            assert "updated_at" in conversation

            list_res = await client.get(f"/api/v1/workspaces/{workspace_id}/conversations")
            assert list_res.status_code == 200
            conversations = list_res.json()
            assert len(conversations) == 1
            assert conversations[0]["id"] == conversation["id"]

    finally:
        db_manager.close()


def test_conversation_repository_persistence(tmp_path: Path):
    """Verify ConversationRepository persists conversations scoped to a workspace."""
    db_file = tmp_path / "conversation_repo.db"
    db_manager = DatabaseManager(db_file)
    version = db_manager.initialize()
    assert version >= 3

    workspace_repo = WorkspaceRepository(db_manager)
    conversation_repo = ConversationRepository(db_manager)

    workspace = workspace_repo.create("Neural Systems")
    created = conversation_repo.create(workspace["id"], "Source sweep")

    conversations = conversation_repo.list_by_workspace(workspace["id"])
    assert len(conversations) == 1
    assert conversations[0]["id"] == created["id"]
    assert conversations[0]["workspace_id"] == workspace["id"]
    assert conversations[0]["title"] == "Source sweep"

    db_manager.close()
