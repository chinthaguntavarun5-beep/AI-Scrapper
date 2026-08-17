"""
YC startups source (B-27 / FR-8 -- HIGH RISK, the discovery/extraction
showcase). robots.txt disallows `/companies?*`; bare `/companies` and
`/companies/{slug}` are allowed. Discovery: Playwright loads bare
`/companies`, infinite-scrolls, harvests `/companies/{slug}` hrefs into the
work queue. Extraction: plain async httpx against the allowed detail pages.
No request may EVER be issued to a `/companies?...` URL.
"""
from __future__ import annotations

import re

from src.net.browser import BrowserSession
from src.net.http_client import fetch
from src.observability.logger import get_logger, log_event

logger = get_logger("sources.yc")

YC_COMPANIES_URL = "https://www.ycombinator.com/companies"
_SLUG_RE = re.compile(r"^/companies/([a-zA-Z0-9\-]+)$")


def assert_never_faceted(url: str) -> None:
    """Hard guard: never let a `/companies?...` URL reach any fetch call."""
    if "/companies?" in url:
        raise RuntimeError(f"REFUSED: YC robots.txt disallows /companies?* -- got {url}")


async def discover_company_slugs(*, max_scroll_rounds: int = 12, target_count: int = 60, headless: bool = True) -> list[str]:
    """
    Loads bare /companies, infinite-scrolls up to max_scroll_rounds or until
    target_count hrefs are harvested (whichever first) -- bounded by config
    so a short harvest never masquerades as complete (B-27 risk note).
    Returns absolute detail-page URLs, never faceted/paginated ones.
    """
    assert_never_faceted(YC_COMPANIES_URL)
    urls: set[str] = set()
    async with BrowserSession(headless=headless) as session:
        page = await session.new_page()
        await page.goto(YC_COMPANIES_URL, timeout=30000)
        await session.human_delay()

        for round_i in range(max_scroll_rounds):
            hrefs = await page.eval_on_selector_all("a[href^='/companies/']", "els => els.map(e => e.getAttribute('href'))")
            for href in hrefs:
                if href and _SLUG_RE.match(href) and "?" not in href:
                    urls.add(f"https://www.ycombinator.com{href}")
            log_event(logger, 20, "yc_scroll_round", round=round_i, harvested_so_far=len(urls))
            if len(urls) >= target_count:
                break
            await page.mouse.wheel(0, 3000)
            await session.human_delay(0.6, 1.6)

    log_event(logger, 20, "yc_discovery_complete", total_harvested=len(urls), rounds_used=round_i + 1,
              complete=len(urls) >= target_count)
    return sorted(urls)


async def fetch_company_detail_html(url: str, *, run_id: str | None = None) -> str | None:
    assert_never_faceted(url)
    resp = await fetch(url, vertical="startups", source_name="ycombinator", run_id=run_id)
    return resp.text if resp.status_code == 200 else None


_NAME_RE = re.compile(r'<h1[^>]*class="[^"]*"[^>]*>([^<]+)</h1>')
_EMPLOYEE_COUNT_RE = re.compile(r'(\d[\d,]*)\+?\s*employees', re.IGNORECASE)


def parse_company_detail(html: str, url: str) -> dict:
    """Deterministic parse of the YC detail page -- employeeCount only when explicitly stated (OQ-9), never LLM-inferred."""
    name_match = _NAME_RE.search(html)
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    name = name_match.group(1).strip() if name_match else slug.replace("-", " ").title()

    employee_count = None
    emp_match = _EMPLOYEE_COUNT_RE.search(html)
    if emp_match:
        try:
            employee_count = int(emp_match.group(1).replace(",", ""))
        except ValueError:
            employee_count = None

    return {"entityName_raw": name, "employeeCount": employee_count}
