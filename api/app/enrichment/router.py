from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.db import get_session
from app.core.time import utcnow
from app.models import Company, User
from app.sync.queue import PRIORITY, enqueue_task

router = APIRouter(prefix="/companies", tags=["enrichment"])


@router.post("/{company_id}/enrich")
async def enrich(
    company_id: uuid.UUID,
    scan: bool = False,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Queue domain verification (and, only if `scan=true`, a robots-respecting scan of the company's own pages).
    Runs in the worker, once per company per day."""
    if await session.get(Company, company_id) is None:
        raise HTTPException(404, "Company not found")
    task = await enqueue_task(
        session, "enrich_company", {"company_id": str(company_id), "scan": scan},
        priority=PRIORITY["enrich_company"], idempotency_key=f"enrich-user:{company_id}:{scan}:{utcnow().date().isoformat()}",
    )
    await session.commit()
    return {"queued": task is not None, "scan": scan}
