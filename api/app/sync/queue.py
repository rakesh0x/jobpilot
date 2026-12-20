from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.models import Task

PRIORITY = {
    "sync_source_discovery": 100,
    "extract_requirements": 80,
    "match_job": 70,
    "rematch_user": 70,
    "import_profile": 70,
    "sync_source_scheduled": 50,
    "sync_source_test": 60,
    "verify_job": 30,
    "purge": 10,
    "enrich_company": 20,
}

TASK_KINDS = {
    "sync_source",
    "match_job",
    "rematch_user",
    "extract_requirements",
    "verify_job",
    "import_profile",
    "purge",
    "enrich_company",
}


async def enqueue_task(
    session: AsyncSession,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    priority: int = 50,
    idempotency_key: str | None = None,
    run_at: datetime | None = None,
    discovery_request_id: uuid.UUID | None = None,
    max_attempts: int | None = None,
) -> Task | None:
    """Insert a task. With an idempotency key, duplicates are silently ignored."""
    from app.core.config import settings

    values = {
        "id": uuid.uuid4(),
        "kind": kind,
        "payload": payload or {},
        "priority": priority,
        "idempotency_key": idempotency_key,
        "discovery_request_id": discovery_request_id,
        "run_at": run_at or utcnow(),
        "attempts": 0,
        "max_attempts": max_attempts or settings.TASK_MAX_ATTEMPTS,
        "status": "pending",
        "created_at": utcnow(),
    }
    if idempotency_key:
        stmt = (
            pg_insert(Task)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=[Task.idempotency_key],
                index_where=text("idempotency_key IS NOT NULL AND status IN ('pending','running')"),
            )
            .returning(Task.id)
        )
        result = await session.execute(stmt)
        inserted = result.scalar_one_or_none()
        if inserted is None:
            return None
        return await session.get(Task, inserted)
    task = Task(**values)
    session.add(task)
    await session.flush()
    return task


async def requeue_task(session: AsyncSession, task: Task) -> None:
    task.status = "pending"
    task.attempts = 0
    task.run_at = utcnow()
    task.last_error = None
    task.locked_by = None
    task.lease_until = None
    task.finished_at = None
    await session.commit()
