from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

log = logging.getLogger("jobpilot.db")

_engines: dict[str, AsyncEngine] = {}
_sessionmakers: dict[str, async_sessionmaker[AsyncSession]] = {}


def normalize_url(url: str) -> tuple[str, bool]:
    """asyncpg rejects libpq params (sslmode, channel_binding); strip them and report whether TLS is wanted."""
    u = make_url(url)
    q = dict(u.query)
    sslmode = q.pop("sslmode", None)
    q.pop("channel_binding", None)
    tls = sslmode in {"require", "verify-ca", "verify-full"} or q.pop("ssl", None) in {"require", "true"}
    return u.set(query=q).render_as_string(hide_password=False), tls


def _make_engine(url: str, *, pool_size: int, timeout_ms: int, pooled: bool) -> AsyncEngine:
    url, tls = normalize_url(url)
    connect_args: dict[str, Any] = {
        "timeout": 10,
        "server_settings": {"statement_timeout": str(timeout_ms), "application_name": "jobpilot"},
    }
    if tls:
        connect_args["ssl"] = True
    if pooled:
        # PgBouncer transaction mode cannot use prepared statement caches.
        connect_args["statement_cache_size"] = 0
    return create_async_engine(
        url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=0,
        pool_recycle=1800,
        connect_args=connect_args,
    )


def get_engine() -> AsyncEngine:
    """API engine: pooled Neon endpoint."""
    if "api" not in _engines:
        _engines["api"] = _make_engine(
            settings.DATABASE_URL,
            pool_size=settings.DB_POOL_SIZE,
            timeout_ms=settings.STATEMENT_TIMEOUT_MS,
            pooled=True,
        )
    return _engines["api"]


def get_direct_engine() -> AsyncEngine:
    """Worker / migration engine: direct Neon endpoint (session-level advisory locks)."""
    if "direct" not in _engines:
        _engines["direct"] = _make_engine(
            settings.DATABASE_URL_DIRECT,
            pool_size=settings.WORKER_DB_POOL_SIZE,
            timeout_ms=settings.WORKER_STATEMENT_TIMEOUT_MS,
            pooled=False,
        )
    return _engines["direct"]


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    if "api" not in _sessionmakers:
        _sessionmakers["api"] = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _sessionmakers["api"]


def get_direct_sessionmaker() -> async_sessionmaker[AsyncSession]:
    if "direct" not in _sessionmakers:
        _sessionmakers["direct"] = async_sessionmaker(get_direct_engine(), expire_on_commit=False)
    return _sessionmakers["direct"]


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@contextlib.asynccontextmanager
async def direct_session() -> AsyncIterator[AsyncSession]:
    async with get_direct_sessionmaker()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def wait_for_database(attempts: int = 3, delay: float = 1.0) -> None:
    """Neon compute can be suspended; retry the first connect a few times."""
    last: Exception | None = None
    for i in range(attempts):
        try:
            async with get_engine().connect() as conn:
                await conn.exec_driver_sql("SELECT 1")
            return
        except Exception as exc:  # pragma: no cover - depends on infra
            last = exc
            log.warning("database not ready (attempt %s/%s): %s", i + 1, attempts, exc)
            await asyncio.sleep(delay)
    assert last is not None
    raise last


async def dispose_engines() -> None:
    for engine in list(_engines.values()):
        await engine.dispose()
    _engines.clear()
    _sessionmakers.clear()
