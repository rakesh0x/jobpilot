from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.matching.requirements import extract_requirements, extract_requirements_rule_based
from app.matching.scorer import score_job
from app.matching.weights import merge_prefs, merge_weights
from app.models import CandidateProfile, Company, Job, Match, User, UserSettings

INLINE_REMATCH_LIMIT = 500


def profile_to_dict(profile: CandidateProfile | None) -> dict[str, Any]:
    if profile is None:
        return {}
    return {
        "full_name": profile.full_name,
        "location": profile.location,
        "experience_level": profile.experience_level,
        "years_experience": profile.years_experience,
        "target_roles": profile.target_roles or [],
        "preferred_locations": profile.preferred_locations or [],
        "remote_pref": profile.remote_pref,
        "employment_types": profile.employment_types or [],
        "salary_min": profile.salary_min,
        "salary_currency": profile.salary_currency,
        "skills": profile.skills or [],
        "education": profile.education or [],
        "experience": profile.experience or [],
        "projects": profile.projects or [],
        "certifications": profile.certifications or [],
        "achievements": profile.achievements or [],
    }


def job_to_dict(job: Job, company: Company | None = None) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "title": job.title,
        "description": job.description,
        "locations": job.locations or [],
        "location_raw": job.location_raw,
        "remote_type": job.remote_type,
        "employment_type": job.employment_type,
        "experience_level": job.experience_level,
        "skills": job.skills or [],
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
        "company_name": company.name if company else None,
        "is_agency": company.is_agency if company else False,
        "posted_at": job.posted_at,
        "first_discovered_at": job.first_discovered_at,
        "last_verified_at": job.last_verified_at,
        "hiring_confidence": job.hiring_confidence,
        "source": job.source,
    }


def requirements_from_job(job: Job) -> dict[str, Any]:
    if job.requirements:
        return dict(job.requirements)
    return extract_requirements_rule_based(
        title=job.title,
        description=job.description,
        locations=job.locations,
        location_raw=job.location_raw,
        remote_type=job.remote_type,
        employment_type=job.employment_type,
        experience_level=job.experience_level,
        skills=job.skills,
    )


async def ensure_requirements(
    session: AsyncSession, job: Job, llm: Any | None = None, *, allow_llm: bool = False
) -> dict[str, Any]:
    if job.requirements and not (allow_llm and job.requirements.get("method") == "rules"):
        return dict(job.requirements)
    if allow_llm and llm is not None:
        req = await extract_requirements(job_to_dict(job), llm=llm)
    else:
        req = extract_requirements_rule_based(
            title=job.title,
            description=job.description,
            locations=job.locations,
            location_raw=job.location_raw,
            remote_type=job.remote_type,
            employment_type=job.employment_type,
            experience_level=job.experience_level,
            skills=job.skills,
        )
    job.requirements = req
    return req


async def _settings_maps(
    session: AsyncSession, user_id: uuid.UUID
) -> tuple[dict[str, Any], dict[str, Any]]:
    us = await session.get(UserSettings, user_id)
    if us is None:
        return dict(merge_weights(None)), merge_prefs(None)
    return merge_weights(us.match_weights), merge_prefs(us.match_prefs)


def _match_row(
    user_id: uuid.UUID,
    job: Job,
    result: dict[str, Any],
    profile_version: int,
) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "job_id": job.id,
        "score": result["score"],
        "components": result["components"],
        "explanation": result["explanation"],
        "excluded": result["excluded"],
        "computed_at": utcnow(),
        "profile_version": profile_version,
    }


async def upsert_matches(session: AsyncSession, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    # Deduplicate by PK within a batch (last wins)
    dedup: dict[tuple[uuid.UUID, uuid.UUID], dict[str, Any]] = {}
    for row in rows:
        dedup[(row["user_id"], row["job_id"])] = row
    batch = list(dedup.values())
    for i in range(0, len(batch), 500):
        chunk = batch[i : i + 500]
        stmt = pg_insert(Match).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Match.user_id, Match.job_id],
            set_={
                "score": stmt.excluded.score,
                "components": stmt.excluded.components,
                "explanation": stmt.excluded.explanation,
                "excluded": stmt.excluded.excluded,
                "computed_at": stmt.excluded.computed_at,
                "profile_version": stmt.excluded.profile_version,
            },
        )
        await session.execute(stmt)


async def score_for_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    jobs: list[tuple[Job, Company | None]] | None = None,
    limit: int | None = None,
) -> int:
    profile = await session.get(CandidateProfile, user_id)
    if profile is None:
        return 0
    profile_dict = profile_to_dict(profile)
    weights, prefs = await _settings_maps(session, user_id)
    if jobs is None:
        stmt = (
            select(Job, Company)
            .outerjoin(Company, Company.id == Job.company_id)
            .where(Job.is_active.is_(True))
            .order_by(Job.first_discovered_at.desc(), Job.id)
        )
        if limit:
            stmt = stmt.limit(limit)
        jobs = [(row[0], row[1]) for row in (await session.execute(stmt)).all()]
    rows: list[dict[str, Any]] = []
    visible = 0
    for job, company in jobs:
        req = await ensure_requirements(session, job)
        result = score_job(
            profile_dict, job_to_dict(job, company), req, prefs=prefs, weights=weights
        ).as_dict()
        rows.append(_match_row(user_id, job, result, profile.profile_version))
        if not result["excluded"] and result["score"] >= prefs.get("min_score_to_show", 40):
            visible += 1
    await upsert_matches(session, rows)
    return visible


async def rematch_user(session: AsyncSession, user_id: uuid.UUID, *, inline: bool = False) -> int:
    limit = INLINE_REMATCH_LIMIT if inline else None
    count = await score_for_user(session, user_id, limit=limit)
    await session.commit()
    return count


async def match_job_for_all_users(session: AsyncSession, job_id: uuid.UUID) -> int:
    job = await session.get(Job, job_id)
    if job is None:
        return 0
    company = await session.get(Company, job.company_id) if job.company_id else None
    req = await ensure_requirements(session, job)
    job_dict = job_to_dict(job, company)
    stmt = (
        select(User, CandidateProfile, UserSettings)
        .join(CandidateProfile, CandidateProfile.user_id == User.id)
        .outerjoin(UserSettings, UserSettings.user_id == User.id)
        .where(User.deleted_at.is_(None))
    )
    rows: list[dict[str, Any]] = []
    visible = 0
    for user, profile, us in (await session.execute(stmt)).all():
        weights = merge_weights(us.match_weights if us else None)
        prefs = merge_prefs(us.match_prefs if us else None)
        result = score_job(
            profile_to_dict(profile), job_dict, req, prefs=prefs, weights=weights
        ).as_dict()
        rows.append(_match_row(user.id, job, result, profile.profile_version))
        if not result["excluded"] and result["score"] >= prefs.get("min_score_to_show", 40):
            visible += 1
    await upsert_matches(session, rows)
    return visible


def latest_material_version(versions: list[int]) -> int:
    return max(versions) if versions else 0
