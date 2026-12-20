from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.time import ensure_utc, human_age, utcnow
from app.models import Source, WorkerRun
from app.schemas.discovery import SourceHealthOut, SyncStatusOut
from app.sources.registry import all_connectors, get_connector


def connector_status(source: Source) -> tuple[list[str], str]:
    connector = get_connector(source.key)
    missing: list[str] = []
    if connector is not None:
        missing = connector.missing_keys()
        reason_override = connector.disabled_reason() if not missing else None
    else:
        reason_override = "unknown source"
    if not source.enabled:
        return missing, "disabled"
    if source.paused_reason:
        return missing, "paused"
    if missing:
        return missing, f"disabled: missing {', '.join(missing)}"
    if reason_override:
        return missing, reason_override
    if source.last_error:
        return missing, "degraded"
    if source.last_attempt_at is None:
        return missing, "idle"
    return missing, "ok"


async def ensure_sources(session: AsyncSession) -> list[Source]:
    """Create source rows for every registered connector if missing."""
    existing = {s.key: s for s in (await session.execute(select(Source))).scalars().all()}
    changed = False
    for connector in all_connectors():
        if connector.key in existing:
            continue
        row = Source(
            key=connector.key,
            enabled=connector.default_enabled,
            interval_minutes=connector.default_interval_min,
            rate_limit_per_min=connector.default_rate_limit_per_min,
            max_seconds_per_run=settings.CONNECTOR_MAX_SECONDS,
            max_records_per_run=settings.CONNECTOR_MAX_RECORDS,
            config={},
            cursor={},
            paused_reason=None,
        )
        session.add(row)
        existing[connector.key] = row
        changed = True
    if changed:
        await session.flush()
    return list(existing.values())


async def compute_sync_status(session: AsyncSession) -> SyncStatusOut:
    sources = (await session.execute(select(Source).order_by(Source.key))).scalars().all()
    source_health: list[SourceHealthOut] = []
    for s in sources:
        missing, status = connector_status(s)
        source_health.append(
            SourceHealthOut(
                key=s.key,
                enabled=s.enabled,
                paused=bool(s.paused_reason),
                paused_reason=s.paused_reason,
                interval_minutes=s.interval_minutes,
                last_attempt_at=s.last_attempt_at,
                last_success_at=s.last_success_at,
                last_count=s.last_count,
                last_error=s.last_error,
                consecutive_failures=s.consecutive_failures,
                status=status,
            )
        )
    last_ok = (
        await session.execute(
            select(WorkerRun)
            .where(WorkerRun.status.in_(["succeeded", "partial"]), WorkerRun.finished_at.is_not(None))
            .order_by(WorkerRun.started_at.desc())
            .limit(1)
        )
    ).scalars().first()
    last_run = (
        await session.execute(select(WorkerRun).order_by(WorkerRun.started_at.desc()).limit(1))
    ).scalars().first()
    now = utcnow()
    last_ok_at = ensure_utc(last_ok.finished_at) if last_ok else None
    overdue = True
    overdue_hours: float | None = None
    if last_ok_at is not None:
        age = now - last_ok_at
        overdue_hours = round(age.total_seconds() / 3600, 2)
        overdue = age > timedelta(hours=settings.SYNC_STALE_ALERT_HOURS)
    last_status = last_run.status if last_run else None
    degraded = overdue or last_status in {"failed"}
    message = None
    if overdue:
        age_text = human_age(last_ok_at) if last_ok_at else "never"
        message = f"Job discovery delayed — last updated {age_text}"
    elif last_status == "failed":
        message = "The last job discovery run failed — showing previously collected jobs"
    return SyncStatusOut(
        sources=source_health,
        last_successful_run_at=last_ok_at,
        last_run_status=last_status,
        overdue=overdue,
        overdue_hours=overdue_hours,
        stale_alert_hours=settings.SYNC_STALE_ALERT_HOURS,
        last_sync_at=last_ok_at,
        degraded=degraded,
        message=message,
    )
