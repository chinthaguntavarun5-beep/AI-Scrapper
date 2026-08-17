"""
Date normalization module (B-20 / FR-31..FR-35, FR-39 -- pure, network-free,
deterministic). Takes an explicit `scraped_at` parameter -- NEVER calls
utcnow() internally -- so every result is reproducible and testable.
Returns tz-aware UTC datetimes plus a `date_confidence` classification.

"No baseline yet" heuristic-gap decision (see freshness/window.py docstring
for the full statement): this module's heuristic branch is a pure function
of its inputs (scrape time + "was it seen in the last completed crawl?"
boolean) -- it has NO knowledge of whether a prior completed crawl exists.
That decision -- whether to even CALL the heuristic branch when there is no
prior baseline -- is made one layer up, in freshness/window.py, per
schema.md S5.2's explicit instruction that "no baseline yet" must not be
treated as a freshness signal.
"""
from __future__ import annotations

import email.utils
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

DateConfidence = Literal["confirmed", "heuristic"]


@dataclass
class ParsedDate:
    dt: datetime  # tz-aware UTC
    confidence: DateConfidence
    branch: str  # which parser branch resolved it, for logging/testing


class DateParseError(ValueError):
    pass


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# --- branch 1: ISO 8601 -------------------------------------------------
_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")


def parse_iso8601(raw: str) -> ParsedDate | None:
    raw = raw.strip()
    if not _ISO_RE.match(raw):
        return None
    normalized = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    return ParsedDate(dt=_to_utc(dt), confidence="confirmed", branch="iso8601")


# --- branch 2: RFC 2822 --------------------------------------------------
def parse_rfc2822(raw: str) -> ParsedDate | None:
    raw = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if dt is None:
        return None
    return ParsedDate(dt=_to_utc(dt), confidence="confirmed", branch="rfc2822")


# --- branch 3: Unix epoch integer (Arbeitnow) ----------------------------
def parse_unix_epoch(raw: int | float | str) -> ParsedDate | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    # Heuristic: treat > 10**12 as milliseconds, else seconds.
    if value > 10**12:
        value = value / 1000.0
    try:
        dt = datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return ParsedDate(dt=dt, confidence="confirmed", branch="unix_epoch")


# --- branch 4: relative strings -------------------------------------------
_RELATIVE_RE = re.compile(
    r"^(?P<num>\d+)\s*(?P<unit>second|sec|minute|min|hour|hr|day|d|week|w)s?\s*ago$", re.IGNORECASE
)
_UNIT_SECONDS = {
    "second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600,
    "day": 86400, "d": 86400, "week": 604800, "w": 604800,
}


def parse_relative(raw: str, *, scraped_at: datetime) -> ParsedDate | None:
    text = raw.strip().lower()
    scraped_at = _to_utc(scraped_at)

    if text in ("just now", "now", "moments ago"):
        return ParsedDate(dt=scraped_at, confidence="confirmed", branch="relative")
    if text == "yesterday":
        return ParsedDate(dt=scraped_at - timedelta(days=1), confidence="confirmed", branch="relative")
    if text == "today":
        return ParsedDate(dt=scraped_at, confidence="confirmed", branch="relative")

    m = _RELATIVE_RE.match(text)
    if m:
        num = int(m.group("num"))
        unit = m.group("unit").lower()
        seconds = _UNIT_SECONDS.get(unit)
        if seconds is None:
            return None
        return ParsedDate(dt=scraped_at - timedelta(seconds=num * seconds), confidence="confirmed", branch="relative")

    return None


# --- branch 5: <meta> tags -------------------------------------------------
META_DATE_PROPERTIES = (
    "article:published_time", "og:published_time", "datePublished", "date",
    "article:modified_time",
)


def parse_meta_tags(meta: dict[str, str]) -> ParsedDate | None:
    for prop in META_DATE_PROPERTIES:
        value = meta.get(prop)
        if not value:
            continue
        result = parse_iso8601(value) or parse_rfc2822(value)
        if result:
            return ParsedDate(dt=result.dt, confidence="confirmed", branch=f"meta:{prop}")
    return None


# --- branch 6: documented heuristic fallback ("new since last completed crawl") ---
def heuristic_new_since_last_crawl(*, scraped_at: datetime) -> ParsedDate:
    """
    FR-34: "not seen in the last completed crawl of this listing page" as a
    proxy for "new". The CALLER (freshness/window.py) is responsible for
    only invoking this when a valid prior-completed-crawl baseline exists --
    see that module's docstring for the "no baseline yet" handling.
    """
    return ParsedDate(dt=_to_utc(scraped_at), confidence="heuristic", branch="heuristic_listing_diff")


# --- unified entry point ---------------------------------------------------
def parse_date(
    raw: str | int | float | None, *, scraped_at: datetime, meta: dict[str, str] | None = None,
) -> ParsedDate | None:
    """Tries explicit branches in order; returns None if nothing matched (caller decides fallback)."""
    if raw is None:
        if meta:
            return parse_meta_tags(meta)
        return None
    if isinstance(raw, (int, float)):
        return parse_unix_epoch(raw)

    raw_str = str(raw).strip()
    if not raw_str:
        return None

    for parser in (parse_iso8601, parse_rfc2822):
        result = parser(raw_str)
        if result:
            return result

    if raw_str.isdigit() or re.match(r"^\d+\.\d+$", raw_str):
        result = parse_unix_epoch(raw_str)
        if result:
            return result

    result = parse_relative(raw_str, scraped_at=scraped_at)
    if result:
        return result

    if meta:
        result = parse_meta_tags(meta)
        if result:
            return result

    return None
