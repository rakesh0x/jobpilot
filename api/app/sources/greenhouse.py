from __future__ import annotations

from collections.abc import AsyncIterator

from app.sources._common import boards_for, get_json
from app.sources.base import (
    BaseConnector,
    NormalizedJob,
    RawJob,
    SyncContext,
    html_to_text,
    normalize_raw,
    parse_datetime,
)
from app.sources.registry import register


class GreenhouseConnector(BaseConnector):
    key = "greenhouse"
    display_name = "Greenhouse boards"
    default_interval_min = 360
    authoritative = True

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        import html

        for token in boards_for(ctx, "greenhouse"):
            if ctx.expired():
                return
            data = await get_json(ctx, f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"})
            for job in (data or {}).get("jobs", []):
                loc = (job.get("location") or {}).get("name")
                yield RawJob(
                    source=self.key,
                    source_job_id=f"{token}:{job.get('id')}",
                    title=job.get("title"),
                    company=job.get("company_name") or token.replace("-", " ").title(),
                    description=html_to_text(html.unescape(job.get("content") or "")),
                    location_raw=loc,
                    job_url=job.get("absolute_url"),
                    apply_url=job.get("absolute_url"),
                    ats_provider="greenhouse",
                    ats_job_id=f"{token}:{job.get('id')}",
                    posted_at=parse_datetime(job.get("first_published") or job.get("updated_at")),
                    authoritative=True,
                    evidence="ats",
                    raw={"board": token, "id": job.get("id")},
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, authoritative=True)


register(GreenhouseConnector())
