from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import budgets
from app.core.cache import cache_key
from app.core.config import settings
from app.core.time import ensure_utc, utcnow
from app.models import HttpCache

log = logging.getLogger("jobpilot.dispatch")

LAST_DISPATCH_KEY = cache_key("github_dispatch", {"kind": "last_dispatch"})


@dataclass
class DispatchResult:
    status: str  # dispatched | not_configured | throttled | dispatch_failed
    detail: str | None = None


def _mask(token: str | None) -> str:
    return "***" if token else ""


async def dispatch_worker(
    session: AsyncSession,
    *,
    trigger: str = "dispatch",
    max_seconds: int = 300,
) -> DispatchResult:
    token = settings.GITHUB_DISPATCH_TOKEN
    repo = settings.GITHUB_REPO
    if not token or not repo:
        return DispatchResult("not_configured", "GITHUB_DISPATCH_TOKEN/GITHUB_REPO not configured")

    now = utcnow()
    # global min interval throttle
    last = await session.get(HttpCache, LAST_DISPATCH_KEY)
    if last is not None:
        last_at = ensure_utc((last.response or {}).get("at"))
        if last_at is not None and (now - last_at).total_seconds() < settings.DISCOVERY_DISPATCH_MIN_INTERVAL_MINUTES * 60:
            return DispatchResult("throttled", "dispatch min interval not elapsed")

    # daily cap
    try:
        await budgets.check_budget(session, "github_dispatch", calls=1)
    except budgets.BudgetExceeded:
        return DispatchResult("throttled", "daily dispatch budget exhausted")

    url = f"https://api.github.com/repos/{repo}/actions/workflows/{settings.GITHUB_WORKFLOW_FILE}/dispatches"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": settings.HTTP_USER_AGENT,
    }
    payload = {
        "ref": settings.GITHUB_REF,
        "inputs": {"trigger": trigger, "max_seconds": str(max_seconds), "task": "worker"},
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code not in (200, 201, 204):
            detail = f"GitHub dispatch HTTP {resp.status_code}"
            log.warning("%s (token %s)", detail, _mask(token))
            return DispatchResult("dispatch_failed", detail)
    except Exception as exc:
        log.warning("GitHub dispatch failed: %s", exc)
        return DispatchResult("dispatch_failed", "GitHub dispatch request failed")

    await budgets.record_usage(session, "github_dispatch", calls=1, units=0, commit=False)
    row = last or HttpCache(key=LAST_DISPATCH_KEY, provider="github_dispatch", response={}, ttl_seconds=86_400 * 30)
    row.response = {"at": now.isoformat()}
    row.fetched_at = now
    if last is None:
        session.add(row)
    await session.flush()
    return DispatchResult("dispatched", None)


__all__ = ["dispatch_worker", "DispatchResult", "datetime", "json"]
