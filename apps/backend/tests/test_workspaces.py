"""Unit and integration tests for Workspace persistence and API endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import BackendConfig
from app.database import DatabaseManager
from app.main import create_app
from app.repository import WorkspaceRepository


@pytest.mark.asyncio
async def test_workspace_api_crud_flow(tmp_path: Path):
    """Test full workspace creation and listing flow via FastAPI endpoints."""
    db_file = tmp_path / "workspace_test.db"
    config = BackendConfig(host="127.0.0.1", port=8000, db_path=str(db_file))
    test_app = create_app(config)

    db_manager = DatabaseManager(db_file)
    version = db_manager.initialize()
    assert version >= 2

    test_app.state.db_manager = db_manager
    test_app.state.workspace_repo = WorkspaceRepository(db_manager)
    test_app.state.is_ready = True

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            # 1. Initial list should be empty
            list_res_1 = await client.get("/api/v1/workspaces")
            assert list_res_1.status_code == 200
            assert list_res_1.json() == []

            # 2. Create workspace 1
            create_res_1 = await client.post("/api/v1/workspaces", json={"name": "Quantum Research"})
            assert create_res_1.status_code == 201
            ws1 = create_res_1.json()
            assert ws1["name"] == "Quantum Research"
            assert uuid.UUID(ws1["id"])  # Validates UUID4
            assert "created_at" in ws1
            assert "updated_at" in ws1

            # 3. Create workspace 2
            create_res_2 = await client.post("/api/v1/workspaces", json={"name": "Bioinformatics Lab"})
            assert create_res_2.status_code == 201
            ws2 = create_res_2.json()
            assert ws2["name"] == "Bioinformatics Lab"
            assert ws2["id"] != ws1["id"]

            # 4. List should return both in order
            list_res_2 = await client.get("/api/v1/workspaces")
            assert list_res_2.status_code == 200
            workspaces = list_res_2.json()
            assert len(workspaces) == 2
            assert workspaces[0]["id"] == ws1["id"]
            assert workspaces[1]["id"] == ws2["id"]

    finally:
        db_manager.close()


def test_workspace_repository_persistence(tmp_path: Path):
    """Verify WorkspaceRepository persists data to SQLite and survives database reopening."""
    db_file = tmp_path / "repo_persistence.db"

    # Step 1: Open, initialize, create workspaces
    db1 = DatabaseManager(db_file)
    v1 = db1.initialize()
    assert v1 >= 2

    repo1 = WorkspaceRepository(db1)
    created = repo1.create("Neural Systems")
    assert created["name"] == "Neural Systems"
    ws_id = created["id"]
    db1.close()

    # Step 2: Reopen with second manager instance
    db2 = DatabaseManager(db_file)
    v2 = db2.initialize()
    assert v2 >= 2

    repo2 = WorkspaceRepository(db2)
    workspaces = repo2.list()
    assert len(workspaces) == 1
    assert workspaces[0]["id"] == ws_id
    assert workspaces[0]["name"] == "Neural Systems"
    db2.close()
