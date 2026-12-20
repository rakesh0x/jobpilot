from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.dedup import upsert_job
from app.sources.base import BaseConnector, RawJob
from app.sync.queue import PRIORITY, enqueue_task


@dataclass
class IngestResult:
    parsed: int = 0
    created: int = 0
    updated: int = 0
    duplicates: int = 0
    skipped: int = 0
    job_ids: list[uuid.UUID] = field(default_factory=list)


async def ingest_raw(session: AsyncSession, connector: BaseConnector, raws: list[RawJob]) -> IngestResult:
    """Normalize + upsert user-supplied records through the same path connectors use, then queue follow-ups."""
    result = IngestResult(parsed=len(raws))
    seen: set[uuid.UUID] = set()
    for raw in raws:
        try:
            norm = connector.normalize(raw)
        except Exception:
            norm = None
        if norm is None:
            result.skipped += 1
            continue
        outcome = await upsert_job(session, norm, source_key=connector.key)
        if outcome.job.id in seen:
            result.duplicates += 1
            continue
        seen.add(outcome.job.id)
        if outcome.created:
            result.created += 1
        elif outcome.changed:
            result.updated += 1
        else:
            result.duplicates += 1
        result.job_ids.append(outcome.job.id)
        if outcome.created or outcome.changed:
            await enqueue_task(
                session, "extract_requirements", {"job_id": str(outcome.job.id)},
                priority=PRIORITY["extract_requirements"], idempotency_key=f"req:{outcome.job.id}",
            )
    return result
