from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.jobs.feed import build_card
from app.models import (
    Application,
    ApplicationEvent,
    ApplicationMaterial,
    Company,
    Job,
    Match,
    UserJobState,
)
from app.schemas.applications import ApplicationOut, ApplicationUpdate, MaterialOut

MATERIAL_KINDS = ("resume", "cover_letter", "answers")
# Statuses a "prepare" action may upgrade from; it never downgrades or touches applied+.
PREPARABLE_FROM = {"interested", "saved"}


async def add_event(
    session: AsyncSession,
    app_row: Application,
    kind: str,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    note: str | None = None,
) -> ApplicationEvent:
    event = ApplicationEvent(
        application_id=app_row.id, kind=kind, from_status=from_status, to_status=to_status, note=note
    )
    session.add(event)
    await session.flush()
    return event


async def get_owned(session: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
    row = await session.get(Application, application_id)
    if row is None or row.user_id != user_id:  # same 404 for "not yours" and "missing": no existence leak
        raise HTTPException(status_code=404, detail="Application not found")
    return row


async def create_application(
    session: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, status: str
) -> tuple[Application, bool]:
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    existing = (
        await session.execute(
            select(Application).where(Application.user_id == user_id, Application.job_id == job_id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False
    row = Application(user_id=user_id, job_id=job_id, status=status)
    if status == "applied":
        row.applied_at = utcnow()
    session.add(row)
    await session.flush()
    await add_event(session, row, "created", to_status=status)
    return row, True


async def apply_update(session: AsyncSession, row: Application, patch: ApplicationUpdate) -> Application:
    data = patch.model_dump(exclude_unset=True)
    old = row.status
    new = data.get("status")
    if new and new != old:
        row.status = new
        if new == "applied" and row.applied_at is None and "applied_at" not in data:
            row.applied_at = utcnow()
        await add_event(session, row, "status_changed", from_status=old, to_status=new)
    if "applied_at" in data:
        row.applied_at = data["applied_at"]
    if "next_follow_up_at" in data:
        row.next_follow_up_at = data["next_follow_up_at"]
        await add_event(session, row, "follow_up_set", note=str(data["next_follow_up_at"]))
    if "notes" in data and data["notes"] != row.notes:
        row.notes = data["notes"]
        await add_event(session, row, "note_updated")
    row.updated_at = utcnow()
    await session.flush()
    return row


async def latest_materials(session: AsyncSession, application_id: uuid.UUID) -> list[ApplicationMaterial]:
    newest = (
        select(ApplicationMaterial.kind, func.max(ApplicationMaterial.version).label("v"))
        .where(ApplicationMaterial.application_id == application_id)
        .group_by(ApplicationMaterial.kind)
        .subquery()
    )
    rows = (
        await session.execute(
            select(ApplicationMaterial).join(
                newest,
                and_(ApplicationMaterial.kind == newest.c.kind, ApplicationMaterial.version == newest.c.v),
            ).where(ApplicationMaterial.application_id == application_id)
        )
    ).scalars().all()
    return sorted(rows, key=lambda m: MATERIAL_KINDS.index(m.kind) if m.kind in MATERIAL_KINDS else 9)


async def save_material(
    session: AsyncSession, application_id: uuid.UUID, kind: str, content_md: str
) -> ApplicationMaterial:
    current = (
        await session.execute(
            select(func.max(ApplicationMaterial.version)).where(
                ApplicationMaterial.application_id == application_id, ApplicationMaterial.kind == kind
            )
        )
    ).scalar()
    row = ApplicationMaterial(application_id=application_id, kind=kind, content_md=content_md, version=(current or 0) + 1)
    session.add(row)
    await session.flush()
    return row


async def serialize_applications(
    session: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID | None = None
) -> list[ApplicationOut]:
    stmt = (
        select(Application, Job, Company, Match, UserJobState)
        .join(Job, Job.id == Application.job_id)
        .outerjoin(Company, Company.id == Job.company_id)
        .outerjoin(Match, and_(Match.job_id == Job.id, Match.user_id == user_id))
        .outerjoin(UserJobState, and_(UserJobState.job_id == Job.id, UserJobState.user_id == user_id))
        .where(Application.user_id == user_id)
        .order_by(Application.updated_at.desc())
    )
    if application_id is not None:
        stmt = stmt.where(Application.id == application_id)
    out: list[ApplicationOut] = []
    for app_row, job, company, match, state in (await session.execute(stmt)).all():
        mats = await latest_materials(session, app_row.id)
        out.append(
            ApplicationOut(
                id=app_row.id,
                job_id=app_row.job_id,
                status=app_row.status,
                applied_at=app_row.applied_at,
                next_follow_up_at=app_row.next_follow_up_at,
                notes=app_row.notes,
                created_at=app_row.created_at,
                updated_at=app_row.updated_at,
                job=build_card(job, company, match, state, app_row),
                materials=[MaterialOut.model_validate(m) for m in mats],
            )
        )
    return out

