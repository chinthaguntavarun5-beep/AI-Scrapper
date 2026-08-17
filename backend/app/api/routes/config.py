"""B-43-adjacent: effective non-secret config + credential presence booleans
only -- values are never rendered (NFR-21)."""
from __future__ import annotations

from fastapi import APIRouter

from src.config.settings import SETTINGS, activation_report

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("")
def get_config() -> dict:
    report = activation_report(SETTINGS)
    return {
        "llm_chain": report["llm_chain_rungs"],
        "llm_rungs_active": report["llm_rungs_active"],
        "credentials": report["credentials"],
        "product_hunt_active": report["product_hunt_active"],
        "github_star_mode": report["github_star_mode"],
        "sheets_export_active": report["sheets_export_active"],
        "robots_overrides": report["robots_overrides"],
        "discovery_workers": report["discovery_workers"],
        "extraction_workers": report["extraction_workers"],
        "max_concurrency_per_domain": report["max_concurrency_per_domain"],
        "news_excerpt_chars": SETTINGS.news_excerpt_chars,
        "request_timeout_seconds": SETTINGS.request_timeout_seconds,
        "env_loaded_from_dotenv": report["env_loaded_from_dotenv"],
    }
