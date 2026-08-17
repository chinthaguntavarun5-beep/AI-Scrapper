"""
arXiv API adapter (B-10 / FR-16). Used INSTEAD of scraping arXiv HTML.
Paced at <=1 req/3s via FixedPacer. Requires the FR-64 justified robots
override for export.arxiv.org (see src/config/settings.py DEFAULT_ROBOTS_OVERRIDE_HOSTS).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

import feedparser
import httpx

from src.net.http_client import fetch
from src.net.rate_limit import FixedPacer
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.arxiv")

ARXIV_API_URL = "http://export.arxiv.org/api/query"
DEFAULT_CATEGORIES = ("cs.AI", "cs.LG", "cs.CL", "cs.CV")

_pacer = FixedPacer(min_interval_seconds=3.0)


@dataclass
class ArxivPaper:
    arxiv_id: str
    title: str
    authors: list[str]
    paper_url: str
    published_date: datetime
    summary: str


def _clean_arxiv_id(entry_id: str) -> str:
    # entry.id looks like "http://arxiv.org/abs/2508.01234v1"
    m = re.search(r"abs/([^v]+)", entry_id)
    return m.group(1) if m else entry_id


async def fetch_papers(
    *, categories: tuple[str, ...] = DEFAULT_CATEGORIES, max_results: int = 50, start: int = 0,
    run_id: str | None = None,
) -> list[ArxivPaper]:
    """One paced request per call -- callers page by incrementing `start`."""
    cat_query = "+OR+".join(f"cat:{c}" for c in categories)
    params = {
        "search_query": cat_query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "start": str(start),
        "max_results": str(max_results),
    }
    query_string = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"{ARXIV_API_URL}?{query_string}"

    await _pacer.wait()
    resp = await fetch(url, vertical="papers", source_name="arxiv", run_id=run_id, check_robots=True)
    log_event(logger, 20, "arxiv_request", url=url, status=resp.status_code)

    parsed = feedparser.parse(resp.text)
    out: list[ArxivPaper] = []
    for entry in parsed.entries:
        arxiv_id = _clean_arxiv_id(entry.get("id", ""))
        authors = [a.get("name", "") for a in entry.get("authors", [])] or [entry.get("author", "")]
        authors = [a for a in authors if a]
        published_raw = entry.get("published") or entry.get("updated")
        published_date = _parse_arxiv_date(published_raw)
        paper_url = f"https://arxiv.org/abs/{arxiv_id}"
        out.append(
            ArxivPaper(
                arxiv_id=arxiv_id,
                title=" ".join(entry.get("title", "").split()),
                authors=authors,
                paper_url=paper_url,
                published_date=published_date,
                summary=" ".join(entry.get("summary", "").split()),
            )
        )
    return out


def _parse_arxiv_date(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    import email.utils

    # arXiv gives ISO 8601 e.g. 2026-08-14T17:00:00Z
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass
    parsed = email.utils.parsedate_to_datetime(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
