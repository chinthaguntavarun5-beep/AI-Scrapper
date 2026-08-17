"""
futuretools.io adapter (B-28 / FR-11). Discovery via sitemap.xml only (no
pagination crawl); never requests /go/, /admin/, /api/, /auth/. Pricing
label parsed deterministically from the page's own `<dt>Pricing</dt><dd>`
field (never the LLM) -- see src/pricing/rules.py FUTURETOOLS_LABEL_MAP,
confirmed live against real tool pages.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.net.http_client import fetch
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.futuretools")

SITEMAP_INDEX_URL = "https://www.futuretools.io/sitemap.xml"
DISALLOWED_PATH_PREFIXES = ("/go/", "/admin/", "/api/", "/auth/")

_PRICING_RE = re.compile(r'<dt class="text-muted-foreground">Pricing</dt><dd><div[^>]*>([^<]+)</div></dd>')
_TITLE_RE = re.compile(r'<h1[^>]*>([^<]+)</h1>')


@dataclass
class FutureToolItem:
    url: str
    title: str
    pricing_label: str | None


async def fetch_tool_urls(*, run_id: str | None = None, max_tools: int = 60) -> list[str]:
    """Walks the sitemap index -> tools-N.xml shards, returns tool detail URLs (bounded by max_tools)."""
    resp = await fetch(SITEMAP_INDEX_URL, vertical="products", source_name="futuretools", run_id=run_id)
    shard_urls = re.findall(r"<loc>(.*?)</loc>", resp.text)
    tool_shards = [u for u in shard_urls if "/sitemaps/tools-" in u]

    urls: list[str] = []
    for shard in tool_shards:
        if len(urls) >= max_tools:
            break
        shard_resp = await fetch(shard, vertical="products", source_name="futuretools", run_id=run_id)
        found = re.findall(r"<loc>(.*?)</loc>", shard_resp.text)
        for u in found:
            if any(p in u for p in DISALLOWED_PATH_PREFIXES):
                continue  # never request disallowed paths
            urls.append(u)
            if len(urls) >= max_tools:
                break
    log_event(logger, 20, "futuretools_sitemap_discovered", count=len(urls))
    return urls


async def fetch_tool_detail(url: str, *, run_id: str | None = None) -> FutureToolItem | None:
    if any(p in url for p in DISALLOWED_PATH_PREFIXES):
        return None
    resp = await fetch(url, vertical="products", source_name="futuretools", run_id=run_id)
    m_price = _PRICING_RE.search(resp.text)
    m_title = _TITLE_RE.search(resp.text)
    title = m_title.group(1).strip() if m_title else url.rsplit("/", 1)[-1]
    return FutureToolItem(url=url, title=title, pricing_label=m_price.group(1).strip() if m_price else None)
