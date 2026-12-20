from __future__ import annotations

import os
import uuid

import httpx
import pytest_asyncio

os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("ENV", "development")


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def client():
    """One app + one event loop for the whole session (asyncpg engines are loop-bound)."""
    from app.main import app, lifespan

    async with lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


@pytest_asyncio.fixture(loop_scope="session")
async def user(client):
    """A fresh registered user: returns (auth headers, user json)."""
    email = f"u{uuid.uuid4().hex[:10]}@example.com"
    r = await client.post("/api/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]


@pytest_asyncio.fixture(loop_scope="session")
async def admin(client, user):
    from sqlalchemy import update

    from app.core.db import get_sessionmaker
    from app.models import User

    headers, u = user
    async with get_sessionmaker()() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(u["id"])).values(is_admin=True))
        await s.commit()
    return headers, u


@pytest_asyncio.fixture(loop_scope="session")
async def job_id(client):
    """A real job row created through the same upsert path connectors use."""
    from app.core.db import get_sessionmaker
    from app.jobs.dedup import upsert_job
    from app.sources.base import NormalizedJob

    n = uuid.uuid4().hex[:8]
    norm = NormalizedJob(
        source="greenhouse", source_job_id=f"t:{n}", title="Backend Engineer", company=f"Acme {n}",
        description="Build APIs in Python and PostgreSQL. Kubernetes a plus.", location_raw="Remote", remote_type="remote",
        job_url=f"https://boards.greenhouse.io/acme{n}/jobs/{n}", canonical_url=f"https://boards.greenhouse.io/acme{n}/jobs/{n}",
        apply_url=f"https://boards.greenhouse.io/acme{n}/jobs/{n}", authoritative=True,
    )
    async with get_sessionmaker()() as s:
        out = await upsert_job(s, norm)
        await s.commit()
        return str(out.job.id)


PROFILE = {
    "full_name": "Asha Rao",
    "skills": [{"name": "Python"}, {"name": "PostgreSQL"}],
    "experience": [{"company": "Globex Corp", "title": "Software Engineer", "start": "2021", "end": "2024",
                    "description": "Built Python services on PostgreSQL."}],
    "education": [{"institution": "NIT Trichy", "degree": "B.Tech", "field": "CS"}],
}
