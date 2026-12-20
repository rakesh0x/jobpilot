from __future__ import annotations

from typing import Any

from app.core.budgets import BudgetExceeded
from app.core.config import settings
from app.sources.base import SyncContext

TAVILY_URL = "https://api.tavily.com/search"


async def tavily_search(ctx: SyncContext, query: str, *, max_results: int = 10, days: int | None = None) -> list[dict[str, Any]]:
    """Cached, budgeted Tavily search. Returns [] when the budget is spent or the call fails."""
    request = {"query": query, "max_results": max_results, "days": days}
    cached = await ctx.cache.get("tavily", request)
    if cached is not None:
        ctx.cache_hits += 1
        return cached
    ctx.cache_misses += 1
    try:
        await ctx.budget.consume("tavily")
    except BudgetExceeded:
        ctx.log.info("tavily budget exhausted; skipping %r", query)
        return []
    body: dict[str, Any] = {"query": query, "max_results": max_results, "search_depth": "basic"}
    if days:
        body.update(topic="news", days=days)
    try:
        resp = await ctx.http.post(TAVILY_URL, json=body, headers={"Authorization": f"Bearer {settings.TAVILY_API_KEY}"})
        results = resp.json().get("results", []) if resp.status_code == 200 else []
    except Exception as exc:
        ctx.log.warning("tavily failed: %s", exc)
        return []
    await ctx.cache.put("tavily", request, results, ttl_seconds=86_400)
    return results


def search_queries(ctx: SyncContext, template: str) -> list[str]:
    roles = ctx.config.get("roles") or ["software engineer", "AI engineer", "backend engineer"]
    locations = ctx.config.get("locations") or ["India", "remote"]
    return [template.format(role=r, location=loc) for r in roles[:3] for loc in locations[:2]]
