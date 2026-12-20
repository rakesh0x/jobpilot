from __future__ import annotations

from collections.abc import AsyncIterator

from app.sources._common import boards_for, get_json
from app.sources.base import BaseConnector, NormalizedJob, RawJob, SyncContext, normalize_raw, parse_datetime
from app.sources.registry import register


class LeverConnector(BaseConnector):
    key = "lever"
    display_name = "Lever boards"
    default_interval_min = 360
    authoritative = True

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for company in boards_for(ctx, "lever"):
            if ctx.expired():
                return
            data = await get_json(ctx, f"https://api.lever.co/v0/postings/{company}", params={"mode": "json"})
            if not isinstance(data, list):
                continue
            for job in data:
                cats = job.get("categories") or {}
                workplace = (job.get("workplaceType") or "").lower()
                salary = job.get("salaryRange") or {}
                yield RawJob(
                    source=self.key,
                    source_job_id=f"{company}:{job.get('id')}",
                    title=job.get("text"),
                    company=company.replace("-", " ").title(),
                    description=job.get("descriptionPlain") or job.get("description"),
                    location_raw=cats.get("location"),
                    remote_type=workplace if workplace in {"remote", "hybrid", "onsite"} else None,
                    employment_type=cats.get("commitment"),
                    job_url=job.get("hostedUrl"),
                    apply_url=job.get("applyUrl") or job.get("hostedUrl"),
                    ats_provider="lever",
                    ats_job_id=f"{company}:{job.get('id')}",
                    posted_at=parse_datetime(job.get("createdAt")),
                    salary_min=salary.get("min"),
                    salary_max=salary.get("max"),
                    salary_currency=salary.get("currency"),
                    authoritative=True,
                    evidence="ats",
                    raw={"board": company, "id": job.get("id")},
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, authoritative=True)


register(LeverConnector())
