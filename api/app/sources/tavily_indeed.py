from __future__ import annotations

import re
from collections.abc import AsyncIterator

from app.sources._tavily import search_queries, tavily_search
from app.sources.base import (
    BaseConnector,
    NormalizedJob,
    RawJob,
    SyncContext,
    infer_remote_type,
    normalize_raw,
)
from app.sources.registry import register


def split_title(title: str) -> tuple[str, str | None]:
    """'Backend Engineer - Acme - Bengaluru - Indeed.com' -> (role, company)."""
    parts = [p.strip() for p in re.split(r"\s+[-|–]\s+", title) if p.strip() and "indeed" not in p.lower()]
    return (parts[0], parts[1]) if len(parts) > 1 else ((parts[0] if parts else ""), None)


class TavilyIndeedConnector(BaseConnector):
    """Indeed via a search index. Only URL/title/snippet that Tavily returns are stored; Indeed is never fetched."""

    key = "tavily_indeed"
    display_name = "Indeed (search index)"
    requires = ["TAVILY_API_KEY"]
    default_interval_min = 720
    default_enabled = True
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for query in search_queries(ctx, "{role} {location} site:in.indeed.com"):
            if ctx.expired():
                return
            for hit in await tavily_search(ctx, query, max_results=10):
                url = hit.get("url") or ""
                if "indeed." not in url:
                    continue
                role, company = split_title(hit.get("title") or "")
                snippet = hit.get("content")
                yield RawJob(
                    source=self.key,
                    source_job_id=url,
                    title=role,
                    company=company,
                    description=snippet,
                    remote_type=infer_remote_type(f"{hit.get('title')} {snippet}"),
                    job_url=url,
                    apply_url=url,
                    evidence="tavily_indeed",
                    raw={"query": query, "score": hit.get("score")},
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)


register(TavilyIndeedConnector())
