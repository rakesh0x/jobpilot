from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import log_audit
from app.auth.deps import client_ip, get_current_user
from app.core.config import settings
from app.core.db import get_session
from app.core.deps import get_llm, get_storage_dep
from app.core.storage import Storage, new_storage_key
from app.models import Resume, User
from app.resumes.extract import (
    ScannedPDFError,
    UnsupportedResumeError,
    extract_text,
    parse_resume_text,
)
from app.schemas.resumes import ResumeOut

router = APIRouter(tags=["resumes"])

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_RESUMES_PER_USER = 3


async def _quota_check(session: AsyncSession, user_id: uuid.UUID, new_size: int) -> None:
    rows = (
        await session.execute(select(Resume.size, Resume.user_id))
    ).all()
    user_bytes = sum(int(r[0]) for r in rows if r[1] == user_id)
    total_bytes = sum(int(r[0]) for r in rows)
    if user_bytes + new_size > settings.USER_STORAGE_QUOTA_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Storage quota exceeded for your account")
    if total_bytes + new_size > settings.TOTAL_STORAGE_QUOTA_MB * 1024 * 1024:
        raise HTTPException(status_code=507, detail="Service storage quota reached; please try again later")


@router.post("/resumes", response_model=ResumeOut, status_code=201)
async def upload_resume(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    storage: Storage = Depends(get_storage_dep),
    llm=Depends(get_llm),
):
    filename = Path(file.filename or "resume").name[:255]
    ext = Path(filename).suffix.lower()
    if ext not in {".pdf", ".docx"}:
        raise HTTPException(status_code=415, detail="Only PDF and DOCX resumes are supported")
    data = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) == 0:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.MAX_UPLOAD_MB} MB limit")
    is_pdf = data[:5] == b"%PDF-"
    is_docx = data[:4] == b"PK\x03\x04"
    if ext == ".pdf" and not is_pdf:
        raise HTTPException(status_code=415, detail="File extension says PDF but content is not a PDF")
    if ext == ".docx" and not is_docx:
        raise HTTPException(status_code=415, detail="File extension says DOCX but content is not a DOCX")
    if not (is_pdf or is_docx):
        raise HTTPException(status_code=415, detail="File content is not a supported PDF or DOCX")

    await _quota_check(session, user.id, len(data))

    try:
        text = extract_text(data, filename)
    except ScannedPDFError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except UnsupportedResumeError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc

    mime = PDF_MIME if is_pdf else DOCX_MIME
    key = new_storage_key(filename)
    await storage.put(key, data, mime, user_id=str(user.id))
    sha256 = hashlib.sha256(data).hexdigest()
    resume = Resume(
        user_id=user.id,
        storage_key=key,
        filename=filename,
        mime=mime,
        size=len(data),
        sha256=sha256,
        extracted_text=text,
        parse_status="parsing",
    )
    session.add(resume)
    await session.flush()

    try:
        parsed = await parse_resume_text(text, llm=llm)
        resume.parsed_json = parsed
        if parsed.get("meta", {}).get("method") == "llm":
            resume.parse_status = "parsed"
        else:
            resume.parse_status = "parsed_heuristic"
    except Exception as exc:  # keep the upload, surface failure to parsing status
        resume.parse_status = "failed"
        resume.parsed_json = {"error": str(exc)}

    await session.flush()
    # Keep only the latest 3 resumes per user (storage quota).
    old = (
        await session.execute(
            select(Resume)
            .where(Resume.user_id == user.id)
            .order_by(Resume.created_at.desc(), Resume.id.desc())
        )
    ).scalars().all()
    for stale in old[MAX_RESUMES_PER_USER:]:
        await storage.delete(stale.storage_key)
        await session.delete(stale)

    await log_audit(
        session,
        "resume_upload",
        user_id=user.id,
        target=str(resume.id),
        meta={"filename": filename, "size": len(data)},
        ip=client_ip(request),
    )
    await session.commit()
    return ResumeOut.model_validate(resume)


@router.get("/resumes", response_model=list[ResumeOut])
async def list_resumes(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = (
        await session.execute(
            select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())
        )
    ).scalars().all()
    return [ResumeOut.model_validate(r) for r in rows]


@router.get("/resumes/{resume_id}/file")
async def download_resume(
    resume_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    storage: Storage = Depends(get_storage_dep),
):
    resume = await session.get(Resume, resume_id)
    if resume is None or resume.user_id != user.id:
        raise HTTPException(status_code=404, detail="Resume not found")
    obj = await storage.get(resume.storage_key)
    if obj is None:
        raise HTTPException(status_code=404, detail="Resume file not found")
    return Response(
        content=obj.data,
        media_type=resume.mime,
        headers={"Content-Disposition": f'attachment; filename="{resume.filename}"'},
    )
