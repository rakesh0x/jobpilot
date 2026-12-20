from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import log_audit
from app.auth.deps import client_ip, get_current_user
from app.core.config import settings
from app.core.db import get_session
from app.core.deps import get_llm
from app.core.storage import Storage, get_storage
from app.models import CandidateProfile, ProfileImport, Resume, User
from app.profiles.imports import (
    MAX_ZIP_BYTES,
    ImportError_,
    _github_owner,
    parse_linkedin_export,
    portfolio_url_valid,
)
from app.profiles.service import (
    apply_profile_suggestions,
    confirm_item,
    get_or_create_profile,
    save_profile_update,
)
from app.resumes.extract import build_profile_from_extraction, parse_resume_text
from app.schemas.profile import (
    ConfirmItemOut,
    LinkedInTextIn,
    ProfileImportOut,
    ProfileOut,
    ProfileUpdate,
    UrlImportIn,
)
from app.sync.queue import PRIORITY, enqueue_task

log = logging.getLogger("jobpilot.profiles")

router = APIRouter(prefix="/profile", tags=["profile"])


async def _bump_and_rematch(
    session: AsyncSession, user: User, profile: CandidateProfile, *, inline: bool = True
) -> int:
    profile.profile_version = (profile.profile_version or 0) + 1
    await session.flush()
    await enqueue_task(
        session,
        "rematch_user",
        {"user_id": str(user.id)},
        priority=PRIORITY["rematch_user"],
        idempotency_key=f"rematch:{user.id}:{profile.profile_version}",
    )
    await session.commit()
    rematched = 0
    if inline:
        try:
            from app.matching.service import score_for_user

            rematched = await score_for_user(session, user.id, limit=500)
            await session.commit()
        except Exception as exc:  # inline rematch must never fail the request
            log.warning("inline rematch failed: %s", exc)
            await session.rollback()
    return rematched


@router.get("", response_model=ProfileOut)
async def get_profile(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    profile = await get_or_create_profile(session, user.id)
    await session.commit()
    return ProfileOut.model_validate(profile)


@router.put("", response_model=ProfileOut)
async def update_profile(
    payload: ProfileUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    profile = await save_profile_update(session, user.id, payload)
    await log_audit(session, "profile_change", user_id=user.id, target=str(user.id), ip=client_ip(request))
    await _bump_and_rematch(session, user, profile)
    await session.refresh(profile)
    return ProfileOut.model_validate(profile)


@router.post("/from-resume/{resume_id}", response_model=ProfileOut)
async def profile_from_resume(
    resume_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    resume = await session.get(Resume, resume_id)
    if resume is None or resume.user_id != user.id:
        raise HTTPException(status_code=404, detail="Resume not found")
    parsed = resume.parsed_json or {}
    data = parsed.get("profile")
    if not data:
        raise HTTPException(status_code=422, detail="Resume has not been parsed successfully")
    profile = await get_or_create_profile(session, user.id)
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
        "skills",
        "education",
        "experience",
        "projects",
        "certifications",
        "achievements",
    ):
        if field in data:
            setattr(profile, field, data[field])
    profile.source_resume_id = resume.id
    await log_audit(
        session, "profile_import", user_id=user.id, target=str(resume.id), meta={"kind": "resume"}, ip=client_ip(request)
    )
    await _bump_and_rematch(session, user, profile)
    await session.refresh(profile)
    return ProfileOut.model_validate(profile)


@router.get("/imports", response_model=list[ProfileImportOut])
async def list_imports(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    rows = (
        await session.execute(
            select(ProfileImport)
            .where(ProfileImport.user_id == user.id)
            .order_by(ProfileImport.created_at.desc())
            .limit(20)
        )
    ).scalars().all()
    return [ProfileImportOut.model_validate(r) for r in rows]


@router.post("/imports/linkedin-export", response_model=ProfileImportOut, status_code=201)
async def import_linkedin_export(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    data = await file.read(MAX_ZIP_BYTES + 1)
    try:
        parsed = parse_linkedin_export(data)
    except ImportError_ as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    profile = await get_or_create_profile(session, user.id)
    profile, added, conflicts = await apply_profile_suggestions(
        session, user.id, parsed["profile"], "linkedin_export"
    )
    imp = ProfileImport(
        user_id=user.id,
        kind="linkedin_export",
        status="completed",
        extracted_json={"counts": parsed["counts"], "added": added, "conflicts": conflicts},
    )
    session.add(imp)
    await log_audit(
        session,
        "profile_import",
        user_id=user.id,
        target="linkedin_export",
        meta={"added": added},
        ip=client_ip(request),
    )
    await _bump_and_rematch(session, user, profile)
    await session.refresh(imp)
    return ProfileImportOut.model_validate(imp)


@router.post("/imports/linkedin-text", response_model=ProfileImportOut, status_code=201)
async def import_linkedin_text(
    payload: LinkedInTextIn,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    llm=Depends(get_llm),
):
    parsed = await parse_resume_text(payload.text, llm=llm)
    fragment = build_profile_from_extraction(
        parsed["extraction"], source="linkedin_text", confirmed=False
    )
    profile = await get_or_create_profile(session, user.id)
    profile, added, conflicts = await apply_profile_suggestions(session, user.id, fragment, "linkedin_text")
    imp = ProfileImport(
        user_id=user.id,
        kind="linkedin_text",
        status="completed",
        extracted_json={
            "added": added,
            "conflicts": conflicts,
            "method": parsed["meta"].get("method"),
            "suggested_skills": [s.get("name") for s in fragment.get("skills") or []],
        },
    )
    session.add(imp)
    await log_audit(
        session,
        "profile_import",
        user_id=user.id,
        target="linkedin_text",
        meta={"added": added},
        ip=client_ip(request),
    )
    await _bump_and_rematch(session, user, profile)
    await session.refresh(imp)
    return ProfileImportOut.model_validate(imp)


async def _queue_url_import(
    session: AsyncSession, user: User, kind: str, url: str
) -> ProfileImport:
    imp = ProfileImport(
        user_id=user.id, kind=kind, status="pending", extracted_json={"url": url}
    )
    session.add(imp)
    await session.flush()
    await enqueue_task(
        session,
        "import_profile",
        {"import_id": str(imp.id)},
        priority=PRIORITY["import_profile"],
        idempotency_key=f"import:{imp.id}",
    )
    await session.commit()
    await session.refresh(imp)
    return imp


@router.post("/imports/github", response_model=ProfileImportOut, status_code=202)
async def import_github(
    payload: UrlImportIn,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if not _github_owner(payload.url):
        raise HTTPException(status_code=422, detail="Enter a valid GitHub profile URL (https://github.com/username)")
    imp = await _queue_url_import(session, user, "github", payload.url)
    await log_audit(
        session, "profile_import", user_id=user.id, target="github", meta={"url": payload.url}, ip=client_ip(request)
    )
    await session.commit()
    return ProfileImportOut.model_validate(imp)


@router.post("/imports/portfolio", response_model=ProfileImportOut, status_code=202)
async def import_portfolio(
    payload: UrlImportIn,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if not portfolio_url_valid(payload.url):
        raise HTTPException(status_code=422, detail="Enter a valid http(s) portfolio URL")
    imp = await _queue_url_import(session, user, "portfolio", payload.url)
    await log_audit(
        session, "profile_import", user_id=user.id, target="portfolio", meta={"url": payload.url}, ip=client_ip(request)
    )
    await session.commit()
    return ProfileImportOut.model_validate(imp)


@router.post("/items/{item_id}/confirm", response_model=ConfirmItemOut)
async def confirm_profile_item(
    item_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    profile = await get_or_create_profile(session, user.id)
    found = await confirm_item(session, user.id, item_id)
    if not found:
        raise HTTPException(status_code=404, detail="Profile item not found")
    await log_audit(
        session,
        "profile_change",
        user_id=user.id,
        target=item_id,
        meta={"action": "confirm_item"},
        ip=client_ip(request),
    )
    rematched = await _bump_and_rematch(session, user, profile)
    await session.refresh(profile)
    return ConfirmItemOut(profile=ProfileOut.model_validate(profile), rematch_inline=rematched)


# silence unused import warning for Storage/get_storage used by type checkers in tests
_ = (Storage, get_storage, settings)
