from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    mime: str
    size: int
    sha256: str
    parse_status: str
    parsed_json: dict[str, Any] | None = None
    created_at: datetime
