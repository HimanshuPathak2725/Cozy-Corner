"""Workspace repository implementing persistence access.

Invariants:
- Exactly two methods: create() and list().
- UUID4 generation occurs entirely on backend during create().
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
