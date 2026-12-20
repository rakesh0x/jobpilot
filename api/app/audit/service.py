from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.models import AuditLog, User


async def log_audit(
    session: AsyncSession,
    action: str,
    *,
    user_id=None,
    target: str | None = None,
    meta: dict | None = None,
    ip: str | None = None,
) -> None:
    session.add(AuditLog(user_id=user_id, action=action, target=target, meta=meta, ip=ip))


async def anonymize_user_audit(session: AsyncSession, user_id, user_ref_hash: str) -> None:
    """Keep the audit rows (history) but detach them from the deleted user."""
    await session.execute(
        update(AuditLog).where(AuditLog.user_id == user_id).values(user_id=None, meta={"user_ref": user_ref_hash})
    )
    # fetch users only to keep signature honest when needed by callers
    await session.execute(select(User.id).where(User.id == user_id))
    _ = utcnow
