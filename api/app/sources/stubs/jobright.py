from __future__ import annotations

from app.sources.registry import register
from app.sources.stubs._export import ExportConnector


class JobrightConnector(ExportConnector):
    """Jobright: no public API and automated access is not permitted. Import-only until authorized access exists."""

    key = "jobright"
    display_name = "Jobright"


register(JobrightConnector())
