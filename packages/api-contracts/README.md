# @cozy-corner/api-contracts

This package represents the future workspace boundary where TypeScript contracts and API clients generated from FastAPI OpenAPI schemas will reside.

In accordance with Phase 2 frozen architectural rules:
- FastAPI / Pydantic / OpenAPI is the authoritative source of truth.
- Manually duplicated TypeScript contract files are intentionally avoided.
