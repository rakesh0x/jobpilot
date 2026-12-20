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


class AshbyConnector(BaseConnector):
    key = "ashby"
    display_name = "Ashby boards"
    default_interval_min = 360
    authoritative = True

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for name in boards_for(ctx, "ashby"):
            if ctx.expired():
                return
            data = await get_json(
                ctx, f"https://api.ashbyhq.com/posting-api/job-board/{name}", params={"includeCompensation": "true"}
            )
            for job in (data or {}).get("jobs", []):
                if job.get("isListed") is False:
                    continue
                smin = smax = cur = None
                comp = (job.get("compensation") or {})
                for tier in comp.get("summaryComponents") or []:
                    if tier.get("compensationType") == "Salary":
                        smin, smax, cur = tier.get("minValue"), tier.get("maxValue"), tier.get("currencyCode")
                        break
                yield RawJob(
                    source=self.key,
                    source_job_id=f"{name}:{job.get('id')}",
                    title=job.get("title"),
                    company=name.replace("-", " ").title(),
                    description=job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml")),
                    location_raw=job.get("location"),
                    remote_type="remote" if job.get("isRemote") else (job.get("workplaceType") or "").lower() or None,
                    employment_type=job.get("employmentType"),
                    job_url=job.get("jobUrl"),
                    apply_url=job.get("applyUrl") or job.get("jobUrl"),
                    ats_provider="ashby",
                    ats_job_id=f"{name}:{job.get('id')}",
                    posted_at=parse_datetime(job.get("publishedAt")),
                    salary_min=smin,
                    salary_max=smax,
                    salary_currency=cur,
                    authoritative=True,
                    evidence="ats",
                    raw={"board": name, "id": job.get("id")},
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, authoritative=True)


register(AshbyConnector())
