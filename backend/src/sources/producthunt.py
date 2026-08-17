"""
Product Hunt GraphQL adapter (B-28 / FR-10). Cost-weighted budget: 6250
complexity points / 15 min (CostWeightedTokenBucket, NOT request-count).
Degrades gracefully (skip, log, continue) when PRODUCT_HUNT_TOKEN is absent
-- never fakes rows (FR-94).
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from src.config.settings import SETTINGS
from src.net.rate_limit import CostWeightedTokenBucket
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.producthunt")

PH_GRAPHQL_URL = "https://api.producthunt.com/v2/api/graphql"
_bucket = CostWeightedTokenBucket(capacity=6250, refill_period_seconds=15 * 60)

QUERY = """
query GetPosts($first: Int!) {
  posts(order: NEWEST, first: $first) {
    edges {
      node {
        id
        name
        tagline
        url
        website
        createdAt
      }
    }
  }
}
"""
ESTIMATED_QUERY_COST = 50  # conservative per-request estimate for this shape


@dataclass
class ProductHuntPost:
    id: str
    name: str
    tagline: str
    url: str
    website: str | None
    created_at: str


def is_configured() -> bool:
    return bool(SETTINGS.product_hunt_token)


async def fetch_posts(*, first: int = 20) -> list[ProductHuntPost]:
    if not is_configured():
        log_event(logger, 20, "product_hunt_skipped_no_token")
        return []

    await _bucket.spend(ESTIMATED_QUERY_COST)
    headers = {"Authorization": f"Bearer {SETTINGS.product_hunt_token}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=SETTINGS.request_timeout_seconds) as client:
        resp = await client.post(PH_GRAPHQL_URL, headers=headers, json={"query": QUERY, "variables": {"first": first}})

    if resp.status_code == 429:
        log_event(logger, 30, "product_hunt_rate_limited")
        return []
    resp.raise_for_status()
    data = resp.json()
    edges = data.get("data", {}).get("posts", {}).get("edges", [])
    out = []
    for edge in edges:
        node = edge["node"]
        out.append(ProductHuntPost(
            id=node["id"], name=node["name"], tagline=node.get("tagline", ""), url=node["url"],
            website=node.get("website"), created_at=node.get("createdAt", ""),
        ))
    log_event(logger, 20, "product_hunt_fetched", count=len(out))
    return out
