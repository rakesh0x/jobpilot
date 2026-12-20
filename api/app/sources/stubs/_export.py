from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from app.sources.base import (
    BaseConnector,
    NormalizedJob,
    RawJob,
    SyncContext,
    html_to_text,
    infer_remote_type,
    normalize_raw,
    parse_datetime,
    parse_salary_text,
)

NEEDS_ACCESS = "Needs authorized access (API key or user-provided export)"


class ExportConnector(BaseConnector):
    """Tier-3 adapter: no scraping. Runs only on a user-provided export (`config["export"]`, a list of records)
    or an authorized integration. Otherwise it reports 'Needs authorized access'."""

    default_enabled = False
    authoritative = False
    # field aliases, first match wins
    FIELDS: dict[str, tuple[str, ...]] = {
        "title": ("title", "job_title", "role", "position"),
        "company": ("company", "company_name", "employer", "startup"),
        "location": ("location", "city", "job_location"),
        "url": ("url", "job_url", "link", "apply_url"),
        "description": ("description", "snippet", "details", "summary"),
        "salary": ("salary", "stipend", "compensation", "ctc"),
        "posted": ("posted_at", "posted", "date_posted", "created_at"),
        "type": ("type", "employment_type", "job_type"),
        "id": ("id", "job_id", "slug"),
    }

    def disabled_reason(self) -> str | None:
        missing = super().disabled_reason()
        if missing:
            return missing
        if not self.config.get("export") and not self.config.get("api_enabled"):
            return NEEDS_ACCESS
        return None

    def _pick(self, rec: dict[str, Any], name: str) -> Any:
        for alias in self.FIELDS[name]:
            if rec.get(alias) not in (None, ""):
                return rec[alias]
        return None

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        for rec in (self.config.get("export") or [])[: ctx.max_records]:
            if not isinstance(rec, dict):
                continue
            url = self._pick(rec, "url")
            smin, smax, cur = parse_salary_text(str(self._pick(rec, "salary") or ""))
            loc = self._pick(rec, "location")
            text = f"{self._pick(rec, 'title')} {loc} {self._pick(rec, 'description') or ''}"
            yield RawJob(
                source=self.key,
                source_job_id=str(self._pick(rec, "id") or url),
                title=self._pick(rec, "title"),
                company=self._pick(rec, "company"),
                description=html_to_text(self._pick(rec, "description")),
                location_raw=loc,
                remote_type=infer_remote_type(text),
                employment_type=self._pick(rec, "type"),
                salary_min=smin,
                salary_max=smax,
                salary_currency=cur,
                job_url=url,
                apply_url=url,
                posted_at=parse_datetime(self._pick(rec, "posted")),
                evidence="user_export",
                raw={"export": True},
            )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)
