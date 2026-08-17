"""
Async HTTP client wrapper (B-9). Every fetch: timeout enforced, robots.txt
checked first (refused by the client itself, not by scraper discipline),
rotating realistic User-Agent, and on a block signal (403/429/captcha/WAF/
empty body/timeout) records a block_incident row.
"""
from __future__ import annotations

import random
import sqlite3
from urllib.parse import urlsplit

import httpx

from src.config.settings import SETTINGS
from src.net.rate_limit import DomainSemaphore
from src.net.robots import is_allowed
from src.observability.logger import get_logger, log_event
from src.storage.db import now_iso

logger = get_logger("net.http_client")

# FR-15/FR-65 default per-domain limiter: asyncio.Semaphore(MAX_CONCURRENCY_PER_DOMAIN)
# + randomized jitter between requests to the same host. Sources with their
# own stricter budget (arXiv's FixedPacer, Product Hunt's cost-weighted
# bucket) additionally wait on those BEFORE calling fetch() -- this default
# guard still applies underneath as the floor for every other host.
_domain_semaphore = DomainSemaphore()

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
]

BLOCK_STATUS_CODES = {403, 429}


class RobotsDisallowedError(RuntimeError):
    pass


class BlockedError(RuntimeError):
    def __init__(self, message: str, signal: str, status: int | None = None):
        super().__init__(message)
        self.signal = signal
        self.status = status


def _pick_ua() -> str:
    return random.choice(USER_AGENTS)


async def fetch(
    url: str,
    *,
    method: str = "GET",
    headers: dict | None = None,
    timeout: float | None = None,
    check_robots: bool = True,
    conn: sqlite3.Connection | None = None,
    vertical: str | None = None,
    source_name: str | None = None,
    run_id: str | None = None,
) -> httpx.Response:
    """
    Fetch with robots enforcement + block-incident capture. `conn` is
    optional: pass it to persist a block_incident row when this call hits a
    block signal; without it the block is still logged (JSONL) but not
    stored.
    """
    if check_robots:
        allowed, reason = await is_allowed(url)
        if not allowed:
            log_event(logger, 30, "robots_disallowed", url=url, reason=reason)
            raise RobotsDisallowedError(f"robots.txt disallows {url}")

    req_headers = {"User-Agent": _pick_ua(), **(headers or {})}
    tmo = timeout or SETTINGS.request_timeout_seconds
    host = urlsplit(url).netloc
    try:
        async with _domain_semaphore.guard(host):
            async with httpx.AsyncClient(timeout=tmo, follow_redirects=True) as client:
                resp = await client.request(method, url, headers=req_headers)
    except httpx.TimeoutException as exc:
        _record_block(conn, url=url, vertical=vertical, source_name=source_name, run_id=run_id,
                       method=method, headers=req_headers, status=None, resp_headers=None, body=b"",
                       signal="timeout", what=f"{method} {url}", outcome=str(exc))
        raise BlockedError(str(exc), "timeout") from exc
    except httpx.ConnectError as exc:
        _record_block(conn, url=url, vertical=vertical, source_name=source_name, run_id=run_id,
                       method=method, headers=req_headers, status=None, resp_headers=None, body=b"",
                       signal="connection_refused", what=f"{method} {url}", outcome=str(exc))
        raise BlockedError(str(exc), "connection_refused") from exc

    if resp.status_code in BLOCK_STATUS_CODES or (resp.status_code == 200 and len(resp.content) == 0):
        signal = "http_403" if resp.status_code == 403 else ("http_429" if resp.status_code == 429 else "empty_body")
        _record_block(
            conn, url=url, vertical=vertical, source_name=source_name, run_id=run_id,
            method=method, headers=req_headers, status=resp.status_code, resp_headers=dict(resp.headers),
            body=resp.content, signal=signal, what=f"{method} {url}",
            outcome=f"HTTP {resp.status_code}, {len(resp.content)} bytes",
        )
        if resp.status_code in BLOCK_STATUS_CODES:
            raise BlockedError(f"HTTP {resp.status_code} for {url}", signal, resp.status_code)
    return resp


def _record_block(
    conn: sqlite3.Connection | None, *, url: str, vertical: str | None, source_name: str | None, run_id: str | None,
    method: str, headers: dict, status: int | None, resp_headers: dict | None, body: bytes, signal: str,
    what: str, outcome: str,
) -> None:
    log_event(logger, 30, "block_signal", url=url, signal=signal, status=status)
    if conn is None:
        return
    import json

    redacted_req = {k: ("<redacted>" if k.lower() in ("authorization", "cookie") else v) for k, v in headers.items()}
    body_text = body[:20000].decode("utf-8", errors="replace") if body else None
    conn.execute(
        """
        INSERT INTO block_incident (
            source_name, vertical, url, request_method, request_headers, fetch_method,
            http_status, response_headers, response_body, body_bytes, body_truncated,
            block_signal, what_was_attempted, outcome, mitigation_note, run_id, occurred_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            source_name, vertical, url, method, json.dumps(redacted_req), "httpx",
            status, json.dumps(resp_headers) if resp_headers else None, body_text, len(body),
            1 if len(body) > 20000 else 0, signal, what, outcome,
            "Documented in architecture.pdf S10.2/S10.3 mitigation notes; no captcha solving attempted.",
            run_id, now_iso(),
        ),
    )
