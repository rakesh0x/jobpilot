from __future__ import annotations

from collections.abc import AsyncIterator

from app.core.budgets import BudgetExceeded
from app.core.config import settings
from app.sources.base import BaseConnector, NormalizedJob, RawJob, SyncContext, normalize_raw, parse_datetime
from app.sources.registry import register


class XConnector(BaseConnector):
    """X API v2 recent search. Paid-only, so off by default; hard-capped by X_MAX_REQUESTS_PER_DAY / X_MAX_POSTS_PER_RUN."""

    key = "x"
    display_name = "X / Twitter"
    requires = ["X_BEARER_TOKEN"]
    default_enabled = False
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        query = ctx.config.get("query") or '("we are hiring" OR "we\'re hiring") (engineer OR developer) -is:retweet lang:en'
        try:
            await ctx.budget.consume("x")
        except BudgetExceeded:
            return
        resp = await ctx.http.get(
            "https://api.twitter.com/2/tweets/search/recent",
            params={"query": query, "max_results": min(100, settings.X_MAX_POSTS_PER_RUN), "tweet.fields": "created_at,author_id"},
            headers={"Authorization": f"Bearer {settings.X_BEARER_TOKEN}"},
        )
        if resp.status_code != 200:
            return
        for tweet in resp.json().get("data", [])[: settings.X_MAX_POSTS_PER_RUN]:
            url = f"https://x.com/i/web/status/{tweet['id']}"
            yield RawJob(
                source=self.key,
                source_job_id=tweet["id"],
                title=None,
                company=None,
                description=tweet.get("text"),
                job_url=url,
                posted_at=parse_datetime(tweet.get("created_at")),
                evidence="x_post",
                is_lead=True,
            )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)


register(XConnector())
