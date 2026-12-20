from __future__ import annotations

from pydantic import BaseModel


class ImportOut(BaseModel):
    source: str
    parsed: int
    created: int
    updated: int = 0
    duplicates: int = 0
    skipped: int = 0
    visible_matches: int = 0
