from __future__ import annotations

from app.sources.registry import register
from app.sources.stubs._export import ExportConnector


class WellfoundConnector(ExportConnector):
    """Wellfound: no public API and automated access is not permitted. Import-only until authorized access exists."""

    key = "wellfound"
    display_name = "Wellfound"


register(WellfoundConnector())
