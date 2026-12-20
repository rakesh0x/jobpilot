from __future__ import annotations

from collections.abc import AsyncIterator

from app.sources._common import get_json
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


class WorkingNomadsConnector(BaseConnector):
    key = "workingnomads"
    display_name = "Working Nomads"
    default_interval_min = 360
    default_rate_limit_per_min = 6
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        data = await get_json(ctx, "https://www.workingnomads.com/api/exposed_jobs/")
        for job in data if isinstance(data, list) else []:
            tags = job.get("tags") or ""
            yield RawJob(
                source=self.key,
                source_job_id=job.get("url"),
                title=job.get("title"),
                company=job.get("company_name"),
                description=html_to_text(job.get("description")),
                location_raw=job.get("location") or "Remote",
                remote_type="remote",
                skills=[t.strip() for t in tags.split(",") if t.strip()] if isinstance(tags, str) else list(tags),
                job_url=job.get("url"),
                apply_url=job.get("url"),
                posted_at=parse_datetime(job.get("pub_date")),
                evidence="job_board_api",
                raw={"category": job.get("category_name")},
            )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, remote_type="remote")


register(WorkingNomadsConnector())
