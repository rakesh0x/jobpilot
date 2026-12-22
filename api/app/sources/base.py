from __future__ import annotations

import contextlib
import html
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.rate_limit import HostLimiter, TokenBucket
from app.core.time import ensure_utc, utcnow


class RawJob(BaseModel):
    source: str
    source_job_id: str | None = None
    title: str | None = None
    company: str | None = None
    description: str | None = None
    location_raw: str | None = None
    locations: list[str] = Field(default_factory=list)
    remote_type: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    skills: list[str] = Field(default_factory=list)
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    job_url: str | None = None
    apply_url: str | None = None
    ats_provider: str | None = None
    ats_job_id: str | None = None
    posted_at: datetime | None = None
    closes_at: datetime | None = None
    company_domain: str | None = None
    company_website: str | None = None
    company_description: str | None = None
    company_size: str | None = None
    yc_batch: str | None = None
    authoritative: bool = False
    evidence: str | None = None
    is_lead: bool = False
    raw: dict[str, Any] = Field(default_factory=dict)


class NormalizedJob(BaseModel):
    source: str
    source_job_id: str | None = None
    title: str
    company: str
    description: str | None = None
    location_raw: str | None = None
    locations: list[str] = Field(default_factory=list)
    remote_type: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    skills: list[str] = Field(default_factory=list)
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    job_url: str | None = None
    canonical_url: str | None = None
    apply_url: str | None = None
    ats_provider: str | None = None
    ats_job_id: str | None = None
    posted_at: datetime | None = None
    closes_at: datetime | None = None
    company_domain: str | None = None
    company_website: str | None = None
    company_description: str | None = None
    company_size: str | None = None
    yc_batch: str | None = None
    authoritative: bool = False
    evidence: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class RateLimitedHttpClient:
    def __init__(self, client: httpx.AsyncClient, bucket: TokenBucket, host_limiter: HostLimiter):
        self._client = client
        self._bucket = bucket
        self._hosts = host_limiter

    @contextlib.asynccontextmanager
    async def _slot(self, url: str):
        await self._bucket.acquire()
        host = urlparse(url).netloc or "default"
        sem = self._hosts.for_host(host)
        async with sem:
            yield

    async def get(self, url: str, **kwargs) -> httpx.Response:
        async with self._slot(url):
            return await self._client.get(url, **kwargs)

    async def post(self, url: str, **kwargs) -> httpx.Response:
        async with self._slot(url):
            return await self._client.post(url, **kwargs)

    async def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        async with self._slot(url):
            return await self._client.request(method, url, **kwargs)

    @contextlib.asynccontextmanager
    async def stream(self, method: str, url: str, **kwargs):
        await self._bucket.acquire()
        host = urlparse(url).netloc or "default"
        sem = self._hosts.for_host(host)
        async with sem:
            async with self._client.stream(method, url, **kwargs) as resp:
                yield resp


class BudgetGate:
    """Per-provider usage budget check + accounting, backed by provider_usage."""

    def __init__(self, session_factory):
        self._session_factory = session_factory

    async def consume(self, provider: str, *, calls: int = 1, units: int = 0) -> None:
        from app.core.budgets import consume_budget

        async with self._session_factory() as session:
            await consume_budget(session, provider, calls=calls, units=units)

    async def check(self, provider: str, *, calls: int = 1, units: int = 0) -> None:
        from app.core.budgets import check_budget

        async with self._session_factory() as session:
            await check_budget(session, provider, calls=calls, units=units)


@dataclass
class SyncContext:
    source_key: str
    http: RateLimitedHttpClient
    cache: Any
    budget: BudgetGate
    deadline: datetime
    cursor: dict[str, Any] = field(default_factory=dict)
    config: dict[str, Any] = field(default_factory=dict)
    max_records: int = 2000
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("jobpilot.sync"))
    started: datetime = field(default_factory=utcnow)
    cache_hits: int = 0
    cache_misses: int = 0

    def remaining_seconds(self) -> float:
        return max(0.0, (ensure_utc(self.deadline) - utcnow()).total_seconds())

    def expired(self) -> bool:
        return utcnow() >= ensure_utc(self.deadline)


class BaseConnector:
    key: str = "base"
    display_name: str = "Base"
    requires: list[str] = []
    default_interval_min: int = 360
    default_rate_limit_per_min: int = 30
    default_enabled: bool = True
    authoritative: bool = True
    config: dict[str, Any] = {}

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}

    def configure(self, config: dict[str, Any] | None) -> None:
        self.config = dict(config or {})

    def missing_keys(self) -> list[str]:
        import os

        missing = []
        for env_key in self.requires:
            if not (getattr(settings, env_key, "") or os.environ.get(env_key, "")):
                missing.append(env_key)
        return missing

    def disabled_reason(self) -> str | None:
        missing = self.missing_keys()
        if missing:
            return f"missing {', '.join(missing)}"
        return None

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:  # pragma: no cover - interface
        if False:
            yield RawJob(source=self.key)

    def normalize(self, raw: RawJob) -> NormalizedJob | None:  # pragma: no cover - interface
        raise NotImplementedError


# ---------- shared parsing helpers ----------

def parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return ensure_utc(value)
    if isinstance(value, (int, float)):
        # epoch seconds or milliseconds
        ts = float(value)
        if ts > 10_000_000_000:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=UTC)
        except Exception:
            return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return parse_datetime(int(text))
    from dateutil import parser as date_parser

    try:
        dt = date_parser.parse(text)
        return ensure_utc(dt)
    except Exception:
        return None


def html_to_text(html: str | None) -> str | None:
    if not html:
        return None
    if "<" not in html:
        return html.strip() or None
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n")
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip() or None


def split_locations(location_raw: str | None) -> list[str]:
    if not location_raw:
        return []
    import re

    parts = re.split(r"\s*(?:;|\||/| or )\s*", location_raw)
    out = []
    for part in parts:
        part = part.strip(" ,-")
        if part and part.lower() not in {"remote", "worldwide", "anywhere"}:
            if part not in out:
                out.append(part)
    return out


def infer_remote_type(text: str | None) -> str | None:
    if not text:
        return None
    t = text.lower()
    if "hybrid" in t:
        return "hybrid"
    if "remote" in t or "work from home" in t or "anywhere" in t or "worldwide" in t or "wfh" in t:
        return "remote"
    if "on-site" in t or "onsite" in t or "in-office" in t or "in office" in t:
        return "onsite"
    return None


def strip_html_basic(text: str | None) -> str | None:
    return html_to_text(text)


def minutes_since(dt: datetime | None) -> float | None:
    if dt is None:
        return None
    return (utcnow() - ensure_utc(dt)).total_seconds() / 60


def future_deadline(seconds: int) -> datetime:
    return utcnow() + timedelta(seconds=seconds)


def _cut(value: str | None, n: int) -> str | None:
    """Bound a string to its column width (None stays None; empty becomes None)."""
    if value is None:
        return None
    value = str(value).strip()
    return value[:n] or None


def normalize_raw(
    raw: RawJob,
    *,
    authoritative: bool = False,
    canonical_url: str | None = None,
    remote_type: str | None = None,
    employment_type: str | None = None,
) -> NormalizedJob | None:
    """Shared RawJob -> NormalizedJob conversion with validation."""
    from app.jobs.canonical import canonicalize_url, detect_ats

    title = html.unescape(raw.title or "").strip()
    company = html.unescape(raw.company or "").strip()
    if not title or not company:
        return None
    if raw.is_lead:
        return None
    job_url = raw.job_url or raw.apply_url
    apply_url = raw.apply_url or raw.job_url
    canon = canonical_url or (canonicalize_url(apply_url or job_url) or None)
    if not canon:
        return None
    locations = list(raw.locations) if raw.locations else split_locations(raw.location_raw)
    remote = remote_type or raw.remote_type or infer_remote_type(raw.location_raw)
    ats_provider = raw.ats_provider
    ats_job_id = raw.ats_job_id
    if not (ats_provider and ats_job_id):
        detected = detect_ats(apply_url) or detect_ats(job_url) or detect_ats(canon)
        if detected:
            ats_provider, ats_job_id = detected
    emp = employment_type or raw.employment_type
    return NormalizedJob(
        source=raw.source[:64],
        source_job_id=_cut(raw.source_job_id, 255),
        title=title[:500],
        company=company[:255],
        description=(raw.description or "").strip() or None,
        location_raw=_cut(raw.location_raw, 500),
        locations=[loc[:200] for loc in locations][:20],
        remote_type=_cut(remote, 20),
        employment_type=_cut(emp, 40),
        experience_level=_cut(raw.experience_level, 20),
        skills=[str(s).strip()[:80] for s in raw.skills if str(s).strip()][:50],
        salary_min=raw.salary_min,
        salary_max=raw.salary_max,
        salary_currency=_cut(raw.salary_currency, 8),
        job_url=_cut(job_url, 1000),
        canonical_url=canon[:1000],
        apply_url=_cut(apply_url, 1000),
        ats_provider=_cut(ats_provider, 32),
        ats_job_id=_cut(str(ats_job_id) if ats_job_id else None, 255),
        posted_at=raw.posted_at,
        closes_at=raw.closes_at,
        company_domain=_cut(raw.company_domain, 255),
        company_website=_cut(raw.company_website, 500),
        company_description=raw.company_description,
        company_size=_cut(raw.company_size, 40),
        yc_batch=_cut(raw.yc_batch, 20),
        authoritative=authoritative or raw.authoritative,
        evidence=raw.evidence,
        raw=raw.raw,
    )


def parse_salary_text(text: str | None) -> tuple[float | None, float | None, str | None]:
    """Parse a salary string like '$120,000 - $150,000' or '₹20L-30L' conservatively."""
    if not text:
        return None, None, None
    import re

    currency = None
    if "$" in text or "usd" in text.lower():
        currency = "USD"
    elif "₹" in text or "inr" in text.lower():
        currency = "INR"
    elif "€" in text or "eur" in text.lower():
        currency = "EUR"
    elif "£" in text or "gbp" in text.lower():
        currency = "GBP"
    nums = re.findall(r"\d[\d,]*(?:\.\d+)?\s*[kK]?", text)
    values: list[float] = []
    for n in nums[:4]:
        raw = n.replace(",", "").strip()
        mult = 1.0
        if raw.lower().endswith("k"):
            mult = 1000.0
            raw = raw[:-1]
        try:
            v = float(raw) * mult
        except ValueError:
            continue
        if v >= 1000:
            values.append(v)
    if not values:
        return None, None, currency
    return min(values), max(values), currency
