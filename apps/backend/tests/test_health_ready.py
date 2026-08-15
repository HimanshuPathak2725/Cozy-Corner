"""Unit and integration tests for FastAPI /health, /ready, SQLite persistence, and CORS.

Tests cover:
1. /health returns 200 with status='alive'
2. /ready returns 503 before initialization
3. /ready returns 200 with database='connected' and persisted schema_version after initialization
4. schema_version comes directly from persisted SQLite database state
5. Initial schema tables (workspaces, app_metadata) are actually created
6. Migrations are idempotent and safe to re-run
7. SQLite database can be reopened with persisted state preserved
8. Exact-origin CORS allows the configured renderer origin
9. Disallowed origin is rejected by CORS
10. Wildcard CORS is strictly rejected during configuration
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import BackendConfig, validate_renderer_origin
from app.database import DatabaseManager
from app.main import app, create_app


@pytest.mark.asyncio
async def test_health_endpoint_liveness():
    """Verify /health returns HTTP 200 with status alive without requiring database initialization."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data == {"status": "alive"}


@pytest.mark.asyncio
async def test_ready_endpoint_before_initialization():
    """Verify /ready returns HTTP 503 when the application database is not initialized."""
    app.state.is_ready = False
    app.state.db_manager = None

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/ready")
        assert response.status_code == 503
        data = response.json()
        assert data == {"status": "not_ready"}


@pytest.mark.asyncio
async def test_ready_endpoint_after_initialization(tmp_path: Path):
    """Verify /ready returns HTTP 200 with connected database and actual schema version."""
    db_file = tmp_path / "test_workspace.db"
    db_manager = DatabaseManager(db_file)
    persisted_version = db_manager.initialize()

    app.state.db_manager = db_manager
    app.state.is_ready = True

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/ready")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "ready"
            assert data["database"] == "connected"
            assert data["schema_version"] == persisted_version
            assert data["schema_version"] >= 2
    finally:
        db_manager.close()
        app.state.is_ready = False
        app.state.db_manager = None


def test_sqlite_schema_and_version_persistence(tmp_path: Path):
    """Verify schema_version is queried directly from persisted SQLite table and initial tables exist."""
    db_file = tmp_path / "schema_test.db"
    db_manager = DatabaseManager(db_file)

    assert not db_file.exists()
    version = db_manager.initialize()
    assert version >= 2
    assert db_file.exists()

    raw_conn = sqlite3.connect(str(db_file))
    cursor = raw_conn.cursor()

    cursor.execute("SELECT version, name FROM schema_migrations ORDER BY version;")
    migrations = cursor.fetchall()
    assert len(migrations) >= 2
    assert migrations[0][0] == 1
    assert migrations[1][0] == 2

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='workspaces';")
    assert cursor.fetchone() is not None

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='app_metadata';")
    assert cursor.fetchone() is not None

    cursor.execute("PRAGMA journal_mode;")
    journal_mode = cursor.fetchone()[0]
    assert journal_mode.lower() == "wal"

    raw_conn.close()
    db_manager.close()


def test_sqlite_migration_idempotence(tmp_path: Path):
    """Verify migration is idempotent and running initialize() multiple times does not duplicate or fail."""
    db_file = tmp_path / "idempotence_test.db"
    db_manager = DatabaseManager(db_file)

    version_1 = db_manager.initialize()
    assert version_1 >= 2

    db_manager.execute_query(
        "INSERT INTO workspaces (id, name) VALUES (?, ?);",
        ("ws-test-1", "Test Workspace"),
    )

    db_manager.close()

    db_manager_2 = DatabaseManager(db_file)
    version_2 = db_manager_2.initialize()
    assert version_2 == version_1

    rows = db_manager_2.execute_query("SELECT id, name FROM workspaces WHERE id = ?;", ("ws-test-1",))
    assert len(rows) == 1
    assert rows[0] == ("ws-test-1", "Test Workspace")

    db_manager_2.close()


def test_sqlite_reopen_and_persistence(tmp_path: Path):
    """Verify closing the database and reopening preserves application data and migration version."""
    db_file = tmp_path / "reopen_test.db"

    db1 = DatabaseManager(db_file)
    v1 = db1.initialize()
    assert v1 >= 2
    db1.execute_query(
        "INSERT INTO app_metadata (key, value) VALUES (?, ?);",
        ("installed_version", "0.1.0"),
    )
    db1.close()

    db2 = DatabaseManager(db_file)
    v2 = db2.initialize()
    assert v2 == v1
    rows = db2.execute_query("SELECT value FROM app_metadata WHERE key = ?;", ("installed_version",))
    assert len(rows) == 1
    assert rows[0][0] == "0.1.0"
    db2.close()


@pytest.mark.asyncio
async def test_exact_origin_cors_allowed():
    """Verify that requests from the exact configured renderer origin receive proper CORS headers."""
    allowed_origin = "http://127.0.0.1:3000"
    cors_config = BackendConfig(host="127.0.0.1", port=8000, renderer_origin=allowed_origin)
    cors_app = create_app(cors_config)

    async with AsyncClient(transport=ASGITransport(app=cors_app), base_url="http://test") as client:
        # Preflight OPTIONS request
        options_res = await client.options(
            "/health",
            headers={
                "Origin": allowed_origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert options_res.status_code == 200
        assert options_res.headers.get("access-control-allow-origin") == allowed_origin

        # Actual GET request
        get_res = await client.get("/health", headers={"Origin": allowed_origin})
        assert get_res.status_code == 200
        assert get_res.headers.get("access-control-allow-origin") == allowed_origin


@pytest.mark.asyncio
async def test_disallowed_origin_cors_rejected():
    """Verify that requests from non-allowed origins do NOT receive CORS allow headers."""
    allowed_origin = "http://127.0.0.1:3000"
    cors_config = BackendConfig(host="127.0.0.1", port=8000, renderer_origin=allowed_origin)
    cors_app = create_app(cors_config)

    disallowed_origin = "http://evil.com"
    async with AsyncClient(transport=ASGITransport(app=cors_app), base_url="http://test") as client:
        res = await client.get("/health", headers={"Origin": disallowed_origin})
        assert res.status_code == 200
        # CORS middleware does not attach access-control-allow-origin for unauthorized origins
        assert "access-control-allow-origin" not in res.headers


def test_wildcard_cors_rejected():
    """Verify that wildcard origins are rejected during configuration validation."""
    with pytest.raises(ValueError, match="Wildcard CORS origins are strictly forbidden"):
        validate_renderer_origin("*")

    with pytest.raises(ValueError, match="Wildcard CORS origins are strictly forbidden"):
        validate_renderer_origin("http://*.localhost")

    with pytest.raises(ValueError, match="Renderer origin must be loopback"):
        validate_renderer_origin("https://external-site.com")
