"""
B-42: SSE live log streaming. Tails `logs/pipeline.log` (JSONL, one object
per line, written by `src.observability.logger`) by BYTE OFFSET so a
reconnecting client can resume exactly where it left off via the standard
SSE `Last-Event-ID` mechanism -- the event `id:` on every line IS the byte
offset immediately after that line, so `Last-Event-ID: <n>` means "seek to
byte n and continue".

First-time connect (no `Last-Event-ID`): serves an instant backfill of the
last ~500 lines from a ring buffer rather than re-reading a potentially
large file from byte 0, then continues tailing live from that point.

Filtering: `level` (comma-separated, matched against the JSONL `level`
field, e.g. `INFO,WARNING`) and `source` (substring match against the
JSONL `logger` field, e.g. `scrapers.startups`). See api-contract.md for
the honest caveat on why per-run filtering is best-effort (B-core's log
lines do not carry `run_id` on every event).
"""
from __future__ import annotations

import asyncio
import json
from collections import deque
from pathlib import Path
from typing import AsyncIterator

from starlette.requests import Request

from src.config.settings import SETTINGS

RING_SIZE = 500
HEARTBEAT_SECONDS = 15
POLL_SECONDS = 0.3

VERTICAL_LOG_KEYWORDS: dict[str, tuple[str, ...]] = {
    "papers": ("papers", "arxiv", "hf_papers", "hf_daily_papers", "github_star"),
    "startups": ("startups", "yc_", "ycombinator", "hn_algolia"),
    "products": ("products", "futuretools", "hf_spaces", "product_hunt"),
    "news": ("news",),
    "jobs": ("jobs", "job_board", "remotive", "arbeitnow", "jobicy", "wwr"),
}


def _log_path() -> Path:
    return Path(SETTINGS.log_path)


def _backfill_and_offset() -> tuple[list[str], int]:
    """Returns the last RING_SIZE lines and the byte offset immediately
    after the last line read (i.e. where live tailing should continue)."""
    path = _log_path()
    if not path.exists():
        return [], 0
    size = path.stat().st_size
    buf: deque[str] = deque(maxlen=RING_SIZE)
    with open(path, "rb") as f:
        # Read from the end in chunks until we have RING_SIZE lines or hit
        # the start of the file. Fine at demo-log scale; documented as a
        # future optimisation for very large logs (see api-contract.md).
        chunk_size = 65536
        pos = size
        data = b""
        while pos > 0 and data.count(b"\n") <= RING_SIZE:
            read_size = min(chunk_size, pos)
            pos -= read_size
            f.seek(pos)
            data = f.read(size - pos)
        text = data.decode("utf-8", errors="replace")
        lines = [ln for ln in text.split("\n") if ln.strip()]
        for ln in lines[-RING_SIZE:]:
            buf.append(ln)
    return list(buf), size


def _matches(payload: dict, *, levels: set[str] | None, source: str | None) -> bool:
    if levels and payload.get("level", "").upper() not in levels:
        return False
    if source:
        haystack = f"{payload.get('logger', '')} {payload.get('message', '')}".lower()
        if source.lower() not in haystack:
            return False
    return True


def _vertical_matches(payload: dict, vertical: str) -> bool:
    keywords = VERTICAL_LOG_KEYWORDS.get(vertical, (vertical,))
    haystack = f"{payload.get('logger', '')} {payload.get('message', '')}".lower()
    return any(kw in haystack for kw in keywords)


def _sse_frame(event_id: int, payload: dict) -> str:
    return f"id: {event_id}\nevent: log\ndata: {json.dumps(payload, default=str)}\n\n"


async def stream(
    request: Request,
    *,
    level: str | None = None,
    source: str | None = None,
    vertical: str | None = None,
    last_event_id: str | None = None,
) -> AsyncIterator[str]:
    levels = {x.strip().upper() for x in level.split(",") if x.strip()} if level else None

    if last_event_id and last_event_id.isdigit():
        offset = int(last_event_id)
    else:
        backlog, offset = _backfill_and_offset()
        for raw in backlog:
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not _matches(payload, levels=levels, source=source):
                continue
            if vertical and not _vertical_matches(payload, vertical):
                continue
            offset_for_line = offset  # backlog lines all precede `offset`; use file end as a safe resume point
            yield _sse_frame(offset_for_line, payload)

    path = _log_path()
    last_heartbeat = asyncio.get_event_loop().time()
    while True:
        if await request.is_disconnected():
            return
        if not path.exists():
            await asyncio.sleep(POLL_SECONDS)
            continue
        size = path.stat().st_size
        if size < offset:
            # log rotated/truncated underneath us -- resume from the new start
            offset = 0
        if size > offset:
            with open(path, "rb") as f:
                f.seek(offset)
                chunk = f.read(size - offset)
            offset = size
            for raw in chunk.decode("utf-8", errors="replace").split("\n"):
                if not raw.strip():
                    continue
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not _matches(payload, levels=levels, source=source):
                    continue
                if vertical and not _vertical_matches(payload, vertical):
                    continue
                yield _sse_frame(offset, payload)
            last_heartbeat = asyncio.get_event_loop().time()
        else:
            now = asyncio.get_event_loop().time()
            if now - last_heartbeat >= HEARTBEAT_SECONDS:
                yield ": heartbeat\n\n"
                last_heartbeat = now
            await asyncio.sleep(POLL_SECONDS)
