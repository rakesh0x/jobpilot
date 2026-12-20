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


class RemotiveConnector(BaseConnector):
    key = "remotive"
    display_name = "Remotive"
    default_interval_min = 360
    default_rate_limit_per_min = 6  # Remotive asks for <= a few calls/day
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        data = await get_json(ctx, "https://remotive.com/api/remote-jobs", params={"limit": 300})
        for job in (data or {}).get("jobs", []):
            yield RawJob(
                source=self.key,
                source_job_id=str(job.get("id")),
                title=job.get("title"),
                company=job.get("company_name"),
                description=html_to_text(job.get("description")),
                location_raw=job.get("candidate_required_location"),
                remote_type="remote",
                employment_type=(job.get("job_type") or "").replace("_", " ") or None,
                skills=list(job.get("tags") or []),
                job_url=job.get("url"),
                apply_url=job.get("url"),
                posted_at=parse_datetime(job.get("publication_date")),
                evidence="job_board_api",
                raw={"category": job.get("category"), "salary": job.get("salary")},
            )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        from app.sources.base import parse_salary_text

        smin, smax, cur = parse_salary_text(str(raw.raw.get("salary") or ""))
        raw.salary_min, raw.salary_max, raw.salary_currency = smin, smax, cur
        return normalize_raw(raw, remote_type="remote")


register(RemotiveConnector())
