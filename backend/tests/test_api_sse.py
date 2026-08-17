"""
B-42: SSE format + resume semantics.

Tested by driving `app.services.log_stream.stream()` directly rather than
through a full HTTP round-trip: it is an infinite generator by design (it
only stops on client disconnect or a real heartbeat), and the installed
`starlette.testclient` bridge (httpx-over-ASGI, itself flagged deprecated
by Starlette) buffers a streaming response until it completes rather than
yielding chunks incrementally, so exercising it through TestClient would
hang instead of proving anything. Live end-to-end SSE streaming (backfill,
live-tail, filtering, and Last-Event-ID resume) was verified manually
against a running server with `curl -N` during this build pass -- see the
handoff report.
"""
from __future__ import annotations

import json

import pytest


class _FakeRequest:
    """Disconnects after `disconnect_after` polls -- bounds the otherwise-
    infinite tailing loop for the test."""

    def __init__(self, disconnect_after: int = 1):
        self._n = 0
        self._disconnect_after = disconnect_after

    async def is_disconnected(self) -> bool:
        self._n += 1
        return self._n > self._disconnect_after


def _write_lines(log_path, lines: list[dict]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")


@pytest.fixture()
def log_path(tmp_path):
    from src.config.settings import SETTINGS

    p = tmp_path / "pipeline.log"
    original = SETTINGS.log_path
    object.__setattr__(SETTINGS, "log_path", str(p))
    try:
        yield p
    finally:
        object.__setattr__(SETTINGS, "log_path", original)


@pytest.mark.asyncio
async def test_backfill_yields_existing_lines_with_ids(log_path):
    from app.services import log_stream

    _write_lines(log_path, [
        {"ts": "2026-01-01T00:00:00.000Z", "level": "INFO", "logger": "aig.scrapers.papers", "message": "hello"},
        {"ts": "2026-01-01T00:00:01.000Z", "level": "ERROR", "logger": "aig.scrapers.papers", "message": "boom"},
    ])
    frames = []
    async for frame in log_stream.stream(_FakeRequest(disconnect_after=1)):
        frames.append(frame)
    joined = "".join(frames)
    assert "id: " in joined
    assert "event: log" in joined
    assert '"message": "hello"' in joined
    assert '"message": "boom"' in joined


@pytest.mark.asyncio
async def test_level_filter_excludes_non_matching_lines(log_path):
    from app.services import log_stream

    _write_lines(log_path, [
        {"ts": "2026-01-01T00:00:00.000Z", "level": "INFO", "logger": "x", "message": "info-line"},
        {"ts": "2026-01-01T00:00:01.000Z", "level": "ERROR", "logger": "x", "message": "error-line"},
    ])
    frames = []
    async for frame in log_stream.stream(_FakeRequest(disconnect_after=1), level="ERROR"):
        frames.append(frame)
    joined = "".join(frames)
    assert "error-line" in joined
    assert "info-line" not in joined


@pytest.mark.asyncio
async def test_last_event_id_resume_skips_backlog(log_path):
    from app.services import log_stream

    _write_lines(log_path, [
        {"ts": "2026-01-01T00:00:00.000Z", "level": "INFO", "logger": "x", "message": "old-line"},
    ])
    resume_offset = str(log_path.stat().st_size)

    frames = []
    async for frame in log_stream.stream(_FakeRequest(disconnect_after=1), last_event_id=resume_offset):
        frames.append(frame)
    assert not frames  # nothing new past the resume offset -- no replay of the old line

    _write_lines(log_path, [
        {"ts": "2026-01-01T00:00:02.000Z", "level": "INFO", "logger": "x", "message": "new-line"},
    ])
    frames2 = []
    async for frame in log_stream.stream(_FakeRequest(disconnect_after=1), last_event_id=resume_offset):
        frames2.append(frame)
    joined = "".join(frames2)
    assert "new-line" in joined
    assert "old-line" not in joined


@pytest.mark.asyncio
async def test_vertical_scoped_events_endpoint_filters_by_keyword(log_path):
    from app.services import log_stream

    _write_lines(log_path, [
        {"ts": "2026-01-01T00:00:00.000Z", "level": "INFO", "logger": "aig.scrapers.startups", "message": "yc_discovery_enqueued"},
        {"ts": "2026-01-01T00:00:01.000Z", "level": "INFO", "logger": "aig.scrapers.papers", "message": "papers_run_complete"},
    ])
    frames = []
    async for frame in log_stream.stream(_FakeRequest(disconnect_after=1), vertical="startups"):
        frames.append(frame)
    joined = "".join(frames)
    assert "yc_discovery_enqueued" in joined
    assert "papers_run_complete" not in joined
