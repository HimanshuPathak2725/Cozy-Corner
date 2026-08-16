"""Tests for Phase 5: Message persistence shell.

Covers:
- migration v3 -> v4
- migration idempotence
- message creation
- backend UUID generation
- message listing
- empty conversation returns []
- ordering
- missing workspace -> 404
- missing conversation -> 404
- conversation belonging to another workspace -> 404
- invalid role -> 422
- persistence after database reopen
- FK cascade behavior
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import BackendConfig
from app.database import DatabaseManager
from app.main import create_app
from app.repository import ConversationRepository, MessageRepository, WorkspaceRepository


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app_with_db(db_manager: DatabaseManager):
    """Wire a fully-initialized db_manager into a fresh app instance."""
    config = BackendConfig(host="127.0.0.1", port=8000, db_path=str(db_manager.db_path))
    test_app = create_app(config)
    test_app.state.db_manager = db_manager
    test_app.state.workspace_repo = WorkspaceRepository(db_manager)
    test_app.state.conversation_repo = ConversationRepository(db_manager)
    test_app.state.message_repo = MessageRepository(db_manager)
    test_app.state.is_ready = True
    return test_app


# ---------------------------------------------------------------------------
# Migration tests
# ---------------------------------------------------------------------------

def test_migration_v4_applied(tmp_path: Path):
    """After initialization, schema version must be at least 4."""
    db_file = tmp_path / "migration_v4.db"
    db = DatabaseManager(db_file)
    version = db.initialize()
    assert version >= 4, f"Expected schema version >= 4, got {version}"
    db.close()


def test_migration_idempotent(tmp_path: Path):
    """Re-initializing the same database must not raise and must return the same version."""
    db_file = tmp_path / "idempotent.db"

    db1 = DatabaseManager(db_file)
    v1 = db1.initialize()
    db1.close()

    db2 = DatabaseManager(db_file)
    v2 = db2.initialize()
    db2.close()

    assert v1 == v2
    assert v1 >= 4


def test_messages_table_exists(tmp_path: Path):
    """messages table must be present after migration."""
    db_file = tmp_path / "table_check.db"
    db = DatabaseManager(db_file)
    db.initialize()
    rows = db.execute_query(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='messages';"
    )
    assert rows, "messages table was not created"
    db.close()


# ---------------------------------------------------------------------------
# Repository unit tests
# ---------------------------------------------------------------------------

def test_message_repository_create_and_list(tmp_path: Path):
    """Create a message via repo and list it back."""
    db_file = tmp_path / "repo_create.db"
    db = DatabaseManager(db_file)
    db.initialize()

    ws_repo = WorkspaceRepository(db)
    conv_repo = ConversationRepository(db)
    msg_repo = MessageRepository(db)

    ws = ws_repo.create("WS")
    conv = conv_repo.create(ws["id"], "Conv")
    created = msg_repo.create(conv["id"], "user", "Hello world")

    assert created["id"]
    assert uuid.UUID(created["id"])  # valid UUID4
    assert created["conversation_id"] == conv["id"]
    assert created["role"] == "user"
    assert created["content"] == "Hello world"
    assert "created_at" in created
    assert "updated_at" in created

    messages = msg_repo.list_by_conversation(conv["id"])
    assert len(messages) == 1
    assert messages[0]["id"] == created["id"]

    db.close()


def test_backend_uuid_generation(tmp_path: Path):
    """Each create() call must produce a distinct UUID."""
    db_file = tmp_path / "uuid_gen.db"
    db = DatabaseManager(db_file)
    db.initialize()

    ws_repo = WorkspaceRepository(db)
    conv_repo = ConversationRepository(db)
    msg_repo = MessageRepository(db)

    ws = ws_repo.create("WS")
    conv = conv_repo.create(ws["id"], "Conv")

    id1 = msg_repo.create(conv["id"], "user", "First")["id"]
    id2 = msg_repo.create(conv["id"], "assistant", "Second")["id"]
    id3 = msg_repo.create(conv["id"], "system", "Third")["id"]

    assert len({id1, id2, id3}) == 3, "UUID collision — backend UUID generation is broken"

    db.close()


def test_empty_conversation_returns_empty_list(tmp_path: Path):
    """list_by_conversation on a fresh conversation must return []."""
    db_file = tmp_path / "empty.db"
    db = DatabaseManager(db_file)
    db.initialize()

    ws_repo = WorkspaceRepository(db)
    conv_repo = ConversationRepository(db)
    msg_repo = MessageRepository(db)

    ws = ws_repo.create("WS")
    conv = conv_repo.create(ws["id"], "Conv")
    messages = msg_repo.list_by_conversation(conv["id"])
    assert messages == []

    db.close()


def test_message_ordering(tmp_path: Path):
    """Messages must be returned ordered by created_at ASC, id ASC."""
    db_file = tmp_path / "ordering.db"
    db = DatabaseManager(db_file)
    db.initialize()

    ws_repo = WorkspaceRepository(db)
    conv_repo = ConversationRepository(db)
    msg_repo = MessageRepository(db)

    ws = ws_repo.create("WS")
    conv = conv_repo.create(ws["id"], "Conv")

    m1 = msg_repo.create(conv["id"], "user", "First")
    m2 = msg_repo.create(conv["id"], "assistant", "Second")
    m3 = msg_repo.create(conv["id"], "user", "Third")

    messages = msg_repo.list_by_conversation(conv["id"])
    ids = [m["id"] for m in messages]
    assert ids == [m1["id"], m2["id"], m3["id"]], "Messages are not in insertion order"

    db.close()


def test_message_persistence_after_reopen(tmp_path: Path):
    """Messages written in one DatabaseManager session must survive a reopen."""
    db_file = tmp_path / "persist.db"

    db1 = DatabaseManager(db_file)
    db1.initialize()
    ws_repo1 = WorkspaceRepository(db1)
    conv_repo1 = ConversationRepository(db1)
    msg_repo1 = MessageRepository(db1)

    ws = ws_repo1.create("WS")
    conv = conv_repo1.create(ws["id"], "Conv")
    created = msg_repo1.create(conv["id"], "user", "Persistent message")
    db1.close()

    db2 = DatabaseManager(db_file)
    db2.initialize()
    msg_repo2 = MessageRepository(db2)
    messages = msg_repo2.list_by_conversation(conv["id"])
    assert len(messages) == 1
    assert messages[0]["id"] == created["id"]
    assert messages[0]["content"] == "Persistent message"
    db2.close()


def test_fk_cascade_deletes_messages(tmp_path: Path):
    """Deleting a conversation must cascade-delete its messages."""
    db_file = tmp_path / "fk_cascade.db"
    db = DatabaseManager(db_file)
    db.initialize()

    ws_repo = WorkspaceRepository(db)
    conv_repo = ConversationRepository(db)
    msg_repo = MessageRepository(db)

    ws = ws_repo.create("WS")
    conv = conv_repo.create(ws["id"], "Conv")
    msg_repo.create(conv["id"], "user", "Will be deleted")

    conn = db.get_connection()
    conn.execute("DELETE FROM conversations WHERE id = ?;", (conv["id"],))

    messages = msg_repo.list_by_conversation(conv["id"])
    assert messages == [], "FK cascade did not delete messages"

    db.close()


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_api_list_messages_empty_conversation(tmp_path: Path):
    """GET messages on a new conversation returns empty list."""
    db_file = tmp_path / "api_empty.db"
    db = DatabaseManager(db_file)
    db.initialize()
    test_app = _make_app_with_db(db)

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            ws = (await client.post("/api/v1/workspaces", json={"name": "WS"})).json()
            conv = (await client.post(
                f"/api/v1/workspaces/{ws['id']}/conversations",
                json={"title": "Conv"},
            )).json()

            res = await client.get(
                f"/api/v1/workspaces/{ws['id']}/conversations/{conv['id']}/messages"
            )
            assert res.status_code == 200
            assert res.json() == []
    finally:
        db.close()


@pytest.mark.asyncio
async def test_api_create_and_list_messages(tmp_path: Path):
    """POST then GET messages round-trips correctly."""
    db_file = tmp_path / "api_create_list.db"
    db = DatabaseManager(db_file)
    db.initialize()
    test_app = _make_app_with_db(db)

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            ws = (await client.post("/api/v1/workspaces", json={"name": "WS"})).json()
            conv = (await client.post(
                f"/api/v1/workspaces/{ws['id']}/conversations",
                json={"title": "Conv"},
            )).json()

            base = f"/api/v1/workspaces/{ws['id']}/conversations/{conv['id']}/messages"

            create_res = await client.post(base, json={"role": "user", "content": "Hello"})
            assert create_res.status_code == 201
            msg = create_res.json()
            assert uuid.UUID(msg["id"])
            assert msg["conversation_id"] == conv["id"]
            assert msg["role"] == "user"
            assert msg["content"] == "Hello"
            assert "created_at" in msg
            assert "updated_at" in msg

            list_res = await client.get(base)
            assert list_res.status_code == 200
            messages = list_res.json()
            assert len(messages) == 1
            assert messages[0]["id"] == msg["id"]
    finally:
        db.close()


@pytest.mark.asyncio
async def test_api_missing_workspace_returns_404(tmp_path: Path):
    """Requests with a non-existent workspace_id must return 404."""
    db_file = tmp_path / "api_missing_ws.db"
    db = DatabaseManager(db_file)
    db.initialize()
    test_app = _make_app_with_db(db)
    phantom_ws = str(uuid.uuid4())
    phantom_conv = str(uuid.uuid4())

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            get_res = await client.get(
                f"/api/v1/workspaces/{phantom_ws}/conversations/{phantom_conv}/messages"
            )
            assert get_res.status_code == 404

            post_res = await client.post(
                f"/api/v1/workspaces/{phantom_ws}/conversations/{phantom_conv}/messages",
                json={"role": "user", "content": "Hi"},
            )
            assert post_res.status_code == 404
    finally:
        db.close()


@pytest.mark.asyncio
async def test_api_missing_conversation_returns_404(tmp_path: Path):
    """Requests with a non-existent conversation_id (but valid workspace) must return 404."""
    db_file = tmp_path / "api_missing_conv.db"
    db = DatabaseManager(db_file)
    db.initialize()
    test_app = _make_app_with_db(db)

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            ws = (await client.post("/api/v1/workspaces", json={"name": "WS"})).json()
            phantom_conv = str(uuid.uuid4())

            get_res = await client.get(
                f"/api/v1/workspaces/{ws['id']}/conversations/{phantom_conv}/messages"
            )
            assert get_res.status_code == 404

            post_res = await client.post(
                f"/api/v1/workspaces/{ws['id']}/conversations/{phantom_conv}/messages",
                json={"role": "user", "content": "Hi"},
            )
            assert post_res.status_code == 404
    finally:
        db.close()


@pytest.mark.asyncio
async def test_api_conversation_belongs_to_other_workspace_returns_404(tmp_path: Path):
    """Accessing a conversation via the wrong workspace_id must return 404."""
    db_file = tmp_path / "api_wrong_ws.db"
    db = DatabaseManager(db_file)
    db.initialize()
    test_app = _make_app_with_db(db)

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            ws_a = (await client.post("/api/v1/workspaces", json={"name": "WS-A"})).json()
            ws_b = (await client.post("/api/v1/workspaces", json={"name": "WS-B"})).json()

            # Create a conversation that belongs to ws_a
            conv_a = (await client.post(
                f"/api/v1/workspaces/{ws_a['id']}/conversations",
                json={"title": "Conv in A"},
            )).json()

            # Attempt to access it via ws_b — must be 404
            get_res = await client.get(
                f"/api/v1/workspaces/{ws_b['id']}/conversations/{conv_a['id']}/messages"
            )
            assert get_res.status_code == 404

            post_res = await client.post(
                f"/api/v1/workspaces/{ws_b['id']}/conversations/{conv_a['id']}/messages",
                json={"role": "user", "content": "Hi"},
            )
            assert post_res.status_code == 404
    finally:
        db.close()


@pytest.mark.asyncio
async def test_api_invalid_role_returns_422(tmp_path: Path):
    """POST with an invalid role must return HTTP 422."""
    db_file = tmp_path / "api_invalid_role.db"
    db = DatabaseManager(db_file)
    db.initialize()
    test_app = _make_app_with_db(db)

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            ws = (await client.post("/api/v1/workspaces", json={"name": "WS"})).json()
            conv = (await client.post(
                f"/api/v1/workspaces/{ws['id']}/conversations",
                json={"title": "Conv"},
            )).json()

            for bad_role in ("tool", "developer", "admin", "", "USER", "ASSISTANT"):
                res = await client.post(
                    f"/api/v1/workspaces/{ws['id']}/conversations/{conv['id']}/messages",
                    json={"role": bad_role, "content": "Hi"},
                )
                assert res.status_code == 422, f"Expected 422 for role={bad_role!r}, got {res.status_code}"
    finally:
        db.close()


@pytest.mark.asyncio
async def test_api_all_valid_roles_accepted(tmp_path: Path):
    """user, assistant, and system roles must all be accepted."""
    db_file = tmp_path / "api_valid_roles.db"
    db = DatabaseManager(db_file)
    db.initialize()
    test_app = _make_app_with_db(db)

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            ws = (await client.post("/api/v1/workspaces", json={"name": "WS"})).json()
            conv = (await client.post(
                f"/api/v1/workspaces/{ws['id']}/conversations",
                json={"title": "Conv"},
            )).json()
            base = f"/api/v1/workspaces/{ws['id']}/conversations/{conv['id']}/messages"

            for role in ("user", "assistant", "system"):
                res = await client.post(base, json={"role": role, "content": f"Message as {role}"})
                assert res.status_code == 201, f"Expected 201 for role={role!r}, got {res.status_code}"
    finally:
        db.close()
