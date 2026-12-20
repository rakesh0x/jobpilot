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


class JobicyConnector(BaseConnector):
    key = "jobicy"
    display_name = "Jobicy"
    default_interval_min = 360
    default_rate_limit_per_min = 6
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        data = await get_json(ctx, "https://jobicy.com/api/v2/remote-jobs", params={"count": 100})
        for job in (data or {}).get("jobs", []):
            ind = job.get("jobIndustry")
            yield RawJob(
                source=self.key,
                source_job_id=str(job.get("id")),
                title=job.get("jobTitle"),
                company=job.get("companyName"),
                description=html_to_text(job.get("jobDescription") or job.get("jobExcerpt")),
                location_raw=job.get("jobGeo"),
                remote_type="remote",
                employment_type=", ".join(job.get("jobType") or []) or None,
                experience_level=job.get("jobLevel"),
                skills=list(ind) if isinstance(ind, list) else [],
                salary_min=job.get("annualSalaryMin") or None,
                salary_max=job.get("annualSalaryMax") or None,
                salary_currency=job.get("salaryCurrency"),
                job_url=job.get("url"),
                apply_url=job.get("url"),
                posted_at=parse_datetime(job.get("pubDate")),
                evidence="job_board_api",
            )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, remote_type="remote")


register(JobicyConnector())
