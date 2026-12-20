from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from fastapi import HTTPException

from app.core.config import settings


class TokenBucket:
    """Simple async token bucket for per-source / per-host rate limiting."""

    def __init__(self, rate_per_minute: int, burst: int | None = None):
        self.rate = max(1, rate_per_minute) / 60.0
        self.capacity = float(burst or max(1, min(rate_per_minute, 10)))
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: float = 1.0) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= tokens:
                    self.tokens -= tokens
                    return
                wait = (tokens - self.tokens) / self.rate
                await asyncio.sleep(min(max(wait, 0.01), 5.0))


@dataclass
class HostLimiter:
    concurrency: int = 2
    semaphores: dict[str, asyncio.Semaphore] = field(default_factory=dict)

    def for_host(self, host: str) -> asyncio.Semaphore:
        if host not in self.semaphores:
            self.semaphores[host] = asyncio.Semaphore(self.concurrency)
        return self.semaphores[host]


class AuthRateLimiter:
    """In-memory sliding window limiter for auth endpoints (per IP + per email)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, *, limit: int = 10, window_seconds: int = 60) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] < now - window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(status_code=429, detail="Too many attempts. Please try again shortly.")
        hits.append(now)

    def reset(self) -> None:
        self._hits.clear()


auth_rate_limiter = AuthRateLimiter()
