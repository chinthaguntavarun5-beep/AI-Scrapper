"""
Job sources (B-25 / FR-28, FR-29, FR-33, NFR-20). Exactly the five
verified-live boards, all keyless. Each `fetch_*` returns a list of
RawJobItem so scrapers/jobs.py has one uniform shape to work with.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import feedparser
import httpx

from src.net.http_client import BlockedError, RobotsDisallowedError, fetch
from src.observability.logger import get_logger, log_event
from src.resolution.role_family import normalize_role_family

logger = get_logger("sources.job_boards")


@dataclass
class RawJobItem:
    source_name: str
    company_raw: str
    title: str
    url: str
    date_raw: str | int | float | None
    is_remote: bool
    role_family_raw: str | None = None
    body_for_summary: str | None = None


# --- Remotive ---------------------------------------------------------
async def fetch_remotive(*, search: str = "machine learning", run_id: str | None = None) -> list[RawJobItem]:
    url = f"https://remotive.com/api/remote-jobs?search={search.replace(' ', '+')}"
    try:
        resp = await fetch(url, vertical="jobs", source_name="remotive", run_id=run_id)
    except (BlockedError, RobotsDisallowedError, httpx.HTTPError) as exc:
        log_event(logger, 30, "remotive_fetch_failed", error=str(exc))
        return []
    data = resp.json()
    out = []
    for job in data.get("jobs", []):
        out.append(RawJobItem(
            source_name="remotive", company_raw=job.get("company_name", ""), title=job.get("title", ""),
            url=job.get("url", ""), date_raw=job.get("publication_date"), is_remote=True,
            role_family_raw=job.get("category"),
        ))
    return out


# --- Arbeitnow (created_at is a Unix timestamp int -- distinct date-parser branch) --
async def fetch_arbeitnow(*, run_id: str | None = None) -> list[RawJobItem]:
    url = "https://www.arbeitnow.com/api/job-board-api"
    try:
        resp = await fetch(url, vertical="jobs", source_name="arbeitnow", run_id=run_id)
    except (BlockedError, RobotsDisallowedError, httpx.HTTPError) as exc:
        log_event(logger, 30, "arbeitnow_fetch_failed", error=str(exc))
        return []
    data = resp.json()
    out = []
    for job in data.get("data", []):
        out.append(RawJobItem(
            source_name="arbeitnow", company_raw=job.get("company_name", ""), title=job.get("title", ""),
            url=job.get("url", ""), date_raw=job.get("created_at"),  # <-- Unix epoch int branch
            is_remote=bool(job.get("remote", False)), role_family_raw=None,
        ))
    return out


# --- Jobicy (tag= returns HTTP 400 -- use industry=/geo=) ---------------
async def fetch_jobicy(*, industry: str = "engineering", count: int = 50, run_id: str | None = None) -> list[RawJobItem]:
    url = f"https://jobicy.com/api/v2/remote-jobs?count={count}&industry={industry}"
    try:
        resp = await fetch(url, vertical="jobs", source_name="jobicy", run_id=run_id)
    except (BlockedError, RobotsDisallowedError, httpx.HTTPError) as exc:
        log_event(logger, 30, "jobicy_fetch_failed", error=str(exc))
        return []
    data = resp.json()
    out = []
    for job in data.get("jobs", []):
        out.append(RawJobItem(
            source_name="jobicy", company_raw=job.get("companyName", ""), title=job.get("jobTitle", ""),
            url=job.get("url", ""), date_raw=job.get("pubDate"), is_remote=True,
            role_family_raw=job.get("jobIndustry", [None])[0] if job.get("jobIndustry") else None,
        ))
    return out


# --- HN Jobs (Algolia; job hits lack story_text -> title/url/created_at only) --
async def fetch_hn_jobs(*, run_id: str | None = None, limit: int = 30) -> list[RawJobItem]:
    url = "https://hn.algolia.com/api/v1/search_by_date?tags=job"
    try:
        resp = await fetch(url, vertical="jobs", source_name="hn_jobs", run_id=run_id)
    except (BlockedError, RobotsDisallowedError, httpx.HTTPError) as exc:
        log_event(logger, 30, "hn_jobs_fetch_failed", error=str(exc))
        return []
    data = resp.json()
    out = []
    for hit in data.get("hits", [])[:limit]:
        job_url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        out.append(RawJobItem(
            source_name="hn_jobs", company_raw=(hit.get("title") or "").split(" ")[0] or "Unknown",
            title=hit.get("title", ""), url=job_url, date_raw=hit.get("created_at"),
            is_remote=False, role_family_raw=None,
        ))
    return out


# --- We Work Remotely (known ~3 weeks stale -- kept deliberately, FR-29) ---
async def fetch_wwr(*, run_id: str | None = None) -> list[RawJobItem]:
    url = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
    try:
        resp = await fetch(url, vertical="jobs", source_name="we_work_remotely", run_id=run_id)
    except (BlockedError, RobotsDisallowedError, httpx.HTTPError) as exc:
        log_event(logger, 30, "wwr_fetch_failed", error=str(exc))
        return []
    parsed = feedparser.parse(resp.text)
    out = []
    for entry in parsed.entries:
        title = entry.get("title", "")
        company = title.split(":")[0].strip() if ":" in title else "Unknown"
        out.append(RawJobItem(
            source_name="we_work_remotely", company_raw=company, title=title, url=entry.get("link", ""),
            date_raw=entry.get("published"), is_remote=True, role_family_raw=None,
        ))
    return out


JOB_SOURCES = ("remotive", "arbeitnow", "jobicy", "hn_jobs", "we_work_remotely")
