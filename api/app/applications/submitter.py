from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.models import Application, Job


@dataclass
class SubmissionResult:
    ok: bool
    detail: str | None = None


class ApplicationSubmitter(Protocol):
    """Extension point for official application APIs or future automation (spec §18).

    Deliberately has NO implementations and NO callers in the MVP: every application is submitted by the user."""

    def can_submit(self, job: Job) -> bool: ...

    async def submit(self, application: Application, materials: dict[str, str]) -> SubmissionResult: ...
