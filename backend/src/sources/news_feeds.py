"""
News sources (B-23 / FR-26, FR-27). Exactly the five verified-live feeds.
VentureBeat AI is deliberately excluded -- verified live and dropped for
staleness (FR-27); it must never appear in this list.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

import feedparser
import httpx

from src.net.extract import extract_full_text
from src.net.http_client import BlockedError, RobotsDisallowedError, fetch
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.news_feeds")


@dataclass
class NewsFeedSource:
    source_name: str
    feed_url: str
    has_full_text_in_feed: bool  # content:encoded present


NEWS_FEEDS: list[NewsFeedSource] = [
    NewsFeedSource("techcrunch_ai", "https://techcrunch.com/category/artificial-intelligence/feed/", False),
    NewsFeedSource("the_decoder", "https://the-decoder.com/feed/", False),
    NewsFeedSource("marktechpost", "https://www.marktechpost.com/feed/", True),
    NewsFeedSource("mit_tech_review", "https://www.technologyreview.com/feed/", True),
    NewsFeedSource("huggingface_blog", "https://huggingface.co/blog/feed.xml", False),
]

# Verified live 2026-08-16: lastBuildDate current but newest article
# 2026-05-19 (~3 months stale). REJECTED per FR-27 -- intentionally never
# added to NEWS_FEEDS above. Kept here only as a documented rejection note
# for README generation (B-37), never fetched.
REJECTED_SOURCES = {
    "venturebeat_ai": {
        "feed_url": "https://venturebeat.com/category/ai/feed/",
        "reason": "verified live 2026-08-16: lastBuildDate current but newest article dated 2026-05-19 (~3 months stale)",
    }
}


@dataclass
class RawFeedItem:
    title: str
    link: str
    published_raw: str | None
    content_encoded: str | None
    description: str | None


async def fetch_feed_items(source: NewsFeedSource, *, run_id: str | None = None) -> list[RawFeedItem]:
    try:
        resp = await fetch(source.feed_url, vertical="news", source_name=source.source_name, run_id=run_id)
    except (BlockedError, RobotsDisallowedError) as exc:
        log_event(logger, 30, "news_feed_fetch_blocked", source=source.source_name, error=str(exc))
        return []
    except httpx.HTTPError as exc:
        log_event(logger, 30, "news_feed_fetch_error", source=source.source_name, error=str(exc))
        return []

    parsed = feedparser.parse(resp.text)
    items: list[RawFeedItem] = []
    for entry in parsed.entries:
        content_encoded = None
        if "content" in entry and entry.content:
            content_encoded = entry.content[0].get("value")
        items.append(
            RawFeedItem(
                title=" ".join(entry.get("title", "").split()),
                link=entry.get("link", ""),
                published_raw=entry.get("published") or entry.get("updated"),
                content_encoded=content_encoded,
                description=entry.get("summary"),
            )
        )
    return items


async def fetch_article_html(url: str, *, source_name: str, run_id: str | None = None) -> str | None:
    try:
        resp = await fetch(url, vertical="news", source_name=source_name, run_id=run_id)
        return resp.text
    except (BlockedError, RobotsDisallowedError, httpx.HTTPError) as exc:
        log_event(logger, 30, "news_article_fetch_failed", url=url, error=str(exc))
        return None


def resolve_full_text(item: RawFeedItem) -> str | None:
    """Feed-provided full text when present (2 sources); else per-article fetch + extractor."""
    if item.content_encoded:
        from bs4 import BeautifulSoup

        return BeautifulSoup(item.content_encoded, "lxml").get_text(separator="\n").strip()
    return None


def host_of(url: str) -> str:
    return urlsplit(url).netloc
