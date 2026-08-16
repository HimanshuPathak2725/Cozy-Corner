"""Repositories implementing scoped persistence access.

Invariants:
- WorkspaceRepository exposes exactly two methods: create() and list().
- ConversationRepository exposes exactly two methods: create() and list_by_workspace().
- UUID4 generation occurs entirely on backend during create() methods.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.database import DatabaseManager


class WorkspaceRepository:
    """Repository managing workspace records in SQLite."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db_manager = db_manager

    def create(self, name: str) -> dict[str, Any]:
        """Create and persist a new workspace with a backend-generated UUID4."""
        conn = self.db_manager.get_connection()
        workspace_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE;")
            cursor.execute(
                "INSERT INTO workspaces (id, name, created_at, updated_at) VALUES (?, ?, ?, ?);",
                (workspace_id, name, now, now),
            )
            cursor.execute("COMMIT;")
        except Exception:
            cursor.execute("ROLLBACK;")
            raise
        finally:
            cursor.close()

        return {
            "id": workspace_id,
            "name": name,
            "created_at": now,
            "updated_at": now,
        }

    def list(self) -> list[dict[str, Any]]:
        """Retrieve all persisted workspaces ordered by creation time."""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT id, name, created_at, updated_at FROM workspaces ORDER BY created_at ASC;")
            rows = cursor.fetchall()
            return [
                {
                    "id": row[0],
                    "name": row[1],
                    "created_at": str(row[2]),
                    "updated_at": str(row[3]),
                }
                for row in rows
            ]
        finally:
            cursor.close()


class ConversationRepository:
    """Repository managing conversation records in SQLite."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db_manager = db_manager

    def create(self, workspace_id: str, title: str) -> dict[str, Any]:
        """Create and persist a new conversation with a backend-generated UUID4."""
        conn = self.db_manager.get_connection()
        conversation_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE;")
            cursor.execute(
                """
                INSERT INTO conversations (id, workspace_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (conversation_id, workspace_id, title, now, now),
            )
            cursor.execute("COMMIT;")
        except Exception:
            cursor.execute("ROLLBACK;")
            raise
        finally:
            cursor.close()

        return {
            "id": conversation_id,
            "workspace_id": workspace_id,
            "title": title,
            "created_at": now,
            "updated_at": now,
        }

    def list_by_workspace(self, workspace_id: str) -> list[dict[str, Any]]:
        """Retrieve conversations for a workspace ordered by creation time."""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT id, workspace_id, title, created_at, updated_at
                FROM conversations
                WHERE workspace_id = ?
                ORDER BY created_at ASC;
                """,
                (workspace_id,),
            )
            rows = cursor.fetchall()
            return [
                {
                    "id": row[0],
                    "workspace_id": row[1],
                    "title": row[2],
                    "created_at": str(row[3]),
                    "updated_at": str(row[4]),
                }
                for row in rows
            ]
        finally:
            cursor.close()
