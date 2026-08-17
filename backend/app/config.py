"""
B-40: API-layer configuration -- host/bind/CORS only. All pipeline
configuration (concurrency, credentials, tuning) stays owned by
`src.config.settings`; this module never duplicates it (single source of
truth). Read from the SAME `.env` that B-core already wrote (python-dotenv
is loaded as a side effect of importing `src.config.settings`, which this
module imports first).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

# Importing src.config.settings triggers python-dotenv's load_dotenv(), so
# the same .env file backs both layers. No second .env is created (per
# instructions).
from src.config.settings import SETTINGS  # noqa: F401  (import for the dotenv side effect + reuse)


@dataclass(frozen=True)
class ApiSettings:
    host: str
    port: int
    cors_origins: list[str]
    log_level: str


def _get_list(name: str, default: str) -> list[str]:
    raw = os.environ.get(name, default)
    return [x.strip() for x in raw.split(",") if x.strip()]


def load_api_settings() -> ApiSettings:
    return ApiSettings(
        # NFR-22: binds to localhost only by default -- run-control endpoints
        # trigger process execution and must never be exposed publicly.
        host=os.environ.get("AIG_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("AIG_API_PORT", "8000") or "8000"),
        # Permissive CORS: v1 is single-tenant, no auth, and the frontend is a
        # separate later build against this same-host API.
        cors_origins=_get_list("AIG_API_CORS_ORIGINS", "*"),
        log_level=os.environ.get("AIG_API_LOG_LEVEL", "INFO"),
    )


API_SETTINGS = load_api_settings()
