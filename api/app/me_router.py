from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import log_audit
from app.auth.deps import client_ip, get_current_user
from app.core.db import get_session
from app.core.deps import get_storage_dep
from app.core.security import hash_user_ref
from app.core.storage import Storage
from app.core.time import utcnow
from app.matching.weights import merge_prefs, merge_weights
from app.models import (
    Application,
    ApplicationEvent,
    ApplicationMaterial,
    AuditLog,
    CandidateProfile,
    DiscoveryRequest,
    MatchFeedback,
    ProfileImport,
    Resume,
    User,
    UserJobState,
    UserSettings,
)
from app.profiles.service import get_or_create_profile, get_or_create_settings
from app.schemas.profile import ProfileOut
from app.schemas.settings import MatchPrefs, MatchWeights, SettingsOut

router = APIRouter(prefix="/me", tags=["me"])


def _json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


@router.get("/export")
async def export_me(
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    storage: Storage = Depends(get_storage_dep),
):
    profile = await get_or_create_profile(session, user.id)
    settings_row = await get_or_create_settings(session, user.id)
    resumes = (
        await session.execute(
            select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())
        )
    ).scalars().all()
    states = (
        await session.execute(select(UserJobState).where(UserJobState.user_id == user.id))
    ).scalars().all()
    feedback = (
        await session.execute(select(MatchFeedback).where(MatchFeedback.user_id == user.id))
    ).scalars().all()
    applications = (
        await session.execute(select(Application).where(Application.user_id == user.id))
    ).scalars().all()
    app_ids = [a.id for a in applications]
    events: list[ApplicationEvent] = []
    materials: list[ApplicationMaterial] = []
    if app_ids:
        events = (
            await session.execute(
                select(ApplicationEvent).where(ApplicationEvent.application_id.in_(app_ids))
            )
        ).scalars().all()
        materials = (
            await session.execute(
                select(ApplicationMaterial).where(ApplicationMaterial.application_id.in_(app_ids))
            )
        ).scalars().all()
    imports = (
        await session.execute(select(ProfileImport).where(ProfileImport.user_id == user.id))
    ).scalars().all()
    discoveries = (
        await session.execute(
            select(DiscoveryRequest).where(DiscoveryRequest.user_id == user.id)
        )
    ).scalars().all()

    manifest = {
        "exported_at": utcnow().isoformat(),
        "user": {
            "id": str(user.id),
            "email": user.email,
            "is_admin": user.is_admin,
            "created_at": user.created_at.isoformat(),
        },
        "profile": ProfileOut.model_validate(profile).model_dump(mode="json"),
        "settings": SettingsOut(
            notify_email=settings_row.notify_email,
            digest_frequency=settings_row.digest_frequency,
            source_prefs=settings_row.source_prefs,
            match_weights=MatchWeights(**merge_weights(settings_row.match_weights)),
            match_prefs=MatchPrefs(**merge_prefs(settings_row.match_prefs)),
        ).model_dump(mode="json"),
        "resumes": [
            {
                "id": str(r.id),
                "filename": r.filename,
                "mime": r.mime,
                "size": r.size,
                "sha256": r.sha256,
                "parse_status": r.parse_status,
                "parsed_json": r.parsed_json,
                "extracted_text": r.extracted_text,
                "created_at": r.created_at.isoformat(),
                "file": f"resumes/{r.id}_{r.filename}",
            }
            for r in resumes
        ],
        "applications": [
            {
                "id": str(a.id),
                "job_id": str(a.job_id),
                "status": a.status,
                "applied_at": a.applied_at.isoformat() if a.applied_at else None,
                "next_follow_up_at": a.next_follow_up_at.isoformat() if a.next_follow_up_at else None,
                "notes": a.notes,
                "created_at": a.created_at.isoformat(),
                "updated_at": a.updated_at.isoformat(),
                "events": [
                    {
                        "id": str(e.id),
                        "kind": e.kind,
                        "from_status": e.from_status,
                        "to_status": e.to_status,
                        "note": e.note,
                        "created_at": e.created_at.isoformat(),
                    }
                    for e in events
                    if e.application_id == a.id
                ],
                "materials": [
                    {
                        "id": str(m.id),
                        "kind": m.kind,
                        "version": m.version,
                        "content_md": m.content_md,
                        "created_at": m.created_at.isoformat(),
                    }
                    for m in materials
                    if m.application_id == a.id
                ],
            }
            for a in applications
        ],
        "saved_jobs": [str(s.job_id) for s in states if s.saved],
        "hidden_jobs": [
            {"job_id": str(s.job_id), "reasons": list(s.hidden_reasons or [])}
            for s in states
            if s.hidden
        ],
        "feedback": [
            {
                "id": str(f.id),
                "job_id": str(f.job_id),
                "rating": f.rating,
                "reasons": list(f.reasons or []),
                "note": f.note,
                "created_at": f.created_at.isoformat(),
            }
            for f in feedback
        ],
        "profile_imports": [
            {
                "id": str(i.id),
                "kind": i.kind,
                "status": i.status,
                "created_at": i.created_at.isoformat(),
            }
            for i in imports
        ],
        "discovery_requests": [
            {
                "id": str(d.id),
                "status": d.status,
                "dispatch_status": d.dispatch_status,
                "created_at": d.created_at.isoformat(),
            }
            for d in discoveries
        ],
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, default=_json_default))
        for r in resumes:
            obj = await storage.get(r.storage_key)
            if obj is not None:
                zf.writestr(f"resumes/{r.id}_{r.filename}", obj.data)
    await log_audit(session, "export", user_id=user.id, target=str(user.id), ip=client_ip(request))
    await session.commit()
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="jobpilot-export.zip"'},
    )


@router.delete("")
async def delete_me(
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    storage: Storage = Depends(get_storage_dep),
):
    user_id = user.id
    user_ref = hash_user_ref(str(user_id))
    ip = client_ip(request)
    # Remove stored bytes first (postgres/local/s3 backends).
    await storage.delete_user(str(user_id))
    # Keep audit history but only attached to the user hash.
    await session.execute(
        update(AuditLog)
        .where(AuditLog.user_id == user_id)
        .values(user_id=None, target=None, meta={"user_ref": user_ref})
    )
    # Explicitly drop user-owned rows (DB cascades also cover these) then the user.
    await session.execute(delete(SessionModel).where(SessionModel.user_id == user_id))
    await session.execute(delete(Resume).where(Resume.user_id == user_id))
    await session.execute(delete(ProfileImport).where(ProfileImport.user_id == user_id))
    await session.execute(delete(MatchFeedback).where(MatchFeedback.user_id == user_id))
    await session.execute(delete(Application).where(Application.user_id == user_id))
    await session.execute(delete(DiscoveryRequest).where(DiscoveryRequest.user_id == user_id))
    await session.execute(delete(UserJobState).where(UserJobState.user_id == user_id))
    await session.execute(delete(CandidateProfile).where(CandidateProfile.user_id == user_id))
    await session.execute(delete(UserSettings).where(UserSettings.user_id == user_id))
    await session.execute(delete(User).where(User.id == user_id))
    session.add(AuditLog(user_id=None, action="account_deleted", target=None, meta={"user_ref": user_ref}, ip=ip))
    await session.commit()
    return JSONResponse({"deleted": True})


from app.models import Session as SessionModel  # noqa: E402  (avoid name clash with sessions)
