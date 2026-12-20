from __future__ import annotations

from typing import Any

import httpx

from app.sources.base import SyncContext

# Seeded public board tokens. The real list grows via config["boards"] (admin),
# HN/YC/Tavily discovery (ctx.cursor["discovered_boards"]).
DEFAULT_BOARDS: dict[str, list[str]] = {
    "greenhouse": ["stripe", "airbnb", "discord", "figma", "databricks", "anthropic", "vercel", "gitlab"],
    "lever": ["spotify", "palantir", "wealthfront", "netflix"],
    "ashby": ["ramp", "notion", "linear", "openai", "supabase", "deel"],
    "workable": ["huggingface", "workable"],
    "smartrecruiters": ["Visa", "Bosch", "Ubisoft"],
}


def boards_for(ctx: SyncContext, provider: str) -> list[str]:
    """Board tokens for an ATS provider: configured + discovered + seeded defaults, de-duplicated."""
    seen: list[str] = []
    for token in (
        list(ctx.config.get("boards") or [])
        + list((ctx.cursor.get("discovered_boards") or {}).get(provider, []))
        + DEFAULT_BOARDS.get(provider, [])
    ):
        token = str(token).strip()
        if token and token not in seen:
            seen.append(token)
    return seen


async def get_json(ctx: SyncContext, url: str, *, params: dict[str, Any] | None = None, headers: dict | None = None) -> Any | None:
    """GET JSON; returns None on 404/4xx/5xx/invalid JSON so one bad board never fails a sync."""
    try:
        resp = await ctx.http.get(url, params=params, headers=headers)
    except (httpx.HTTPError, OSError) as exc:
        ctx.log.warning("fetch failed %s: %s", url, exc)
        return None
    if resp.status_code != 200:
        ctx.log.info("fetch %s -> %s", url, resp.status_code)
        return None
    try:
        return resp.json()
    except ValueError:
        return None


async def get_text(ctx: SyncContext, url: str, *, params: dict[str, Any] | None = None) -> str | None:
    try:
        resp = await ctx.http.get(url, params=params)
    except (httpx.HTTPError, OSError) as exc:
        ctx.log.warning("fetch failed %s: %s", url, exc)
        return None
    return resp.text if resp.status_code == 200 else None
