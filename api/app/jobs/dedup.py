from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlparse

from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import ensure_utc, utcnow
from app.jobs.canonical import canonicalize_url, detect_ats, normalize_title_for_dedup
from app.matching.ontology import (
    canonicalize_skill,
    extract_skills_from_text,
    is_agency_text,
    normalize_company_name,
)
from app.matching.requirements import extract_requirements_rule_based
from app.matching.scorer import (
    base_hiring_confidence,
    confidence_band,
    decay_confidence,
    is_stale,
)
from app.models import Company, Job, JobSource
from app.sources.base import NormalizedJob

MAX_RAW_BYTES = 32 * 1024

AUTHORITATIVE_SOURCES = {
    "greenhouse",
    "lever",
    "ashby",
    "workable",
    "smartrecruiters",
    "yc",
    "remotive",
    "remoteok",
    "jobicy",
    "himalayas",
    "wwr",
    "workingnomads",
}


@dataclass
class UpsertOutcome:
    job: Job
    created: bool
    changed: bool
    company: Company
    company_created: bool = False


def extract_domain(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = urlparse(url if "://" in url else "https://" + url).hostname or ""
    except Exception:
        return None
    host = host.lower().removeprefix("www.")
    return host or None


def trim_raw(raw: dict | None) -> dict:
    if not raw:
        return {}
    text = json.dumps(raw, default=str, ensure_ascii=False)
    if len(text.encode("utf-8")) <= MAX_RAW_BYTES:
        return raw
    preview = text[: MAX_RAW_BYTES - 200]
    return {"truncated": True, "preview": preview}


def content_hash(job: NormalizedJob) -> str:
    payload = "|".join(
        str(v or "")
        for v in (
            job.title,
            job.description,
            job.location_raw,
            job.salary_min,
            job.salary_max,
            job.salary_currency,
            job.employment_type,
            job.remote_type,
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def get_or_create_company(
    session: AsyncSession,
    name: str,
    *,
    domain: str | None = None,
    website: str | None = None,
    description: str | None = None,
    size_range: str | None = None,
    yc_batch: str | None = None,
    source_ref: dict | None = None,
) -> tuple[Company, bool]:
    clean_name = (name or "").strip() or "Unknown Company"
    normalized = normalize_company_name(clean_name)
    if not domain and website:
        domain = extract_domain(website)
    if not domain and source_ref and source_ref.get("domain"):
        domain = str(source_ref["domain"]).lower()
    domain = domain.lower().removeprefix("www.") if domain else None

    company = None
    if domain:
        company = (
            await session.execute(
                select(Company).where(Company.normalized_name == normalized, Company.domain == domain)
            )
        ).scalars().first()
    if company is None:
        company = (
            await session.execute(
                select(Company).where(Company.normalized_name == normalized).order_by(Company.domain.is_(None))
            )
        ).scalars().first()
    if company is not None:
        # fill nulls only, never overwrite
        if not company.domain and domain:
            company.domain = domain
        if not company.website and (website or domain):
            company.website = website or (f"https://{domain}" if domain else None)
        if not company.description and description:
            company.description = description[:2000]
        if not company.size_range and size_range:
            company.size_range = size_range
        if not company.yc_batch and yc_batch:
            company.yc_batch = yc_batch
        if company.is_agency is False and is_agency_text(description, clean_name):
            company.is_agency = True
        if source_ref:
            refs = list(company.source_refs or [])
            if source_ref not in refs and len(refs) < 20:
                refs.append(source_ref)
                company.source_refs = refs
        return company, False

    agency = is_agency_text(description, clean_name)
    company = Company(
        name=clean_name,
        normalized_name=normalized,
        domain=domain,
        website=website or (f"https://{domain}" if domain else None),
        description=(description or "")[:2000] or None,
        size_range=size_range,
        yc_batch=yc_batch,
        is_agency=agency,
        source_refs=[source_ref] if source_ref else [],
    )
    session.add(company)
    await session.flush()
    return company, True


def _primary_location(job: Job) -> str:
    if job.locations:
        return str(job.locations[0]).strip().lower()
    return (job.location_raw or "").strip().lower()


async def _find_existing(
    session: AsyncSession,
    norm: NormalizedJob,
    company_id: uuid.UUID,
    canonical_url: str,
    ats_provider: str | None,
    ats_job_id: str | None,
) -> Job | None:
    # 1. (ats_provider, ats_job_id)
    if ats_provider and ats_job_id:
        job = (
            await session.execute(
                select(Job).where(Job.ats_provider == ats_provider, Job.ats_job_id == ats_job_id)
            )
        ).scalars().first()
        if job:
            return job
    # 2. canonical_url
    if canonical_url:
        job = (
            await session.execute(select(Job).where(Job.canonical_url == canonical_url))
        ).scalars().first()
        if job:
            return job
    # 3. fuzzy: same company, normalized title, primary location, within 30 days
    norm_title = normalize_title_for_dedup(norm.title)
    if not norm_title:
        return None
    cutoff = utcnow() - timedelta(days=30)
    candidates = (
        await session.execute(
            select(Job).where(Job.company_id == company_id, Job.first_discovered_at >= cutoff)
        )
    ).scalars().all()
    new_loc = (norm.locations[0] if norm.locations else norm.location_raw or "").strip().lower()
    for cand in candidates:
        cand_title = normalize_title_for_dedup(cand.title)
        if not cand_title:
            continue
        title_ratio = fuzz.token_set_ratio(norm_title, cand_title)
        if title_ratio < 90:
            continue
        cand_loc = _primary_location(cand)
        if new_loc and cand_loc:
            if new_loc != cand_loc and not (set(re.findall(r"\w+", new_loc)) & set(re.findall(r"\w+", cand_loc))):
                continue
        elif bool(new_loc) != bool(cand_loc):
            continue
        return cand
    return None


async def _attach_job_source(
    session: AsyncSession,
    job: Job,
    norm: NormalizedJob,
    source_key: str,
    now: datetime,
) -> None:
    source_job_id = norm.source_job_id
    conditions = [JobSource.job_id == job.id, JobSource.source == source_key]
    if source_job_id is None:
        conditions.append(JobSource.source_job_id.is_(None))
    else:
        conditions.append(JobSource.source_job_id == source_job_id)
    row = (await session.execute(select(JobSource).where(*conditions))).scalars().first()
    url = norm.job_url or norm.apply_url
    if row is None:
        session.add(
            JobSource(
                job_id=job.id,
                source=source_key,
                source_url=url,
                source_job_id=source_job_id,
                first_seen_at=now,
                last_seen_at=now,
            )
        )
    else:
        row.last_seen_at = now
        if url and not row.source_url:
            row.source_url = url


async def _recompute_confidence(session: AsyncSession, job: Job, now: datetime) -> None:
    sources = (
        await session.execute(select(JobSource.source).where(JobSource.job_id == job.id))
    ).scalars().all()
    source_keys = set(sources) | {job.source}
    base = max(base_hiring_confidence(s, job.ats_provider) for s in source_keys if s) if source_keys else 50
    if (job.source or "") in {"hn"} and not job.ats_provider:
        base = min(base, 80)
    verified = ensure_utc(job.last_verified_at) or ensure_utc(job.first_discovered_at) or now
    job.hiring_confidence = decay_confidence(base, verified, now)


def _skills_for(norm: NormalizedJob) -> list[str]:
    skills = [canonicalize_skill(s) for s in (norm.skills or []) if s and s.strip()]
    if not skills:
        skills = extract_skills_from_text(f"{norm.title}\n{norm.description or ''}")
    out: list[str] = []
    for s in skills:
        if s and s not in out:
            out.append(s)
    return out[:40]


def _requirements_for(job_values: dict) -> dict:
    return extract_requirements_rule_based(
        title=job_values.get("title") or "",
        description=job_values.get("description"),
        locations=job_values.get("locations"),
        location_raw=job_values.get("location_raw"),
        remote_type=job_values.get("remote_type"),
        employment_type=job_values.get("employment_type"),
        experience_level=job_values.get("experience_level"),
        skills=job_values.get("skills"),
    )


async def upsert_job(
    session: AsyncSession,
    norm: NormalizedJob,
    *,
    source_key: str | None = None,
    now: datetime | None = None,
) -> UpsertOutcome:
    now = now or utcnow()
    source_key = source_key or norm.source
    canonical = norm.canonical_url or canonicalize_url(norm.job_url or norm.apply_url)
    if not canonical:
        fallback_id = norm.source_job_id or hashlib.sha1(
            f"{norm.title}|{norm.company}".encode()
        ).hexdigest()[:12]
        canonical = f"https://jobpilot.local/{source_key}/{fallback_id}"
    ats = None
    if norm.ats_provider and norm.ats_job_id:
        ats = (norm.ats_provider.lower(), str(norm.ats_job_id))
    else:
        ats = detect_ats(norm.apply_url) or detect_ats(norm.job_url) or detect_ats(canonical)
    ats_provider, ats_job_id = ats if ats else (None, None)
    authoritative = bool(norm.authoritative or source_key in AUTHORITATIVE_SOURCES)
    if source_key in {"tavily_indeed", "tavily_linkedin", "indeed_upload", "hn"}:
        authoritative = bool(norm.authoritative)

    company, company_created = await get_or_create_company(
        session,
        norm.company,
        domain=norm.company_domain,
        website=norm.company_website,
        description=norm.company_description,
        size_range=norm.company_size,
        yc_batch=norm.yc_batch,
        source_ref={"source": source_key, "url": norm.job_url or norm.apply_url},
    )

    existing = await _find_existing(session, norm, company.id, canonical, ats_provider, ats_job_id)
    skills = _skills_for(norm)
    new_hash = content_hash(norm)

    if existing is not None:
        job = existing
        changed = False
        # Null-fill (never overwrite non-null with null)
        fill_fields = (
            "location_raw",
            "remote_type",
            "employment_type",
            "experience_level",
            "salary_min",
            "salary_max",
            "salary_currency",
            "job_url",
            "apply_url",
            "posted_at",
            "closes_at",
        )
        for field in fill_fields:
            value = getattr(norm, field)
            if getattr(job, field) is None and value is not None:
                setattr(job, field, value)
                changed = True
        if not job.description and norm.description:
            job.description = norm.description
            changed = True
        elif norm.description and job.description and job.content_hash != new_hash:
            # refreshed description from source
            job.description = norm.description
            changed = True
        if not job.locations and norm.locations:
            job.locations = norm.locations
            changed = True
        if skills and not (job.skills or []):
            job.skills = skills
        elif skills:
            merged_skills = list(job.skills or [])
            for s in skills:
                if s not in merged_skills:
                    merged_skills.append(s)
            job.skills = merged_skills[:40]
        if ats_provider and not job.ats_provider:
            job.ats_provider, job.ats_job_id = ats_provider, ats_job_id
        if not job.company_id:
            job.company_id = company.id
        if not job.source_job_id and norm.source_job_id:
            job.source_job_id = norm.source_job_id
        if norm.locations and job.locations and norm.locations != job.locations:
            # keep original locations but fill if empty handled above
            pass
        if not job.requirements or changed:
            job.requirements = _requirements_for(
                {
                    "title": job.title,
                    "description": job.description,
                    "locations": job.locations,
                    "location_raw": job.location_raw,
                    "remote_type": job.remote_type,
                    "employment_type": job.employment_type,
                    "experience_level": job.experience_level,
                    "skills": job.skills,
                }
            )
        job.content_hash = new_hash if changed else (job.content_hash or new_hash)
        if changed:
            job.raw = trim_raw(norm.raw) or job.raw
        job.last_seen_at = now
        if authoritative:
            job.last_verified_at = now
        job.missed_syncs = 0
        if not job.is_active:
            job.is_active = True
            job.expired_at = None
            job.expiry_reason = None
            changed = True
        job.is_stale = is_stale(job, now)
        await _attach_job_source(session, job, norm, source_key, now)
        await session.flush()
        await _recompute_confidence(session, job, now)
        await session.flush()
        return UpsertOutcome(job=job, created=False, changed=changed, company=company, company_created=company_created)

    job_values = {
        "company_id": company.id,
        "title": norm.title.strip()[:500],
        "description": norm.description,
        "location_raw": norm.location_raw,
        "locations": norm.locations or [],
        "remote_type": norm.remote_type,
        "employment_type": norm.employment_type,
        "experience_level": norm.experience_level,
        "skills": skills,
        "salary_min": norm.salary_min,
        "salary_max": norm.salary_max,
        "salary_currency": norm.salary_currency,
        "job_url": norm.job_url,
        "canonical_url": canonical,
        "apply_url": norm.apply_url,
        "source": source_key,
        "source_job_id": norm.source_job_id,
        "ats_provider": ats_provider,
        "ats_job_id": ats_job_id,
        "posted_at": norm.posted_at,
        "first_discovered_at": now,
        "last_seen_at": now,
        "last_verified_at": now if authoritative else None,
        "closes_at": norm.closes_at,
        "is_active": True,
        "is_stale": False,
        "hiring_confidence": decay_confidence(
            base_hiring_confidence(source_key, ats_provider), now, now
        ),
        "requirements": None,
        "content_hash": new_hash,
        "raw": trim_raw(norm.raw),
        "missed_syncs": 0,
    }
    job_values["requirements"] = _requirements_for(job_values)
    job = Job(**job_values)
    job.is_stale = is_stale(job, now)
    session.add(job)
    await session.flush()
    await _attach_job_source(session, job, norm, source_key, now)
    await session.flush()
    await _recompute_confidence(session, job, now)
    await session.flush()
    return UpsertOutcome(job=job, created=True, changed=True, company=company, company_created=company_created)


async def count_active_jobs(session: AsyncSession) -> int:
    return int(
        (await session.execute(select(func.count()).select_from(Job).where(Job.is_active.is_(True)))).scalar_one()
    )


__all__ = [
    "upsert_job",
    "get_or_create_company",
    "UpsertOutcome",
    "canonicalize_url",
    "detect_ats",
    "trim_raw",
    "content_hash",
    "extract_domain",
    "confidence_band",
]
