"""
Single configuration layer (B-2).

Loads every env var from `.env` (via python-dotenv) plus process environment.
All run scale (concurrency, pagination breadth, worker counts, per-source
enable/disable, run limits) is configuration -- never a code edit (FR-93).

No secret is ever logged or rendered (NFR-21) -- see `activation_report()`,
which reports presence/absence only, never values.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load .env once, at import time, without overriding real process env vars.
_ENV_LOADED = load_dotenv(override=False)

BACKEND_ROOT = Path(__file__).resolve().parents[2]  # backend/
DEFAULT_DB_PATH = BACKEND_ROOT / "var" / "aig.db"
DEFAULT_RAW_DOC_ROOT = BACKEND_ROOT / "var" / "raw"
DEFAULT_LOG_PATH = BACKEND_ROOT / "logs" / "pipeline.log"

DEFAULT_LLM_CHAIN = (
    "gemini:gemini-2.5-flash,gemini:gemini-2.5-flash-lite,"
    "groq:llama-3.3-70b-versatile,groq:llama-3.1-8b-instant,openrouter:auto-free"
)

# The one documented, justified robots override this build needs out of the
# box (FR-64, D-1-adjacent): export.arxiv.org/robots.txt is `Disallow: /`,
# but arXiv separately publishes API Terms of Use explicitly sanctioning
# programmatic access to /api/query at <=1 req/3s. This default only applies
# when the operator has not set ROBOTS_OVERRIDE_HOSTS themselves; it is
# still routed through the same mandatory-justification parser and logged
# on every use, exactly like an operator-supplied entry.
DEFAULT_ROBOTS_OVERRIDE_HOSTS = (
    "export.arxiv.org|arXiv API Terms of Use (https://info.arxiv.org/help/api/tou.html) "
    "explicitly sanction programmatic access to /api/query at <=1 req/3s, "
    "despite export.arxiv.org/robots.txt disallowing all paths."
)


class ConfigError(ValueError):
    """Raised when config fails to load (e.g. a robots override with no justification)."""


def _get_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _get_int(name: str, default: int) -> int:
    v = os.environ.get(name)
    if v is None or v == "":
        return default
    try:
        return int(v)
    except ValueError:
        raise ConfigError(f"{name} must be an integer, got {v!r}")


@dataclass(frozen=True)
class RobotsOverride:
    host: str
    justification: str


def _parse_robots_overrides(raw: str) -> tuple[RobotsOverride, ...]:
    """
    ROBOTS_OVERRIDE_HOSTS format: semicolon-separated entries of
    `host|justification`. An entry with an empty/missing justification is a
    hard config-load error (FR-64) -- this is not something a scraper may
    silently work around.
    """
    raw = (raw or "").strip()
    if not raw:
        return ()
    out: list[RobotsOverride] = []
    for entry in raw.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split("|", 1)
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            raise ConfigError(
                f"ROBOTS_OVERRIDE_HOSTS entry {entry!r} is missing a mandatory "
                "justification. Expected 'host|justification'."
            )
        out.append(RobotsOverride(host=parts[0].strip(), justification=parts[1].strip()))
    return tuple(out)


@dataclass(frozen=True)
class Settings:
    # --- LLM ---
    llm_chain: str
    gemini_api_key: str | None
    groq_api_key: str | None
    openrouter_api_key: str | None
    deepseek_api_key: str | None

    # --- GitHub ---
    github_token: str | None

    # --- Product Hunt ---
    product_hunt_token: str | None

    # --- Google Sheets ---
    google_service_account_json: str | None
    google_sheet_id: str | None

    # --- scraper tuning ---
    max_concurrency_per_domain: int
    request_timeout_seconds: int
    discovery_workers: int
    extraction_workers: int
    robots_override_hosts: tuple[RobotsOverride, ...]

    # --- export tuning ---
    news_excerpt_chars: int

    # --- misc ---
    db_path: str
    raw_document_root: str
    log_path: str
    raw_inline_max_bytes: int

    def credential_report(self) -> dict[str, bool]:
        """Presence-only report -- never renders a value (NFR-21)."""
        return {
            "GEMINI_API_KEY": bool(self.gemini_api_key),
            "GROQ_API_KEY": bool(self.groq_api_key),
            "OPENROUTER_API_KEY": bool(self.openrouter_api_key),
            "DEEPSEEK_API_KEY": bool(self.deepseek_api_key),
            "GITHUB_TOKEN": bool(self.github_token),
            "PRODUCT_HUNT_TOKEN": bool(self.product_hunt_token),
            "GOOGLE_SERVICE_ACCOUNT_JSON": bool(self.google_service_account_json),
            "GOOGLE_SHEET_ID": bool(self.google_sheet_id),
        }


def load_settings() -> Settings:
    return Settings(
        llm_chain=os.environ.get("LLM_CHAIN", "").strip() or DEFAULT_LLM_CHAIN,
        gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
        groq_api_key=os.environ.get("GROQ_API_KEY") or None,
        openrouter_api_key=os.environ.get("OPENROUTER_API_KEY") or None,
        deepseek_api_key=os.environ.get("DEEPSEEK_API_KEY") or None,
        github_token=os.environ.get("GITHUB_TOKEN") or None,
        product_hunt_token=os.environ.get("PRODUCT_HUNT_TOKEN") or None,
        google_service_account_json=os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON") or None,
        google_sheet_id=os.environ.get("GOOGLE_SHEET_ID") or None,
        max_concurrency_per_domain=_get_int("MAX_CONCURRENCY_PER_DOMAIN", 8),
        request_timeout_seconds=_get_int("REQUEST_TIMEOUT_SECONDS", 30),
        discovery_workers=_get_int("DISCOVERY_WORKERS", 2),
        extraction_workers=_get_int("EXTRACTION_WORKERS", 4),
        robots_override_hosts=_parse_robots_overrides(
            os.environ.get("ROBOTS_OVERRIDE_HOSTS", "") or DEFAULT_ROBOTS_OVERRIDE_HOSTS
        ),
        news_excerpt_chars=_get_int("NEWS_EXCERPT_CHARS", 1000),
        db_path=os.environ.get("AIG_DB_PATH") or str(DEFAULT_DB_PATH),
        raw_document_root=os.environ.get("AIG_RAW_DOC_ROOT") or str(DEFAULT_RAW_DOC_ROOT),
        log_path=os.environ.get("AIG_LOG_PATH") or str(DEFAULT_LOG_PATH),
        raw_inline_max_bytes=_get_int("RAW_INLINE_MAX_BYTES", 1024 * 1024),
    )


# Module-level singleton -- built at import time so `from src.config.settings
# import SETTINGS` is the common access pattern. Raises ConfigError loudly at
# import time if ROBOTS_OVERRIDE_HOSTS is malformed (fail fast, per FR-64).
SETTINGS = load_settings()


def activation_report(settings: Settings | None = None) -> dict:
    """
    FR-94 / UF-1: report exactly which sources/providers are active vs.
    skipped for missing credentials. Booting with an empty .env must not
    crash and must produce this honestly.
    """
    s = settings or SETTINGS
    creds = s.credential_report()
    chain_rungs = [r.strip() for r in s.llm_chain.split(",") if r.strip()]
    return {
        "env_loaded_from_dotenv": _ENV_LOADED,
        "credentials": creds,
        "llm_chain_rungs": chain_rungs,
        "llm_rungs_active": [
            r for r in chain_rungs
            if (r.startswith("gemini:") and creds["GEMINI_API_KEY"])
            or (r.startswith("groq:") and creds["GROQ_API_KEY"])
            or (r.startswith("openrouter:"))  # openrouter:auto-free needs no key
            or (r.startswith("openai_compat:"))
        ],
        "product_hunt_active": creds["PRODUCT_HUNT_TOKEN"],
        "github_star_mode": "authenticated (5000/hr)" if creds["GITHUB_TOKEN"] else "unauthenticated (60/hr)",
        "sheets_export_active": creds["GOOGLE_SERVICE_ACCOUNT_JSON"] and creds["GOOGLE_SHEET_ID"],
        "robots_overrides": [
            {"host": o.host, "justification": o.justification} for o in s.robots_override_hosts
        ],
        "discovery_workers": s.discovery_workers,
        "extraction_workers": s.extraction_workers,
        "max_concurrency_per_domain": s.max_concurrency_per_domain,
    }
