from __future__ import annotations

from app.sources.registry import register
from app.sources.stubs._export import ExportConnector


class UnstopConnector(ExportConnector):
    """Unstop: no public API and automated access is not permitted. Import-only until authorized access exists."""

    key = "unstop"
    display_name = "Unstop"


register(UnstopConnector())
