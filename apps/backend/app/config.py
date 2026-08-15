"""Configuration management for Cozy Corner backend service.

Configuration ownership:
- The backend accepts an explicit database path via CLI argument (--db-path) or environment variable (COZY_CORNER_DATABASE_PATH).
- The backend accepts an explicit renderer origin via CLI argument (--renderer-origin) or environment variable (COZY_RENDERER_ORIGIN).
- Electron determines the OS user-data directory in desktop runtime and supplies the resolved path.
- Electron determines the exact renderer origin and supplies it for CORS configuration.
- The backend never guesses the desktop application data directory.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlparse
from pydantic import BaseModel, Field


class BackendConfig(BaseModel):
    """Runtime configuration for the FastAPI service."""

    host: str = Field(default="127.0.0.1", description="Binding host (strictly 127.0.0.1)")
    port: int = Field(default=8000, description="Binding port")
    db_path: str = Field(
        default="",
        description="Explicit filesystem path to the SQLite database file",
    )
    renderer_origin: str = Field(
        default="",
        description="Exact allowed CORS renderer origin (e.g. http://127.0.0.1:3000)",
    )

    def get_resolved_db_path(self) -> Path:
        """Resolve and validate the configured database path."""
        if not self.db_path:
            # Fallback for standalone development when neither env nor CLI flag was passed
            env_override = os.environ.get("COZY_CORNER_DATABASE_PATH")
            if env_override:
                path = Path(env_override)
            else:
                # Default development fallback
                path = Path(__file__).resolve().parent.parent / "dev_cozy_workspace.db"
        else:
            path = Path(self.db_path)

        return path.resolve()


def validate_renderer_origin(origin: str) -> str:
    """Validate that the renderer origin is a valid loopback HTTP origin without wildcards."""
    if not origin:
        return ""

    if origin == "*" or "*" in origin:
        raise ValueError("Wildcard CORS origins are strictly forbidden")

    parsed = urlparse(origin)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Invalid renderer origin scheme: {parsed.scheme}")

    hostname = parsed.hostname
    if hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(f"Renderer origin must be loopback (127.0.0.1 or localhost), got {hostname}")

    if not parsed.port and parsed.scheme == "http":
        # e.g. http://127.0.0.1 without port
        return f"{parsed.scheme}://{hostname}"

    port_str = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{hostname}{port_str}"


def load_config(args: list[str] | None = None) -> BackendConfig:
    """Load configuration from environment variables and CLI arguments."""
    parser = argparse.ArgumentParser(description="Cozy Corner FastAPI Backend Service")
    parser.add_argument(
        "--host",
        default=os.environ.get("COZY_BACKEND_HOST", "127.0.0.1"),
        help="Host to bind to (must be loopback)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("COZY_BACKEND_PORT", "8000")),
        help="Port to bind to",
    )
    parser.add_argument(
        "--db-path",
        default=os.environ.get("COZY_CORNER_DATABASE_PATH", ""),
        help="Explicit path to SQLite database",
    )
    parser.add_argument(
        "--renderer-origin",
        default=os.environ.get("COZY_RENDERER_ORIGIN", ""),
        help="Exact allowed CORS renderer origin (e.g. http://127.0.0.1:3000)",
    )

    # In uvicorn / pytest environments, sys.argv might contain runner flags, parse only known args
    parsed, _ = parser.parse_known_args(args if args is not None else sys.argv[1:])

    # Strict security validation: loopback only
    host = parsed.host
    if host in ("0.0.0.0", "::"):
        raise ValueError("Cozy Corner backend must bind only to loopback (127.0.0.1), never 0.0.0.0")

    # Validate and normalize renderer origin
    validated_origin = validate_renderer_origin(parsed.renderer_origin)

    return BackendConfig(
        host=host,
        port=parsed.port,
        db_path=parsed.db_path,
        renderer_origin=validated_origin,
    )
