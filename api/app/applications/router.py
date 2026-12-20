from __future__ import annotations

import json
import re
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import export, materials
from app.applications.service import (
    MATERIAL_KINDS,
    PREPARABLE_FROM,
    add_event,
    apply_update,
    create_application,
    get_owned,
    latest_materials,
    save_material,
    serialize_applications,
)
from app.audit.service import log_audit
from app.auth.deps import client_ip, get_current_user
from app.core import budgets
from app.core.db import get_session, get_sessionmaker
from app.core.llm import LLMError, build_llm
from app.matching.service import profile_to_dict  # noqa: F401  (kept for parity with other routers)
from app.models import ApplicationEvent, CandidateProfile, Company, Job, User
from app.schemas.applications import (
    ApplicationCreate,
    ApplicationOut,
    ApplicationUpdate,
    ApplyLinkOpenedOut,
    EventOut,
    MaterialOut,
    MaterialSaveIn,
)

router = APIRouter(prefix="/applications", tags=["applications"])
FILE_RE = re.compile(r"^(resume|cover_letter|answers)\.(docx|pdf)$")


def _ndjson(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode()


@router.get("", response_model=list[ApplicationOut])
async def list_applications(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    return await serialize_applications(session, user.id)


@router.post("", response_model=ApplicationOut)
async def create(
    body: ApplicationCreate,
    response: Response,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    row, created = await create_application(session, user.id, body.job_id, body.status)
    await session.commit()
    response.status_code = 201 if created else 200
    return (await serialize_applications(session, user.id, row.id))[0]


@router.get("/{application_id}", response_model=ApplicationOut)
async def get_one(
    application_id: uuid.UUID, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    await get_owned(session, user.id, application_id)
    return (await serialize_applications(session, user.id, application_id))[0]


@router.patch("/{application_id}", response_model=ApplicationOut)
async def patch(
    application_id: uuid.UUID,
    body: ApplicationUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    row = await get_owned(session, user.id, application_id)
    before = row.status
    await apply_update(session, row, body)
    if before != row.status and row.status == "applied":
        await log_audit(session, "application.marked_applied", user_id=user.id, target=str(row.id), ip=client_ip(request))
    await session.commit()
    return (await serialize_applications(session, user.id, application_id))[0]


@router.post("/{application_id}/apply-link-opened", response_model=ApplyLinkOpenedOut)
async def apply_link_opened(
    application_id: uuid.UUID, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    """Log that the user opened the official application. Never changes status: only 'mark as applied' does."""
    row = await get_owned(session, user.id, application_id)
    event = await add_event(session, row, "apply_link_opened")
    await session.commit()
    return ApplyLinkOpenedOut(application_id=row.id, status=row.status, event_id=event.id)


@router.get("/{application_id}/events", response_model=list[EventOut])
async def events(
    application_id: uuid.UUID, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    await get_owned(session, user.id, application_id)
    rows = (
        await session.execute(
            select(ApplicationEvent)
            .where(ApplicationEvent.application_id == application_id)
            .order_by(ApplicationEvent.created_at.desc())
        )
    ).scalars().all()
    return rows


@router.post("/{application_id}/materials/generate")
async def generate(
    application_id: uuid.UUID, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    """Streams NDJSON: {"type":"chunk","text"} ... then {"type":"done","materials":[...],"flagged":[...]}
    (fetch + ReadableStream on the client; EventSource cannot send the bearer header)."""
    app_row = await get_owned(session, user.id, application_id)
    job = await session.get(Job, app_row.job_id)
    profile = await session.get(CandidateProfile, user.id)
    if job is None:
        raise HTTPException(404, "Job not found")
    if profile is None or not (profile.skills or profile.experience or profile.education or profile.projects):
        raise HTTPException(422, "Complete and confirm your profile before preparing an application.")
    llm = build_llm(session)
    if not llm.available:
        raise HTTPException(503, "AI generation is not configured on this server.")
    try:
        await budgets.check_budget(session, "llm")
    except budgets.BudgetExceeded:
        raise HTTPException(429, "AI limit reached — try later.") from None

    company = await session.get(Company, job.company_id) if job.company_id else None
    profile_json = materials.confirmed_profile(profile)
    prompt = materials.build_user_prompt(profile_json, job, company.name if company else None)
    if app_row.status in PREPARABLE_FROM:
        old = app_row.status
        app_row.status = "preparing"
        await add_event(session, app_row, "status_changed", from_status=old, to_status="preparing")
    await add_event(session, app_row, "materials_generating")
    await session.commit()
    user_id, app_id = user.id, app_row.id

    async def stream() -> AsyncIterator[bytes]:
        # The request-scoped session may already be closed once streaming starts, so use our own.
        async with get_sessionmaker()() as s:
            text = ""
            try:
                async for chunk in build_llm(s).stream_text(system=materials.SYSTEM, user=prompt):
                    text += chunk
                    yield _ndjson({"type": "chunk", "text": chunk})
                await s.commit()  # persist usage accounting
            except (LLMError, budgets.BudgetExceeded) as exc:
                yield _ndjson({"type": "error", "message": f"AI limit reached or unavailable — try later. ({exc})"})
                return
            except Exception:
                yield _ndjson({"type": "error", "message": "Generation failed. Please try again."})
                return
            sections = materials.split_sections(text)
            if not any(sections.values()):
                yield _ndjson({"type": "error", "message": "The model returned no usable sections. Please try again."})
                return
            saved = []
            for kind in MATERIAL_KINDS:
                if sections[kind]:
                    saved.append(await save_material(s, app_id, kind, sections[kind]))
            row = await get_owned(s, user_id, app_id)
            await add_event(s, row, "materials_generated")
            await s.commit()
            yield _ndjson(
                {
                    "type": "done",
                    "materials": [MaterialOut.model_validate(m).model_dump(mode="json") for m in saved],
                    "flagged": materials.fact_guard(sections["resume"], profile_json),
                }
            )

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


@router.get("/{application_id}/materials", response_model=list[MaterialOut])
async def list_materials(
    application_id: uuid.UUID, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    await get_owned(session, user.id, application_id)
    return await latest_materials(session, application_id)


@router.put("/{application_id}/materials/{kind}", response_model=MaterialOut)
async def put_material(
    application_id: uuid.UUID,
    kind: str,
    body: MaterialSaveIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if kind not in MATERIAL_KINDS:
        raise HTTPException(404, "Unknown material kind")
    row = await get_owned(session, user.id, application_id)
    mat = await save_material(session, application_id, kind, body.content_md)
    await add_event(session, row, "materials_saved", note=f"{kind} v{mat.version}")
    await session.commit()
    return mat


@router.get("/{application_id}/materials/{filename}")
async def download_material(
    application_id: uuid.UUID,
    filename: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    m = FILE_RE.match(filename)
    if not m:
        raise HTTPException(404, "Use <kind>.docx or <kind>.pdf")
    kind, ext = m.groups()
    row = await get_owned(session, user.id, application_id)
    mats = {x.kind: x for x in await latest_materials(session, application_id)}
    if kind not in mats:
        raise HTTPException(404, "Nothing saved for this document yet")
    job = await session.get(Job, row.job_id)
    title = f"{kind.replace('_', ' ').title()} - {job.title if job else 'Application'}"
    if ext == "docx":
        data = export.to_docx(mats[kind].content_md, title)
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        data = export.to_pdf(mats[kind].content_md, title)
        mime = "application/pdf"
    return Response(
        data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{kind}.{ext}"', "Cache-Control": "no-store"}
    )
