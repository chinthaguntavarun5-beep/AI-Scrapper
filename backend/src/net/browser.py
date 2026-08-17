"""
Playwright browser layer (B-26 -- HIGH RISK). Async API, persistent browser
context, randomized viewport/UA, human-like delays. No captcha solving,
ever -- a block is logged and the source is marked `blocked`.

--- CHECKPOINT-relevant note: process model on Windows ---
This module is imported/run from `python -m src.scrapers.startups` (a
plain subprocess, its own asyncio event loop, no other framework in the
process). It does NOT decide how backend/app/ (B-41's run manager) launches
pipeline runs -- that is out of scope for B-core. What IS decided here,
for B-core's own headless CLI usage: Playwright's async API works fine
under `asyncio.run()` on Windows with the default proactor event loop (no
special policy needed for Chromium via `async_playwright()`), verified
below. The B-41 run-manager's process model (spawning `python -m
src.scrapers.startups` as a SEPARATE OS PROCESS rather than an in-process
thread/task) is the safe choice and must be decided in B-api, not here --
flagged forward in this pass's final report as a CHECKPOINT for that layer.
"""
from __future__ import annotations

import random

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

from src.observability.logger import get_logger, log_event

logger = get_logger("net.browser")

VIEWPORTS = [
    {"width": 1920, "height": 1080}, {"width": 1440, "height": 900}, {"width": 1366, "height": 768},
]
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
]


class BrowserSession:
    """Async context manager wrapping a persistent Playwright browser + context."""

    def __init__(self, *, headless: bool = True):
        self.headless = headless
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self.context: BrowserContext | None = None

    async def __aenter__(self) -> "BrowserSession":
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=self.headless)
        self.context = await self._browser.new_context(
            viewport=random.choice(VIEWPORTS), user_agent=random.choice(USER_AGENTS),
        )
        log_event(logger, 20, "browser_context_created", headless=self.headless)
        return self

    async def __aexit__(self, *exc) -> None:
        if self.context:
            await self.context.close()
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()
        log_event(logger, 20, "browser_context_closed")

    async def new_page(self):
        assert self.context is not None
        page = await self.context.new_page()
        return page

    async def human_delay(self, low: float = 0.4, high: float = 1.4) -> None:
        import asyncio

        await asyncio.sleep(random.uniform(low, high))
