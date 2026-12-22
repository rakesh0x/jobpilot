from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_confirming_an_item_is_persisted(client, user):
    headers, _ = user
    skills = [{"name": "Python", "confirmed": False}, {"name": "Go", "confirmed": False}]
    saved = (await client.put("/api/profile", headers=headers, json={"skills": skills})).json()
    r = await client.post(f"/api/profile/items/{saved['skills'][0]['id']}/confirm", headers=headers)
    assert r.status_code == 200
    profile = (await client.get("/api/profile", headers=headers)).json()
    assert [s["confirmed"] for s in profile["skills"]] == [True, False]
