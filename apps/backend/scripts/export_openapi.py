"""Export OpenAPI specification from FastAPI application to packages/api-contracts/openapi.json.

Deterministic network-free export.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

# Ensure backend app is importable
repo_root = Path(__file__).resolve().parent.parent.parent.parent
backend_dir = repo_root / "apps" / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.main import app


def export_openapi() -> None:
    contracts_dir = repo_root / "packages" / "api-contracts"
    contracts_dir.mkdir(parents=True, exist_ok=True)
    target_file = contracts_dir / "openapi.json"

    openapi_schema = app.openapi()
    # Write formatted JSON deterministically
    with open(target_file, "w", encoding="utf-8") as f:
        json.dump(openapi_schema, f, indent=2, sort_keys=True)
        f.write("\n")

    print(f"[openapi] Exported OpenAPI specification to {target_file}")


if __name__ == "__main__":
    export_openapi()
