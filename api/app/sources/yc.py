from __future__ import annotations

import html
import json
import re
from collections.abc import AsyncIterator

from app.sources._common import get_json, get_text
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

COMPANIES_URL = "https://www.ycombinator.com/companies"
DATA_PAGE = re.compile(r'data-page="([^"]+)"')
ALGOLIA_OPTS = re.compile(r"window\.AlgoliaOpts\s*=\s*(\{.*?\})\s*;?\s*(?:window\.|</script>)", re.S)


class YCConnector(BaseConnector):
    """YC hiring companies via the public Algolia index; credentials are discovered at runtime (never hardcoded)."""

    key = "yc"
    display_name = "Y Combinator"
    default_interval_min = 720
    default_rate_limit_per_min = 20
    authoritative = False

    async def _algolia_creds(self, ctx: SyncContext) -> tuple[str, str] | None:
        cached = await ctx.cache.get("yc_algolia", {"v": 1})
        if cached:
            return cached["app"], cached["key"]
        page = await get_text(ctx, COMPANIES_URL)
        m = ALGOLIA_OPTS.search(page or "")
        if not m:
            return None
        try:
            opts = json.loads(m.group(1))
            app_id, key = opts["app"], opts["key"]
        except (ValueError, KeyError):
            return None
        await ctx.cache.put("yc_algolia", {"v": 1}, {"app": app_id, "key": key}, ttl_seconds=86_400)
        return app_id, key

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        creds = await self._algolia_creds(ctx)
        if not creds:
            raise RuntimeError("yc: could not discover Algolia credentials from the public companies page")
        app_id, key = creds
        try:
            resp = await ctx.http.post(
                f"https://{app_id.lower()}-dsn.algolia.net/1/indexes/YCCompany_production/query",
                headers={"X-Algolia-Application-Id": app_id, "X-Algolia-API-Key": key},
                json={"params": "hitsPerPage=100&facetFilters=%5B%22isHiring%3Atrue%22%5D"},
            )
            hits = resp.json().get("hits", []) if resp.status_code == 200 else []
        except Exception as exc:  # network/JSON; one failure must not crash the run
            ctx.log.warning("yc algolia query failed: %s", exc)
            return
        known: dict = ctx.cursor.setdefault("companies", {})
        for hit in hits[: ctx.max_records]:
            if ctx.expired():
                return
            slug = hit.get("slug")
            stamp = str(hit.get("launched_at") or hit.get("objectID"))
            if not slug or known.get(slug) == stamp and not hit.get("isHiring"):
                continue
            known[slug] = stamp
            page = await get_text(ctx, f"{COMPANIES_URL}/{slug}/jobs")
            m = DATA_PAGE.search(page or "")
            if not m:
                continue
            try:
                props = json.loads(html.unescape(m.group(1))).get("props", {})
            except ValueError:
                continue
            company = props.get("company") or {}
            for job in props.get("jobPostings") or []:
                url = job.get("url") or f"{COMPANIES_URL}/{slug}/jobs/{job.get('id')}"
                if url.startswith("/"):
                    url = "https://www.ycombinator.com" + url
                yield RawJob(
                    source=self.key,
                    source_job_id=f"{slug}:{job.get('id')}",
                    title=job.get("title"),
                    company=hit.get("name") or company.get("name"),
                    description=html_to_text(job.get("description")),
                    location_raw=job.get("location"),
                    employment_type=job.get("type"),
                    experience_level=job.get("minExperience"),
                    job_url=url,
                    apply_url=job.get("applyUrl") or url,
                    posted_at=parse_datetime(job.get("createdAt")),
                    company_website=hit.get("website"),
                    company_description=hit.get("one_liner"),
                    company_size=str(hit.get("team_size") or "") or None,
                    yc_batch=hit.get("batch"),
                    evidence="yc_jobs_page",
                    raw={"slug": slug},
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)


register(YCConnector())
_ = get_json  # re-exported for tests
