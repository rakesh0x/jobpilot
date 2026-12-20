from __future__ import annotations

from app.sources.registry import register
from app.sources.stubs._export import ExportConnector


class InstahyreConnector(ExportConnector):
    """Instahyre: no public API and automated access is not permitted. Import-only until authorized access exists."""

    key = "instahyre"
    display_name = "Instahyre"


register(InstahyreConnector())
