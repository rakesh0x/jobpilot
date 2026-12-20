from __future__ import annotations

from fastapi import APIRouter

from app.core.time import utcnow

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz():
    """Uptime / keep-warm check. Deliberately never touches the database."""
    return {"status": "ok", "service": "jobpilot-api", "time": utcnow().isoformat()}
