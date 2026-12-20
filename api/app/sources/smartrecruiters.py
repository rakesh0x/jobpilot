from __future__ import annotations

from collections.abc import AsyncIterator

from app.sources._common import boards_for, get_json
from app.sources.base import BaseConnector, NormalizedJob, RawJob, SyncContext, normalize_raw, parse_datetime
from app.sources.registry import register


class SmartRecruitersConnector(BaseConnector):
    key = "smartrecruiters"
    display_name = "SmartRecruiters boards"
    default_interval_min = 360
    authoritative = True

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for cid in boards_for(ctx, "smartrecruiters"):
            offset = 0
            while offset < 300 and not ctx.expired():
                data = await get_json(
                    ctx, f"https://api.smartrecruiters.com/v1/companies/{cid}/postings", params={"limit": 100, "offset": offset}
                )
                content = (data or {}).get("content") or []
                if not content:
                    break
                for job in content:
                    loc = job.get("location") or {}
                    place = ", ".join(p for p in (loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()) if p)
                    pid = job.get("id")
                    url = f"https://jobs.smartrecruiters.com/{cid}/{pid}"
                    yield RawJob(
                        source=self.key,
                        source_job_id=f"{cid}:{pid}",
                        title=job.get("name"),
                        company=(job.get("company") or {}).get("name") or cid,
                        location_raw=place or None,
                        remote_type="remote" if loc.get("remote") else None,
                        employment_type=(job.get("typeOfEmployment") or {}).get("label"),
                        experience_level=(job.get("experienceLevel") or {}).get("label"),
                        job_url=url,
                        apply_url=url,
                        ats_provider="smartrecruiters",
                        ats_job_id=f"{cid}:{pid}",
                        posted_at=parse_datetime(job.get("releasedDate")),
                        authoritative=True,
                        evidence="ats",
                    )
                offset += 100

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, authoritative=True)


register(SmartRecruitersConnector())
