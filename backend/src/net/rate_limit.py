"""
Rate limiting primitives (B-9 / FR-65). Three distinct budget models:
  1. per-domain concurrency semaphore + jitter (default, most sources)
  2. fixed pacing (arXiv: 1 req / 3s)
  3. cost-weighted token bucket (Product Hunt: 6250 points / 15 min)
"""
from __future__ import annotations

import asyncio
import random
import time

from src.config.settings import SETTINGS


class DomainSemaphore:
    """Per-domain asyncio.Semaphore with randomized delay jitter between requests."""

    def __init__(self, max_concurrency: int | None = None, jitter_range: tuple[float, float] = (0.1, 0.6)):
        self._max = max_concurrency or SETTINGS.max_concurrency_per_domain
        self._sems: dict[str, asyncio.Semaphore] = {}
        self._jitter_range = jitter_range

    def _sem(self, host: str) -> asyncio.Semaphore:
        if host not in self._sems:
            self._sems[host] = asyncio.Semaphore(self._max)
        return self._sems[host]

    async def acquire(self, host: str) -> None:
        await self._sem(host).acquire()
        await asyncio.sleep(random.uniform(*self._jitter_range))

    def release(self, host: str) -> None:
        self._sem(host).release()

    def guard(self, host: str):
        sem = self
        class _Ctx:
            async def __aenter__(self_inner):
                await sem.acquire(host)
                return self_inner

            async def __aexit__(self_inner, *exc):
                sem.release(host)
        return _Ctx()


class FixedPacer:
    """
    Enforces a minimum interval between requests globally for one source
    (e.g. arXiv: 1 req / 3s). A single asyncio.Lock serializes callers so
    concurrent tasks still respect the floor.
    """

    def __init__(self, min_interval_seconds: float):
        self._min_interval = min_interval_seconds
        self._lock = asyncio.Lock()
        self._last_request_monotonic: float | None = None

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._last_request_monotonic is not None:
                elapsed = now - self._last_request_monotonic
                remaining = self._min_interval - elapsed
                if remaining > 0:
                    await asyncio.sleep(remaining)
            self._last_request_monotonic = time.monotonic()


class CostWeightedTokenBucket:
    """
    Cost-weighted budget (Product Hunt: 6250 complexity points / 15 min).
    Request-count limiting is insufficient here -- callers spend `cost`
    points per call, not 1.
    """

    def __init__(self, capacity: float, refill_period_seconds: float):
        self._capacity = capacity
        self._tokens = capacity
        self._refill_period = refill_period_seconds
        self._refill_rate = capacity / refill_period_seconds  # tokens per second
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self._capacity, self._tokens + elapsed * self._refill_rate)
        self._last_refill = now

    async def spend(self, cost: float) -> None:
        while True:
            async with self._lock:
                self._refill()
                if self._tokens >= cost:
                    self._tokens -= cost
                    return
                deficit = cost - self._tokens
                wait_s = deficit / self._refill_rate
            await asyncio.sleep(min(wait_s, 5.0))

    @property
    def remaining(self) -> float:
        self._refill()
        return self._tokens
