from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import log_audit
from app.auth.deps import client_ip, get_current_user
from app.core.db import get_session
from app.matching.service import rematch_user
from app.matching.weights import merge_prefs, merge_weights, validate_weights
from app.models import User
from app.profiles.service import (
    get_or_create_profile,
    get_or_create_settings,
    save_profile_update,
)
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.schemas.settings import (
    MatchPrefs,
    MatchWeights,
    SettingsOut,
    SettingsUpdate,
    SuggestionApplyIn,
    SuggestionApplyOut,
)
from app.sync.queue import PRIORITY, enqueue_task

log = logging.getLogger("jobpilot.settings")
router = APIRouter(tags=["settings"])


def _settings_out(us) -> SettingsOut:
    return SettingsOut(
        notify_email=us.notify_email,
        digest_frequency=us.digest_frequency,
        source_prefs=us.source_prefs,
        match_weights=MatchWeights(**merge_weights(us.match_weights)),
        match_prefs=MatchPrefs(**merge_prefs(us.match_prefs)),
    )


async def _schedule_rematch(session: AsyncSession, user_id, profile_version: int, *, inline: bool = True) -> int:
    await enqueue_task(
        session,
        "rematch_user",
        {"user_id": str(user_id)},
        priority=PRIORITY["rematch_user"],
        idempotency_key=f"rematch:{user_id}:{profile_version}",
    )
    await session.commit()
    if not inline:
        return 0
    try:
        return await rematch_user(session, user_id, inline=True)
    except Exception as exc:
        log.warning("inline rematch failed: %s", exc)
        await session.rollback()
        return 0


@router.get("/settings", response_model=SettingsOut)
async def get_settings_route(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    us = await get_or_create_settings(session, user.id)
    await session.commit()
    return _settings_out(us)


@router.put("/settings", response_model=SettingsOut)
async def update_settings(
    payload: SettingsUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    us = await get_or_create_settings(session, user.id)
    profile = await get_or_create_profile(session, user.id)
    changed_matching = False
    if payload.notify_email is not None:
        us.notify_email = payload.notify_email
    if payload.digest_frequency is not None:
        us.digest_frequency = payload.digest_frequency
    if payload.source_prefs is not None:
        us.source_prefs = payload.source_prefs
    if payload.match_weights is not None:
        us.match_weights = payload.match_weights.model_dump()
        changed_matching = True
    if payload.match_prefs is not None:
        us.match_prefs = payload.match_prefs.model_dump()
        changed_matching = True
    await log_audit(session, "settings_change", user_id=user.id, target=str(user.id), ip=client_ip(request))
    if changed_matching:
        profile.profile_version = (profile.profile_version or 0) + 1
        await session.flush()
        await _schedule_rematch(session, user.id, profile.profile_version)
    else:
        await session.commit()
    await session.refresh(us)
    return _settings_out(us)


@router.post("/suggestions/apply", response_model=SuggestionApplyOut)
async def apply_suggestion(
    payload: SuggestionApplyIn,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Apply a one-click feedback suggestion (profile / match_prefs / match_weights)."""
    us = await get_or_create_settings(session, user.id)
    profile = await get_or_create_profile(session, user.id)
    changed_matching = False

    if payload.match_prefs is not None:
        merged = {**merge_prefs(us.match_prefs), **payload.match_prefs}
        try:
            validated = MatchPrefs.model_validate(merged)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid match preferences: {exc}") from exc
        us.match_prefs = validated.model_dump()
        changed_matching = True
    if payload.match_weights is not None:
        merged_weights = {**merge_weights(us.match_weights), **payload.match_weights}
        try:
            validated_w = MatchWeights(**validate_weights(merged_weights))
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid match weights: {exc}") from exc
        us.match_weights = validated_w.model_dump()
        changed_matching = True
    if payload.profile is not None:
        current = ProfileOut.model_validate(profile).model_dump()
        for field in (
            "full_name",
            "email",
            "phone",
            "linkedin_url",
            "github_url",
            "portfolio_url",
            "location",
            "experience_level",
            "years_experience",
            "target_roles",
            "preferred_locations",
            "remote_pref",
            "employment_types",
            "salary_min",
            "salary_currency",
            "skills",
            "education",
            "experience",
            "projects",
            "certifications",
            "achievements",
        ):
            if field in payload.profile:
                current[field] = payload.profile[field]
        try:
            profile_update = ProfileUpdate.model_validate(current)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid profile change: {exc}") from exc
        await save_profile_update(session, user.id, profile_update)
        changed_matching = True

    profile.profile_version = (profile.profile_version or 0) + 1
    await log_audit(
        session,
        "settings_change",
        user_id=user.id,
        target="suggestion",
        meta={"source": payload.source},
        ip=client_ip(request),
    )
    rematched = 0
    if changed_matching:
        await session.flush()
        rematched = await _schedule_rematch(session, user.id, profile.profile_version)
    else:
        await session.commit()
    await session.refresh(us)
    await session.refresh(profile)
    return SuggestionApplyOut(
        settings=_settings_out(us),
        profile=ProfileOut.model_validate(profile),
        rematch_inline=rematched,
    )
