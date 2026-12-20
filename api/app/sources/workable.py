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


class WorkableConnector(BaseConnector):
    key = "workable"
    display_name = "Workable boards"
    default_interval_min = 360
    authoritative = True

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for sub in boards_for(ctx, "workable"):
            if ctx.expired():
                return
            data = await get_json(ctx, f"https://apply.workable.com/api/v1/widget/accounts/{sub}", params={"details": "true"})
            company = (data or {}).get("name") or sub
            for job in (data or {}).get("jobs", []):
                loc = ", ".join(p for p in (job.get("city"), job.get("state"), job.get("country")) if p)
                yield RawJob(
                    source=self.key,
                    source_job_id=f"{sub}:{job.get('shortcode')}",
                    title=job.get("title"),
                    company=company,
                    description=html_to_text(job.get("description")),
                    location_raw=loc or None,
                    remote_type="remote" if job.get("telecommuting") else None,
                    employment_type=job.get("employment_type"),
                    job_url=job.get("url") or job.get("shortlink"),
                    apply_url=job.get("application_url") or job.get("url"),
                    ats_provider="workable",
                    ats_job_id=f"{sub}:{job.get('shortcode')}",
                    posted_at=parse_datetime(job.get("published_on") or job.get("created_at")),
                    authoritative=True,
                    evidence="ats",
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, authoritative=True)


register(WorkableConnector())
