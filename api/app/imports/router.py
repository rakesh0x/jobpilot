from __future__ import annotations

import csv
import io
import json
from email import policy
from email.parser import BytesParser

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import log_audit
from app.auth.deps import client_ip, get_current_user
from app.core.config import settings
from app.core.db import get_session
from app.jobs.ingest import ingest_raw
from app.matching.service import score_for_user
from app.models import Company, Job, User
from app.schemas.imports import ImportOut
from app.sources.base import RawJob, SyncContext, future_deadline
from app.sources.registry import get_connector
from app.sources.stubs._export import ExportConnector
from app.sources.stubs.indeed_upload import IndeedUploadConnector, parse_indeed_html

router = APIRouter(prefix="/imports", tags=["imports"])
MAX_RECORDS = 500


async def _read(file: UploadFile) -> bytes:
    data = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if not data:
        raise HTTPException(422, "Uploaded file is empty")
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {settings.MAX_UPLOAD_MB} MB limit")
    return data


def html_from_upload(data: bytes, filename: str) -> str:
    """Return the HTML of a saved page: plain .html as-is; .mhtml unwrapped from its MIME container."""
    if filename.lower().endswith(".mhtml") or data[:200].lstrip().lower().startswith((b"from:", b"mime-version", b"content-type")):
        msg = BytesParser(policy=policy.default).parsebytes(data)
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                return part.get_content()
        raise HTTPException(422, "No HTML found in that MHTML file")
    return data.decode("utf-8", errors="replace")


def records_from_upload(data: bytes, filename: str) -> list[dict]:
    name = filename.lower()
    text = data.decode("utf-8-sig", errors="replace")
    try:
        if name.endswith(".json"):
            parsed = json.loads(text)
            parsed = parsed.get("jobs", parsed) if isinstance(parsed, dict) else parsed
            return [r for r in parsed if isinstance(r, dict)]
        if name.endswith(".csv"):
            return list(csv.DictReader(io.StringIO(text)))
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, f"Could not parse {filename}: {exc}") from exc
    raise HTTPException(415, "Upload a .csv or .json export")


async def _finish(session, user: User, request: Request, source: str, result, filename: str) -> ImportOut:
    # Match the importing user's profile against just these jobs right away; everyone else is matched by the worker.
    visible = 0
    if result.job_ids:
        rows = (
            await session.execute(
                select(Job, Company).outerjoin(Company, Company.id == Job.company_id).where(Job.id.in_(result.job_ids))
            )
        ).all()
        visible = await score_for_user(session, user.id, jobs=[(r[0], r[1]) for r in rows])
    await log_audit(
        session, "import", user_id=user.id, target=source,
        meta={"filename": filename, "parsed": result.parsed, "created": result.created}, ip=client_ip(request),
    )
    await session.commit()
    return ImportOut(
        source=source, parsed=result.parsed, created=result.created, updated=result.updated,
        duplicates=result.duplicates, skipped=result.skipped, visible_matches=visible,
    )


@router.post("/indeed", response_model=ImportOut)
async def import_indeed(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """A page the user saved themselves (.html/.mhtml). Parsed here; the file is never stored."""
    name = file.filename or "indeed.html"
    if not name.lower().endswith((".html", ".htm", ".mhtml")):
        raise HTTPException(415, "Upload the saved page as .html or .mhtml")
    raws = parse_indeed_html(html_from_upload(await _read(file), name))
    if not raws:
        raise HTTPException(422, "No job cards found. Save the Indeed results page with 'Save page as…' and try again.")
    connector = get_connector("indeed_upload")
    assert isinstance(connector, IndeedUploadConnector)
    return await _finish(session, user, request, "indeed_upload", await ingest_raw(session, connector, raws[:MAX_RECORDS]), name)


@router.post("/{source}", response_model=ImportOut)
async def import_export(
    source: str,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """A CSV/JSON export the user obtained from a Tier-3 site (Cutshort, Instahyre, Wellfound, Internshala, Unstop, Jobright)."""
    connector = get_connector(source)
    if not isinstance(connector, ExportConnector):
        raise HTTPException(404, f"{source} does not accept imports")
    name = file.filename or "export.json"
    records = records_from_upload(await _read(file), name)[:MAX_RECORDS]
    if not records:
        raise HTTPException(422, "The export contains no records")
    # A fresh instance per request: connectors are process-wide singletons, so never put one user's export on them.
    scoped = type(connector)({"export": records})
    ctx = SyncContext(source_key=source, http=None, cache=None, budget=None, deadline=future_deadline(30), max_records=MAX_RECORDS)  # type: ignore[arg-type]
    raws: list[RawJob] = [raw async for raw in scoped.fetch(ctx)]
    connector = scoped
    return await _finish(session, user, request, source, await ingest_raw(session, connector, raws), name)
