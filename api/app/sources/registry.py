from __future__ import annotations

from app.sources.base import BaseConnector

_REGISTRY: dict[str, BaseConnector] = {}


def register(connector: BaseConnector) -> BaseConnector:
    _REGISTRY[connector.key] = connector
    return connector


def get_connector(key: str) -> BaseConnector | None:
    _ensure_loaded()
    return _REGISTRY.get(key)


def all_connectors() -> list[BaseConnector]:
    _ensure_loaded()
    return list(_REGISTRY.values())


def registry_keys() -> list[str]:
    _ensure_loaded()
    return list(_REGISTRY.keys())


_loaded = False


def _ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    # Import connector modules for their registration side effects.
    from app.sources import (  # noqa: F401
        ashby,
        greenhouse,
        himalayas,
        hn,
        jobicy,
        lever,
        remoteok,
        remotive,
        smartrecruiters,
        tavily_indeed,
        tavily_linkedin,
        workable,
        workingnomads,
        wwr,
        yc,
    )
    from app.sources.stubs import (  # noqa: F401
        cutshort,
        indeed_upload,
        instahyre,
        internshala,
        jobright,
        reddit,
        unstop,
        wellfound,
        x,
    )
