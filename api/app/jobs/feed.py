from __future__ import annotations

import base64
import html
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import bleach
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.matching.scorer import confidence_band
from app.matching.weights import merge_prefs
from app.models import (
    Application,
    Company,
    CompanyContact,
    Job,
    JobSource,
    Match,
    UserJobState,
    UserSettings,
)
from app.schemas.jobs import (
    CompanyMini,
    CompanyOut,
    FreshnessOut,
    JobCardOut,
    JobDetailOut,
    JobSourceOut,
    MatchOut,
    UserJobStateOut,
)

ALLOWED_TAGS = [
    "p",
    "br",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "b",
    "i",
    "a",
    "h1",
    "h2",
    "h3",
    "h4",
    "blockquote",
    "code",
    "pre",
    "span",
    "div",
    "table",
    "thead",
    "tbody",
    "tr",
    "td",
    "th",
]


def sanitize_description(text: str | None) -> str | None:
    if not text:
        return None
    if "<" in text and ">" in text:
        return bleach.clean(
            text,
            tags=ALLOWED_TAGS,
            attributes={"a": ["href", "rel", "target"]},
            protocols=["http", "https", "mailto"],
            strip=True,
        )
    escaped = html.escape(text)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", escaped) if p.strip()]
    if not paragraphs:
        return None
    return "".join(f"<p>{p.replace(chr(10), '<br>')}</p>" for p in paragraphs)


def _snippet(description: str | None, length: int = 220) -> str | None:
    if not description:
        return None
    text = re.sub(r"<[^>]+>", " ", description)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None
    if len(text) <= length:
        return text
    return text[:length].rsplit(" ", 1)[0] + "…"


def encode_cursor(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).decode()


def decode_cursor(cursor: str) -> dict[str, Any]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode())
        data = json.loads(raw.decode())
        if not isinstance(data, dict):
            raise ValueError
        return data
    except Exception as exc:
        raise ValueError("Invalid cursor") from exc


@dataclass
class FeedFilters:
    q: str | None = None
    skills: list[str] = field(default_factory=list)
    location: str | None = None
    remote: str | None = None
    employment_type: str | None = None
    level: str | None = None
    size: str | None = None
    source: str | None = None
    min_score: int | None = None
    posted_within: int | None = None
    include_stale: bool | None = None
    sort: str = "best_fit"
    saved: bool = False
    hidden: bool = False
    excluded: bool = False
    cursor: str | None = None
    limit: int = 25


def build_card(
    job: Job,
    company: Company | None,
    match: Match | None,
    state: UserJobState | None,
    application: Application | None,
) -> JobCardOut:
    company_mini = None
    if company is not None:
        company_mini = CompanyMini(
            id=company.id,
            name=company.name,
            domain=company.domain,
            website=company.website,
            is_agency=company.is_agency,
            size_range=company.size_range,
        )
    location = job.location_raw or (", ".join(job.locations) if job.locations else None)
    return JobCardOut(
        id=job.id,
        title=job.title,
        company=company_mini,
        location=location,
        locations=list(job.locations or []),
        remote_type=job.remote_type,
        employment_type=job.employment_type,
        experience_level=job.experience_level,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        source=job.source,
        posted_at=job.posted_at,
        first_discovered_at=job.first_discovered_at,
        last_verified_at=job.last_verified_at,
        is_active=job.is_active,
        is_stale=job.is_stale,
        hiring_confidence=job.hiring_confidence,
        confidence_band=confidence_band(job.hiring_confidence),
        job_url=job.job_url,
        apply_url=job.apply_url or job.job_url,
        skills=list(job.skills or []),
        snippet=_snippet(job.description),
        match=(
            MatchOut(
                score=match.score,
                components=match.components,
                explanation=match.explanation,
                excluded=match.excluded,
                computed_at=match.computed_at,
                profile_version=match.profile_version,
            )
            if match is not None
            else None
        ),
        saved=bool(state.saved) if state else False,
        hidden=bool(state.hidden) if state else False,
        hidden_reasons=list(state.hidden_reasons or []) if state else [],
        application_id=application.id if application else None,
        application_status=application.status if application else None,
    )


async def get_feed(
    session: AsyncSession, user_id: uuid.UUID, filters: FeedFilters
) -> tuple[list[JobCardOut], str | None]:
    us = await session.get(UserSettings, user_id)
    prefs = merge_prefs(us.match_prefs if us else None)

    sort = filters.sort if filters.sort in {"best_fit", "newest", "confidence"} else "best_fit"
    include_stale = filters.include_stale if filters.include_stale is not None else bool(prefs["include_stale"])
    min_score = filters.min_score if filters.min_score is not None else int(prefs["min_score_to_show"])

    stmt = (
        select(Job, Company, Match, UserJobState, Application)
        .select_from(Match)
        .join(Job, Job.id == Match.job_id)
        .outerjoin(Company, Company.id == Job.company_id)
        .outerjoin(
            UserJobState,
            and_(UserJobState.job_id == Job.id, UserJobState.user_id == user_id),
        )
        .outerjoin(
            Application,
            and_(Application.job_id == Job.id, Application.user_id == user_id),
        )
        .where(Match.user_id == user_id)
    )

    stmt = stmt.where(Match.excluded.is_(filters.excluded))
    if filters.hidden:
        stmt = stmt.where(UserJobState.hidden.is_(True))
    else:
        stmt = stmt.where(or_(UserJobState.hidden.is_(False), UserJobState.hidden.is_(None)))

    if filters.saved:
        stmt = stmt.where(UserJobState.saved.is_(True))
    else:
        if not filters.hidden:
            stmt = stmt.where(Job.is_active.is_(True))
        if not include_stale:
            stmt = stmt.where(Job.is_stale.is_(False))

    if not filters.saved and not filters.excluded:
        stmt = stmt.where(Match.score >= min_score)
    elif filters.excluded and filters.min_score is not None:
        stmt = stmt.where(Match.score >= filters.min_score)

    if filters.q:
        pattern = f"%{filters.q.strip()}%"
        stmt = stmt.where(
            or_(
                Job.title.ilike(pattern),
                Company.name.ilike(pattern),
                Job.description.ilike(pattern),
                func.array_to_string(Job.skills, ",").ilike(pattern),
            )
        )
    if filters.skills:
        from app.matching.ontology import canonicalize_skill

        skills = [canonicalize_skill(s) for s in filters.skills if s and s.strip()]
        if skills:
            stmt = stmt.where(Job.skills.overlap(skills))
    if filters.location:
        pattern = f"%{filters.location.strip()}%"
        stmt = stmt.where(
            or_(
                Job.location_raw.ilike(pattern),
                func.array_to_string(Job.locations, ",").ilike(pattern),
            )
        )
    if filters.remote:
        stmt = stmt.where(Job.remote_type == filters.remote.lower())
    if filters.employment_type:
        stmt = stmt.where(Job.employment_type == filters.employment_type.lower())
    if filters.level:
        stmt = stmt.where(
            or_(
                Job.experience_level == filters.level.lower(),
                Job.requirements["seniority"].astext == filters.level.lower(),
            )
        )
    if filters.size:
        stmt = stmt.where(Company.size_range.ilike(f"%{filters.size.strip()}%"))
    if filters.source:
        stmt = stmt.where(Job.source == filters.source)
    if filters.posted_within is not None and filters.posted_within > 0:
        cutoff = utcnow() - timedelta(days=filters.posted_within)
        stmt = stmt.where(
            or_(
                Job.posted_at >= cutoff,
                and_(Job.posted_at.is_(None), Job.first_discovered_at >= cutoff),
            )
        )

    cursor = decode_cursor(filters.cursor) if filters.cursor else None
    if sort == "best_fit":
        stmt = stmt.order_by(Match.score.desc(), Job.id.asc())
        if cursor and "s" in cursor and "id" in cursor:
            cur_id = uuid.UUID(str(cursor["id"]))
            s = int(cursor["s"])
            stmt = stmt.where(or_(Match.score < s, and_(Match.score == s, Job.id > cur_id)))
    elif sort == "newest":
        stmt = stmt.order_by(Job.first_discovered_at.desc(), Job.id.asc())
        if cursor and "t" in cursor and "id" in cursor:
            cur_id = uuid.UUID(str(cursor["id"]))
            from datetime import datetime

            ts = datetime.fromisoformat(str(cursor["t"]))
            stmt = stmt.where(
                or_(
                    Job.first_discovered_at < ts,
                    and_(Job.first_discovered_at == ts, Job.id > cur_id),
                )
            )
    else:
        stmt = stmt.order_by(Job.hiring_confidence.desc(), Job.id.asc())
        if cursor and "c" in cursor and "id" in cursor:
            cur_id = uuid.UUID(str(cursor["id"]))
            c = int(cursor["c"])
            stmt = stmt.where(
                or_(Job.hiring_confidence < c, and_(Job.hiring_confidence == c, Job.id > cur_id))
            )

    limit = max(1, min(int(filters.limit or 25), 50))
    stmt = stmt.limit(limit + 1)
    rows = (await session.execute(stmt)).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [build_card(job, company, match, state, app) for job, company, match, state, app in rows]
    next_cursor = None
    if has_more and rows:
        job, _, match, _, _ = rows[-1]
        if sort == "best_fit":
            next_cursor = encode_cursor({"s": match.score, "id": str(job.id)})
        elif sort == "newest":
            next_cursor = encode_cursor({"t": job.first_discovered_at.isoformat(), "id": str(job.id)})
        else:
            next_cursor = encode_cursor({"c": job.hiring_confidence, "id": str(job.id)})
    return items, next_cursor


async def get_job_detail(
    session: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID
) -> JobDetailOut | None:
    row = (
        await session.execute(
            select(Job, Company, Match, UserJobState, Application)
            .select_from(Job)
            .outerjoin(Company, Company.id == Job.company_id)
            .outerjoin(
                Match,
                and_(Match.job_id == Job.id, Match.user_id == user_id),
            )
            .outerjoin(
                UserJobState,
                and_(UserJobState.job_id == Job.id, UserJobState.user_id == user_id),
            )
            .outerjoin(
                Application,
                and_(Application.job_id == Job.id, Application.user_id == user_id),
            )
            .where(Job.id == job_id)
        )
    ).first()
    if row is None:
        return None
    job, company, match, state, app = row
    card = build_card(job, company, match, state, app)
    sources = (
        await session.execute(
            select(JobSource).where(JobSource.job_id == job.id).order_by(JobSource.last_seen_at.desc())
        )
    ).scalars().all()
    contacts = []
    if company is not None:
        contact_rows = (
            await session.execute(
                select(CompanyContact).where(CompanyContact.company_id == company.id).limit(20)
            )
        ).scalars().all()
        contacts = [
            {
                "id": str(c.id),
                "name": c.name,
                "title": c.title,
                "linkedin_url": c.linkedin_url,
                "email": c.email,
                "source": c.source,
                "source_url": c.source_url,
                "confidence": c.confidence,
            }
            for c in contact_rows
            if c.confidence in {"published", "verified"}
        ]
    return JobDetailOut(
        **card.model_dump(),
        description=job.description,
        description_html=sanitize_description(job.description),
        requirements=job.requirements,
        company_detail=CompanyOut.model_validate(company) if company else None,
        sources=[
            JobSourceOut.model_validate(s) for s in sources
        ],
        freshness=FreshnessOut(
            posted_at=job.posted_at,
            first_discovered_at=job.first_discovered_at,
            last_seen_at=job.last_seen_at,
            last_verified_at=job.last_verified_at,
            closes_at=job.closes_at,
            expired_at=job.expired_at,
            expiry_reason=job.expiry_reason,
            is_stale=job.is_stale,
        ),
        user_state=UserJobStateOut(
            saved=bool(state.saved) if state else False,
            hidden=bool(state.hidden) if state else False,
            hidden_reasons=list(state.hidden_reasons or []) if state else [],
            seen_at=state.seen_at if state else None,
        ),
        contacts=contacts,
    )
