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

HIRING = re.compile(r"\b(we(?:'| a)?re hiring|is hiring|hiring (?:a|an|for)|join (?:our|my) team|open (?:role|position)s?)\b", re.I)
SPAM = re.compile(r"\b(resume tips|how to (?:get|land|crack)|interview (?:tips|prep)|coaching|course|webinar|bootcamp|dm me for referral)\b", re.I)
ROLE = re.compile(r"hiring (?:a|an|for)?\s*([A-Z][\w/&+ .-]{3,60}?)(?:[.,!\n]| at | in | to )", re.I)
LINK = re.compile(r"https?://(?!(?:www\.)?linkedin\.com)[^\s)]+")


def classify_post(text: str) -> str:
    """'job' (concrete role + apply link), 'lead' (genuine hiring signal), or 'reject' (advice/coaching/spam)."""
    if SPAM.search(text) or not HIRING.search(text):
        return "reject"
    return "job" if ROLE.search(text) and LINK.search(text) else "lead"


class TavilyLinkedInConnector(BaseConnector):
    """LinkedIn hiring *posts* via search snippets. LinkedIn itself is never fetched."""

    key = "tavily_linkedin"
    display_name = "LinkedIn hiring posts (search index)"
    requires = ["TAVILY_API_KEY"]
    default_interval_min = 720
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for query in search_queries(ctx, '"hiring" "{role}" {location} site:linkedin.com/posts'):
            if ctx.expired():
                return
            for hit in await tavily_search(ctx, query, max_results=10, days=14):
                text = f"{hit.get('title') or ''}\n{hit.get('content') or ''}"
                verdict = classify_post(text)
                if verdict == "reject":
                    continue
                role = ROLE.search(text)
                link = LINK.search(text)
                yield RawJob(
                    source=self.key,
                    source_job_id=hit.get("url"),
                    title=role.group(1).strip() if role else None,
                    company=(hit.get("title") or "").split(" on LinkedIn")[0].split(" - ")[0].strip() or None,
                    description=hit.get("content"),
                    remote_type=infer_remote_type(text),
                    job_url=hit.get("url"),
                    apply_url=link.group(0).rstrip(".,") if link else None,
                    evidence="linkedin_post",
                    is_lead=verdict == "lead",
                    raw={"query": query, "verdict": verdict},
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)  # leads (is_lead) return None here and are stored as company_leads by the runner


register(TavilyLinkedInConnector())
