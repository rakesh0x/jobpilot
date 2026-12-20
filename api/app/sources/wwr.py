from __future__ import annotations

import re
from collections.abc import AsyncIterator

from bs4 import BeautifulSoup

from app.sources._common import get_text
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

FEEDS = [
    "remote-programming-jobs",
    "remote-devops-sysadmin-jobs",
    "remote-back-end-programming-jobs",
    "remote-front-end-programming-jobs",
    "remote-full-stack-programming-jobs",
    "remote-data-jobs",
]


class WeWorkRemotelyConnector(BaseConnector):
    key = "wwr"
    display_name = "We Work Remotely"
    default_interval_min = 360
    default_rate_limit_per_min = 6
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for feed in FEEDS:
            if ctx.expired():
                return
            xml = await get_text(ctx, f"https://weworkremotely.com/categories/{feed}.rss")
            if not xml:
                continue
            soup = BeautifulSoup(xml, "xml")
            for item in soup.find_all("item"):
                title_full = (item.title.text if item.title else "").strip()
                # RSS titles look like "Company: Role"
                company, _, role = title_full.partition(": ")
                link = item.link.text.strip() if item.link else None
                region = item.find("region")
                yield RawJob(
                    source=self.key,
                    source_job_id=(item.guid.text.strip() if item.guid else link),
                    title=role or title_full,
                    company=company if role else None,
                    description=html_to_text(item.description.text if item.description else None),
                    location_raw=region.text.strip() if region else "Remote",
                    remote_type="remote",
                    job_url=link,
                    apply_url=link,
                    posted_at=parse_datetime(item.pubDate.text if item.pubDate else None),
                    evidence="job_board_api",
                    raw={"feed": feed},
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        if raw.company:
            raw.company = re.sub(r"\s+", " ", raw.company)
        return normalize_raw(raw, remote_type="remote")


register(WeWorkRemotelyConnector())
