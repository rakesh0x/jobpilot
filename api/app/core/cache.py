from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import ensure_utc, utcnow
from app.models import HttpCache


def cache_key(provider: str, request: Any) -> str:
    payload = json.dumps({"provider": provider, "request": request}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class HttpCacheStore:
    """`http_cache` table access for connectors (raw provider responses, TTL-bounded)."""

    def __init__(self, session_factory):
        self._session_factory = session_factory

    async def get(self, provider: str, request: Any, key: str | None = None) -> Any | None:
        k = key or cache_key(provider, request)
        async with self._session_factory() as session:
            row = await session.get(HttpCache, k)
            if row is None:
                return None
            fetched = ensure_utc(row.fetched_at)
            if fetched is None or fetched + timedelta(seconds=row.ttl_seconds) < utcnow():
                return None
            return row.response

    async def put(
        self,
        provider: str,
        request: Any,
        response: Any,
        ttl_seconds: int = 86_400,
        key: str | None = None,
    ) -> str:
        k = key or cache_key(provider, request)
        async with self._session_factory() as session:
            row = await session.get(HttpCache, k)
            if row is None:
                row = HttpCache(key=k, provider=provider, response=response, fetched_at=utcnow(), ttl_seconds=ttl_seconds)
                session.add(row)
            else:
                row.provider = provider
                row.response = response
                row.fetched_at = utcnow()
                row.ttl_seconds = ttl_seconds
            await session.commit()
        return k


async def purge_http_cache(session: AsyncSession) -> int:
    now = utcnow()
    rows = (await session.execute(select(HttpCache))).scalars().all()
    removed = 0
    for row in rows:
        fetched = ensure_utc(row.fetched_at) or now
        if fetched + timedelta(seconds=row.ttl_seconds) < now or fetched < now - timedelta(days=7):
            await session.delete(row)
            removed += 1
    return removed


__all__ = ["HttpCacheStore", "cache_key", "purge_http_cache", "delete", "datetime"]
