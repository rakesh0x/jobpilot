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


class HimalayasConnector(BaseConnector):
    key = "himalayas"
    display_name = "Himalayas"
    default_interval_min = 360
    default_rate_limit_per_min = 10
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        offset, page = 0, 20
        while offset < min(ctx.max_records, 400) and not ctx.expired():
            data = await get_json(ctx, "https://himalayas.app/jobs/api", params={"limit": page, "offset": offset})
            jobs = (data or {}).get("jobs") or []
            if not jobs:
                return
            for job in jobs:
                locs = job.get("locationRestrictions") or []
                yield RawJob(
                    source=self.key,
                    source_job_id=str(job.get("guid") or job.get("applicationLink")),
                    title=job.get("title"),
                    company=job.get("companyName"),
                    description=html_to_text(job.get("description") or job.get("excerpt")),
                    location_raw=", ".join(locs) or "Worldwide",
                    locations=list(locs),
                    remote_type="remote",
                    employment_type=job.get("employmentType"),
                    experience_level=", ".join(job.get("seniority") or []) or None,
                    skills=list(job.get("categories") or []),
                    salary_min=job.get("minSalary"),
                    salary_max=job.get("maxSalary"),
                    salary_currency=job.get("currency"),
                    job_url=job.get("guid") or job.get("applicationLink"),
                    apply_url=job.get("applicationLink") or job.get("guid"),
                    posted_at=parse_datetime(job.get("pubDate")),
                    closes_at=parse_datetime(job.get("expiryDate")),
                    evidence="job_board_api",
                )
            offset += page

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, remote_type="remote")


register(HimalayasConnector())
