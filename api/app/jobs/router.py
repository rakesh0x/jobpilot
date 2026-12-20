from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.db import get_session
from app.jobs.feed import FeedFilters, get_feed, get_job_detail
from app.jobs.feedback import FEEDBACK_REASONS, build_suggestions
from app.matching.weights import merge_prefs
from app.models import (
    CandidateProfile,
    Company,
    Job,
    MatchFeedback,
    User,
    UserJobState,
    UserSettings,
)
from app.schemas.jobs import (
    FeedbackIn,
    FeedbackOut,
    FeedOut,
    HideIn,
    JobDetailOut,
    SaveOut,
)
from app.sync.queue import PRIORITY, enqueue_task

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=FeedOut)
async def list_jobs(
    q: str | None = None,
    skills: str | None = None,
    location: str | None = None,
    remote: str | None = None,
    job_type: str | None = Query(None, alias="type"),
    level: str | None = None,
    size: str | None = None,
    source: str | None = None,
    min_score: int | None = Query(None, ge=0, le=100),
    posted_within: int | None = Query(None, ge=0, le=3650),
    include_stale: bool | None = None,
    sort: str = "best_fit",
    saved: bool = False,
    hidden: bool = False,
    excluded: bool = False,
    cursor: str | None = None,
    limit: int = Query(25, ge=1, le=50),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    skill_list = [s.strip() for s in (skills or "").split(",") if s.strip()]
    filters = FeedFilters(
        q=q,
        skills=skill_list,
        location=location,
        remote=remote,
        employment_type=job_type,
        level=level,
        size=size,
        source=source,
        min_score=min_score,
        posted_within=posted_within,
        include_stale=include_stale,
        sort=sort,
        saved=saved,
        hidden=hidden,
        excluded=excluded,
        cursor=cursor,
        limit=limit,
    )
    try:
        items, next_cursor = await get_feed(session, user.id, filters)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return FeedOut(items=items, next_cursor=next_cursor)


@router.get("/{job_id}", response_model=JobDetailOut)
async def job_detail(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    detail = await get_job_detail(session, user.id, job_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return detail


async def _job_or_404(session: AsyncSession, job_id: uuid.UUID) -> Job:
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


async def _state(session: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> UserJobState:
    state = await session.get(UserJobState, (user_id, job_id))
    if state is None:
        state = UserJobState(user_id=user_id, job_id=job_id, saved=False, hidden=False, hidden_reasons=[])
        session.add(state)
        await session.flush()
    return state


@router.post("/{job_id}/save", response_model=SaveOut)
async def save_job(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await _job_or_404(session, job_id)
    state = await _state(session, user.id, job_id)
    state.saved = True
    await session.commit()
    return SaveOut(job_id=job_id, saved=True, hidden=state.hidden, hidden_reasons=list(state.hidden_reasons or []))


@router.post("/{job_id}/unsave", response_model=SaveOut)
async def unsave_job(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await _job_or_404(session, job_id)
    state = await _state(session, user.id, job_id)
    state.saved = False
    await session.commit()
    return SaveOut(job_id=job_id, saved=False, hidden=state.hidden, hidden_reasons=list(state.hidden_reasons or []))


@router.post("/{job_id}/hide", response_model=SaveOut)
async def hide_job(
    job_id: uuid.UUID,
    payload: HideIn | None = None,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await _job_or_404(session, job_id)
    state = await _state(session, user.id, job_id)
    reasons = [r for r in (payload.reasons if payload else []) if r]
    state.hidden = True
    state.hidden_reasons = reasons
    if "stale_listing" in reasons:
        await enqueue_task(
            session,
            "verify_job",
            {"job_id": str(job_id), "reason": "user_reports"},
            priority=PRIORITY["verify_job"],
            idempotency_key=f"verify:{job_id}",
        )
    await session.commit()
    return SaveOut(job_id=job_id, saved=state.saved, hidden=True, hidden_reasons=reasons)


@router.post("/{job_id}/unhide", response_model=SaveOut)
async def unhide_job(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await _job_or_404(session, job_id)
    state = await _state(session, user.id, job_id)
    state.hidden = False
    state.hidden_reasons = []
    await session.commit()
    return SaveOut(job_id=job_id, saved=state.saved, hidden=False, hidden_reasons=[])


@router.post("/{job_id}/feedback", response_model=FeedbackOut)
async def job_feedback(
    job_id: uuid.UUID,
    payload: FeedbackIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    job = await _job_or_404(session, job_id)
    reasons = [r for r in payload.reasons if r]
    invalid = [r for r in reasons if r not in FEEDBACK_REASONS]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unknown feedback reason(s): {', '.join(invalid)}")
    company = await session.get(Company, job.company_id) if job.company_id else None
    profile = await session.get(CandidateProfile, user.id)
    us = await session.get(UserSettings, user.id)
    prefs = merge_prefs(us.match_prefs if us else None)
    feedback = MatchFeedback(
        user_id=user.id,
        job_id=job_id,
        rating=payload.rating,
        reasons=reasons,
        note=payload.note,
    )
    session.add(feedback)
    await session.flush()
    if "stale_listing" in reasons:
        await enqueue_task(
            session,
            "verify_job",
            {"job_id": str(job_id), "reason": "user_reports"},
            priority=PRIORITY["verify_job"],
            idempotency_key=f"verify:{job_id}",
        )
    suggestions = build_suggestions(job, company, profile, prefs, payload.rating, reasons)
    await session.commit()
    return FeedbackOut(feedback_id=feedback.id, rating=payload.rating, suggestions=suggestions, rematch_inline=0)
