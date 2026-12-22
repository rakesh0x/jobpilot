from __future__ import annotations

from pathlib import Path

from app.openapi import render


def test_web_openapi_schema_is_current():
    """The web types come from this file. If this fails, run `make openapi` and fix the web build."""
    committed = Path(__file__).resolve().parents[2] / "web" / "openapi.json"
    assert committed.read_text() == render()
