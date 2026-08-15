"""SQLite Persistence and Migration Management for Cozy Corner.

Invariants:
- Uses standard library sqlite3.
- Enforces foreign keys, WAL mode, synchronous=NORMAL, and busy_timeout.
- Maintains schema_migrations table.
- Loads versioned .sql files from migrations directory.
- Reads schema_version directly from persisted migration state.
- Deterministic, idempotent migrations.
- Structured logging tagged with [sqlite].
"""

from __future__ import annotations

import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

logger = logging.getLogger("cozy_corner.sqlite")


class MigrationFile:
    def __init__(self, version: int, name: str, sql_content: str) -> None:
        self.version = version
        self.name = name
        self.sql_content = sql_content


def load_migrations_from_dir(migrations_dir: Path) -> list[MigrationFile]:
    """Scan and load SQL migration files ordered by integer version prefix."""
    if not migrations_dir.exists():
        return []

    migrations: list[MigrationFile] = []
    pattern = re.compile(r"^(\d+)_(.+)\.sql$")

    for file_path in sorted(migrations_dir.glob("*.sql")):
        match = pattern.match(file_path.name)
        if match:
            version = int(match.group(1))
            name = match.group(2)
            sql_content = file_path.read_text(encoding="utf-8")
            migrations.append(MigrationFile(version=version, name=name, sql_content=sql_content))

    migrations.sort(key=lambda m: m.version)
    return migrations


class DatabaseManager:
    """Manages SQLite connection lifecycle, pragmas, and schema migrations."""

    def __init__(self, db_path: Path, migrations_dir: Path | None = None) -> None:
        self.db_path = db_path
        if migrations_dir is not None:
            self.migrations_dir = migrations_dir
        else:
            self.migrations_dir = Path(__file__).resolve().parent.parent / "migrations"
        self._connection: sqlite3.Connection | None = None
        self._initialized: bool = False

    @property
    def is_initialized(self) -> bool:
        return self._initialized and self._connection is not None

    def get_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("Database is not initialized or connection is closed")
        return self._connection

    def initialize(self) -> int:
        """Open database connection, apply required pragmas, and run pending migrations.

        Returns:
            The current persisted schema version.
        """
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("[sqlite] Opening database connection at %s", self.db_path)

        conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=10.0,
            isolation_level=None,  # Autocommit mode for explicit transaction control
        )
        self._connection = conn

        # Configure essential pragmas
        self._configure_pragmas(conn)

        # Ensure schema_migrations table exists
        self._ensure_migrations_table(conn)

        # Run file-based migrations deterministically and idempotently
        self._apply_migrations(conn)

        version = self.get_schema_version()
        self._initialized = True
        logger.info("[sqlite] Database initialized successfully at schema version %d", version)
        return version

    def _configure_pragmas(self, conn: sqlite3.Connection) -> None:
        """Configure SQLite pragmas for local durability and concurrency."""
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA journal_mode = WAL;")
        cursor.execute("PRAGMA busy_timeout = 5000;")
        cursor.execute("PRAGMA synchronous = NORMAL;")
        cursor.close()

    def _ensure_migrations_table(self, conn: sqlite3.Connection) -> None:
        """Create the schema_migrations tracking table if it does not exist."""
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        cursor.close()

    def _apply_migrations(self, conn: sqlite3.Connection) -> None:
        """Apply any unapplied migrations from migration files in version order."""
        applied_versions = self._get_applied_migration_versions(conn)
        available_migrations = load_migrations_from_dir(self.migrations_dir)

        for migration in available_migrations:
            if migration.version not in applied_versions:
                logger.info("[sqlite] Applying migration v%d (%s)", migration.version, migration.name)
                cursor = conn.cursor()
                try:
                    cursor.executescript(migration.sql_content)
                    cursor.execute(
                        "INSERT INTO schema_migrations (version, name) VALUES (?, ?);",
                        (migration.version, migration.name),
                    )
                    logger.info("[sqlite] Migration v%d applied successfully", migration.version)
                except Exception as exc:
                    logger.error("[sqlite] Migration v%d failed: %s", migration.version, exc)
                    raise
                finally:
                    cursor.close()
            else:
                logger.debug("[sqlite] Migration v%d (%s) already applied", migration.version, migration.name)

    def _get_applied_migration_versions(self, conn: sqlite3.Connection) -> set[int]:
        cursor = conn.cursor()
        cursor.execute("SELECT version FROM schema_migrations ORDER BY version ASC;")
        rows = cursor.fetchall()
        cursor.close()
        return {row[0] for row in rows}

    def get_schema_version(self) -> int:
        """Query the current persisted schema version from the database."""
        if self._connection is None:
            return 0

        cursor = self._connection.cursor()
        cursor.execute("SELECT MAX(version) FROM schema_migrations;")
        row = cursor.fetchone()
        cursor.close()
        if row and row[0] is not None:
            return int(row[0])
        return 0

    def execute_query(self, query: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        """Helper to execute read query."""
        if self._connection is None:
            raise RuntimeError("Database connection is not open")
        cursor = self._connection.cursor()
        try:
            cursor.execute(query, params)
            return cursor.fetchall()
        finally:
            cursor.close()

    def close(self) -> None:
        """Close database connection and clean up resources."""
        if self._connection is not None:
            logger.info("[sqlite] Closing database connection")
            self._connection.close()
            self._connection = None
            self._initialized = False
