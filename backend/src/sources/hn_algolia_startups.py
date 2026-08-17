"""
HN Algolia YC-tagged posts (B-27 / FR-9 -- the startups fallback, wired
from the start, not reactively). "Launch HN:" / "YC" tagged story search.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.net.http_client import fetch
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.hn_algolia_startups")

HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"


@dataclass
class HnStartupItem:
    title: str
    url: str
    created_at: str


async def fetch_yc_tagged_posts(*, query: str = "YC", limit: int = 30, run_id: str | None = None) -> list[HnStartupItem]:
    url = f"{HN_ALGOLIA_URL}?query={query}&tags=story&hitsPerPage={limit}"
    resp = await fetch(url, vertical="startups", source_name="hn_algolia", run_id=run_id)
    log_event(logger, 20, "hn_algolia_startups_request", status=resp.status_code)
    data = resp.json()
    out = []
    for hit in data.get("hits", []):
        story_url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        out.append(HnStartupItem(title=hit.get("title", ""), url=story_url, created_at=hit.get("created_at", "")))
    return out
