from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_admin_routes_require_admin(client, user):
    headers, _ = user
    for url in ["/api/admin/sources", "/api/admin/worker-runs", "/api/admin/tasks", "/api/admin/budgets", "/api/admin/alerts"]:
        assert (await client.get(url, headers=headers)).status_code == 403
    assert (await client.get("/api/admin/sources")).status_code == 401


async def test_admin_sources_patch_test_and_masking(client, admin):
    headers, _ = admin
    sources = (await client.get("/api/admin/sources", headers=headers)).json()
    keys = {s["key"] for s in sources}
    assert {"greenhouse", "yc", "tavily_indeed", "cutshort"} <= keys
    by = {s["key"]: s for s in sources}
    assert by["tavily_indeed"]["missing_keys"] == ["TAVILY_API_KEY"] and by["tavily_indeed"]["status"].startswith("disabled")

    r = await client.patch("/api/admin/sources/lever", json={"interval_minutes": 720, "config": {"boards": ["x"], "api_key": "s3cret"}}, headers=headers)
    assert r.status_code == 200 and r.json()["interval_minutes"] == 720
    assert r.json()["config"]["api_key"] == "***" and r.json()["config"]["boards"] == ["x"]
    assert (await client.patch("/api/admin/sources/lever", json={"interval_minutes": 1}, headers=headers)).status_code == 422
    assert (await client.patch("/api/admin/sources/nope", json={"enabled": False}, headers=headers)).status_code == 404

    from sqlalchemy import delete

    from app.core.db import get_sessionmaker
    from app.models import Task

    async with get_sessionmaker()() as s:  # earlier runs may have left an identical pending request
        await s.execute(delete(Task).where(Task.idempotency_key.like("admin-%")))
        await s.commit()
    t = await client.post("/api/admin/sources/greenhouse/test", headers=headers)
    assert t.status_code == 200 and t.json()["queued"] is True
    dup = await client.post("/api/admin/sources/greenhouse/test", headers=headers)
    assert dup.json()["queued"] is False  # idempotent within the minute
    assert (await client.post("/api/admin/sources/tavily_indeed/test", headers=headers)).status_code == 409


async def test_admin_tasks_budgets_alerts(client, admin):
    headers, _ = admin
    assert (await client.get("/api/admin/tasks?status=dead", headers=headers)).status_code == 200
    assert (await client.get("/api/admin/tasks?status=bogus", headers=headers)).status_code == 422
    b = (await client.get("/api/admin/budgets", headers=headers)).json()["budgets"]
    assert {x["provider"] for x in b} >= {"llm", "tavily"}
    a = (await client.get("/api/admin/alerts", headers=headers)).json()
    # the alert list must agree with the flag, whatever state the DB is in
    assert isinstance(a["sync_overdue"], bool)
    assert a["sync_overdue"] == any(x["code"] == "sync_overdue" for x in a["alerts"])
    pending = (await client.get("/api/admin/tasks?status=pending", headers=headers)).json()["tasks"]
    assert (await client.post(f"/api/admin/tasks/{pending[0]['id']}/requeue", headers=headers)).status_code == 409
