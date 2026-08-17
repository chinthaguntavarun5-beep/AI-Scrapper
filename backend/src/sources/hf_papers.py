"""
Hugging Face daily_papers adapter (B-11 / FR-17). Replaces the dead
paperswithcode.com. huggingface.co/robots.txt is `Allow: /` -- no override
needed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from src.net.http_client import fetch
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.hf_papers")

HF_DAILY_PAPERS_URL = "https://huggingface.co/api/daily_papers"


@dataclass
class HfPaper:
    arxiv_id: str
    title: str
    authors: list[str]
    published_date: datetime
    summary: str
    upvotes: int | None
    github_repo: str | None
    github_stars_cached: int | None


async def fetch_daily_papers(*, limit: int = 50, run_id: str | None = None) -> list[HfPaper]:
    url = f"{HF_DAILY_PAPERS_URL}?limit={limit}"
    resp = await fetch(url, vertical="papers", source_name="huggingface_daily_papers", run_id=run_id)
    log_event(logger, 20, "hf_daily_papers_request", url=url, status=resp.status_code)
    data = resp.json()

    out: list[HfPaper] = []
    for item in data:
        paper = item.get("paper", item)
        arxiv_id = paper.get("id") or item.get("id")
        if not arxiv_id:
            continue
        authors_raw = paper.get("authors") or []
        authors = []
        for a in authors_raw:
            if isinstance(a, dict):
                authors.append(a.get("name", ""))
            elif isinstance(a, str):
                authors.append(a)
        authors = [a for a in authors if a]

        published_raw = paper.get("publishedAt") or item.get("publishedAt")
        published_date = _parse_iso(published_raw)

        github_repo = paper.get("githubRepo") or item.get("githubRepo")
        github_stars = paper.get("githubStars") if "githubStars" in paper else item.get("githubStars")

        out.append(
            HfPaper(
                arxiv_id=arxiv_id,
                title=paper.get("title", "").strip(),
                authors=authors,
                published_date=published_date,
                summary=(paper.get("summary") or "").strip(),
                upvotes=paper.get("upvotes"),
                github_repo=github_repo,
                github_stars_cached=github_stars,
            )
        )
    return out


def _parse_iso(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)
