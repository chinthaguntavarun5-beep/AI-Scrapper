"""
robots.txt gate (B-9 / FR-63 / FR-64). Checked before every fetch, per host,
honored by default. ROBOTS_OVERRIDE_HOSTS entries (parsed in
src/config/settings.py, which rejects justification-less entries at
config-load time) are logged on EVERY use, not just once.
"""
from __future__ import annotations

import urllib.robotparser as robotparser
from urllib.parse import urlsplit

import httpx

from src.config.settings import SETTINGS
from src.observability.logger import get_logger, log_event

logger = get_logger("net.robots")

_cache: dict[str, robotparser.RobotFileParser] = {}
_override_hosts = {o.host: o.justification for o in SETTINGS.robots_override_hosts}


async def _fetch_robots_txt(host: str, scheme: str = "https") -> robotparser.RobotFileParser:
    rp = robotparser.RobotFileParser()
    url = f"{scheme}://{host}/robots.txt"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url)
        if resp.status_code >= 400:
            rp.parse([])  # no robots.txt -> permissive default
        else:
            rp.parse(resp.text.splitlines())
    except httpx.HTTPError:
        rp.parse([])  # network failure -> fail open on parsing, but still call can_fetch conservatively
    return rp


async def is_allowed(url: str, *, user_agent: str = "*") -> tuple[bool, str]:
    """
    Returns (allowed, reason). If host is in ROBOTS_OVERRIDE_HOSTS, the
    override always wins but is logged with its justification on this call.
    """
    parts = urlsplit(url)
    host = parts.netloc.lower()

    if host in _override_hosts:
        justification = _override_hosts[host]
        log_event(
            logger, 20, "robots_override_used", host=host, url=url, justification=justification,
        )
        return True, f"override: {justification}"

    key = f"{parts.scheme}://{host}"
    rp = _cache.get(key)
    if rp is None:
        rp = await _fetch_robots_txt(host, parts.scheme or "https")
        _cache[key] = rp

    allowed = rp.can_fetch(user_agent, url)
    return allowed, "robots.txt"
