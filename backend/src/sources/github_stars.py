"""
GitHub star enrichment (B-11b / FR-18, FR-19, FR-20, FR-21). Works
unauthenticated at 60 req/hr; uses GITHUB_TOKEN when present (5000/hr).
Honors rate-limit headers rather than assuming budgets.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from src.config.settings import SETTINGS
from src.net.rate_limit import CostWeightedTokenBucket
from src.observability.logger import get_logger, log_event
from src.storage.db import now_iso

logger = get_logger("sources.github_stars")

GITHUB_API = "https://api.github.com"

# Unauthenticated: 60/hr. Authenticated: 5000/hr. Model both as a simple
# request-count bucket refilling continuously over the hour window.
_bucket: CostWeightedTokenBucket | None = None


def _get_bucket() -> CostWeightedTokenBucket:
    global _bucket
    if _bucket is None:
        capacity = 5000 if SETTINGS.github_token else 60
        _bucket = CostWeightedTokenBucket(capacity=capacity, refill_period_seconds=3600)
    return _bucket


@dataclass
class GithubStars:
    owner: str
    repo: str
    stargazers_count: int
    collected_at: str


def parse_owner_repo(github_url: str) -> tuple[str, str] | None:
    m = re.search(r"github\.com/([^/]+)/([^/#?]+)", github_url)
    if not m:
        return None
    owner, repo = m.group(1), m.group(2).removesuffix(".git")
    return owner, repo


async def fetch_live_stars(owner: str, repo: str) -> GithubStars | None:
    bucket = _get_bucket()
    await bucket.spend(1)

    headers = {"Accept": "application/vnd.github+json"}
    if SETTINGS.github_token:
        headers["Authorization"] = f"Bearer {SETTINGS.github_token}"

    url = f"{GITHUB_API}/repos/{owner}/{repo}"
    async with httpx.AsyncClient(timeout=SETTINGS.request_timeout_seconds) as client:
        resp = await client.get(url, headers=headers)

    remaining = resp.headers.get("x-ratelimit-remaining")
    reset = resp.headers.get("x-ratelimit-reset")
    log_event(logger, 20, "github_star_fetch", owner=owner, repo=repo, status=resp.status_code,
              rate_remaining=remaining, rate_reset=reset)

    if resp.status_code == 404:
        return None
    if resp.status_code == 403 and remaining == "0":
        log_event(logger, 30, "github_rate_limited", owner=owner, repo=repo, reset=reset)
        return None
    resp.raise_for_status()
    data = resp.json()
    return GithubStars(owner=owner, repo=repo, stargazers_count=data.get("stargazers_count", 0), collected_at=now_iso())


def log_staleness_delta(*, github_url: str, cached: int | None, live: int) -> None:
    if cached is None:
        return
    delta = live - cached
    log_event(
        logger, 20, "github_stars_staleness_delta", github_url=github_url,
        cached=cached, live=live, delta=delta,
    )
