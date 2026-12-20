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


class RemoteOKConnector(BaseConnector):
    """Remote OK public API. Terms require attribution + a link back, kept in `job_url`."""

    key = "remoteok"
    display_name = "Remote OK"
    default_interval_min = 360
    default_rate_limit_per_min = 6
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        data = await get_json(ctx, "https://remoteok.com/api")
        if not isinstance(data, list):
            return
        for job in data:
            if not isinstance(job, dict) or not job.get("position"):  # first element is a legal notice
                continue
            yield RawJob(
                source=self.key,
                source_job_id=str(job.get("id")),
                title=job.get("position"),
                company=job.get("company"),
                description=html_to_text(job.get("description")),
                location_raw=job.get("location") or "Remote",
                remote_type="remote",
                skills=list(job.get("tags") or []),
                salary_min=job.get("salary_min") or None,
                salary_max=job.get("salary_max") or None,
                salary_currency="USD" if job.get("salary_min") else None,
                job_url=job.get("url"),
                apply_url=job.get("apply_url") or job.get("url"),
                posted_at=parse_datetime(job.get("epoch") or job.get("date")),
                evidence="job_board_api",
            )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw, remote_type="remote")


register(RemoteOKConnector())
