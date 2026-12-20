"""`python -m app.seed` — admin + demo user, demo resume, fixture jobs, matches and a few applications.

Safe to re-run (everything is upserted / skipped if present). In production the demo user is created only when
SEED_DEMO_USER=true, and the admin only when SEED_ADMIN_PASSWORD is provided (we never print or invent a password)."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import uuid
from datetime import timedelta
from pathlib import Path

from docx import Document
from sqlalchemy import select

from app.applications.service import add_event, save_material
from app.core.config import settings
from app.core.db import dispose_engines, get_direct_sessionmaker
from app.core.security import hash_password
from app.core.storage import get_storage, new_storage_key
from app.core.time import utcnow
from app.jobs.dedup import upsert_job
from app.jobs.freshness import expire_job, refresh_job_freshness
from app.matching.service import ensure_requirements, score_for_user
from app.models import Application, CandidateProfile, Job, Resume, User, UserSettings
from app.resumes.extract import parse_resume_text
from app.sources.base import RawJob
from app.sources.registry import get_connector

log = logging.getLogger("jobpilot.seed")
FIXTURE = Path(__file__).resolve().parent.parent / "seed" / "jobs.json"
DEMO_EMAIL, DEMO_PASSWORD = "demo@example.com", "demo1234"

DEMO_RESUME_TEXT = """Asha Rao
asha.rao@example.com | Bengaluru, India | github.com/asharao-demo

SUMMARY
Backend engineer with 3 years of experience building Python APIs and data pipelines.

SKILLS
Python, FastAPI, PostgreSQL, SQL, Docker, AWS, TypeScript, React, Airflow

EXPERIENCE
Software Engineer — Globex Corp (2022 - 2025)
- Built FastAPI services handling 2M requests/day on PostgreSQL and AWS.
- Cut nightly Airflow pipeline runtime from 4h to 55m.

EDUCATION
B.Tech Computer Science — NIT Trichy (2018 - 2022)

PROJECTS
JobTracker — a Next.js + FastAPI app for tracking applications.
"""

DEMO_PROFILE = {
    "full_name": "Asha Rao", "location": "Bengaluru, India", "experience_level": "mid", "years_experience": 3.0,
    "target_roles": ["Backend Engineer", "AI Engineer", "Full Stack Engineer"],
    "preferred_locations": ["Bengaluru", "Remote"], "remote_pref": "hybrid", "employment_types": ["full-time"],
    "skills": ["Python", "FastAPI", "PostgreSQL", "SQL", "Docker", "AWS", "TypeScript", "React", "Airflow"],
    "experience": [{"company": "Globex Corp", "title": "Software Engineer", "start": "2022", "end": "2025",
                    "description": "Built FastAPI services handling 2M requests/day on PostgreSQL and AWS. Cut Airflow pipeline runtime from 4h to 55m."}],
    "education": [{"institution": "NIT Trichy", "degree": "B.Tech", "field": "Computer Science", "start": "2018", "end": "2022"}],
    "projects": [{"name": "JobTracker", "description": "Next.js + FastAPI app for tracking applications.", "skills": ["Next.js", "FastAPI"]}],
}


def _item(d: dict) -> dict:
    return {**d, "id": uuid.uuid4().hex[:12], "source": "manual", "confirmed": True}


async def ensure_user(session, email: str, password: str, *, admin: bool) -> User:
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email, password_hash=hash_password(password), is_admin=admin)
        session.add(user)
        await session.flush()
        session.add(CandidateProfile(user_id=user.id, email=email))
        session.add(UserSettings(user_id=user.id))
        await session.flush()
        log.info("created user %s", email)
    elif admin and not user.is_admin:
        user.is_admin = True
    return user


def demo_resume_docx() -> bytes:
    doc = Document()
    for line in DEMO_RESUME_TEXT.strip().splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


async def seed_demo_profile(session, user: User) -> None:
    storage = get_storage()
    if (await session.execute(select(Resume.id).where(Resume.user_id == user.id))).first() is None:
        data = demo_resume_docx()
        key = new_storage_key("demo-resume.docx")
        await storage.put(key, data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", user_id=str(user.id))
        parsed = await parse_resume_text(DEMO_RESUME_TEXT, llm=None)
        session.add(Resume(
            user_id=user.id, storage_key=key, filename="asha-rao-resume.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", size=len(data),
            sha256=hashlib.sha256(data).hexdigest(), extracted_text=DEMO_RESUME_TEXT, parsed_json=parsed, parse_status="parsed_heuristic",
        ))
    p = await session.get(CandidateProfile, user.id)
    for k, v in DEMO_PROFILE.items():
        if k in {"skills"}:
            setattr(p, k, [_item({"name": s}) for s in v])
        elif k in {"experience", "education", "projects"}:
            setattr(p, k, [_item(i) for i in v])
        else:
            setattr(p, k, v)
    p.email = user.email
    p.profile_version = (p.profile_version or 1) + 1


async def seed_jobs(session) -> dict:
    records = json.loads(FIXTURE.read_text())
    seen_ids: set = set()
    created = expired = 0
    for rec in records:
        is_expired = rec.pop("expired", False)
        raw = RawJob(**rec)
        connector = get_connector(raw.source)
        norm = connector.normalize(raw) if connector else None
        if norm is None:
            continue
        outcome = await upsert_job(session, norm, source_key=raw.source)
        created += outcome.created
        seen_ids.add(outcome.job.id)
        if is_expired and outcome.created:
            expire_job(outcome.job, "removed_from_source")
            expired += 1
    await session.flush()
    for job in (await session.execute(select(Job).where(Job.id.in_(seen_ids)))).scalars():
        await ensure_requirements(session, job)  # rule-based, so no LLM is needed to seed
    await refresh_job_freshness(session)
    return {"records": len(records), "unique_jobs": len(seen_ids), "created": created, "expired": expired}


async def seed_applications(session, user: User) -> int:
    if (await session.execute(select(Application.id).where(Application.user_id == user.id).limit(1))).first():
        return 0
    jobs = (
        await session.execute(select(Job).where(Job.is_active.is_(True)).order_by(Job.first_discovered_at.desc()).limit(40))
    ).scalars().all()
    plan = [("interested", None), ("preparing", "materials"), ("applied", None), ("interview", None)]
    for job, (status, extra) in zip(jobs[5:], plan, strict=False):
        row = Application(user_id=user.id, job_id=job.id, status=status)
        if status in {"applied", "interview"}:
            row.applied_at = utcnow() - timedelta(days=6)
        if status == "applied":
            row.next_follow_up_at = utcnow() + timedelta(days=2)
        session.add(row)
        await session.flush()
        await add_event(session, row, "created", to_status="interested")
        if status != "interested":
            await add_event(session, row, "status_changed", from_status="interested", to_status=status)
        if extra == "materials":
            await save_material(session, row.id, "cover_letter", "Dear team,\n\nI build Python APIs on PostgreSQL and would love to help.\n\nAsha")
    return len(plan)


async def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sm = get_direct_sessionmaker()
    prod = settings.is_production
    try:
        async with sm() as session:
            admin_email = next(iter(sorted(settings.admin_emails)), None) or ("admin@example.com" if not prod else None)
            admin_pw = os.environ.get("SEED_ADMIN_PASSWORD") or ("admin1234" if not prod else None)
            if admin_email and admin_pw:
                await ensure_user(session, admin_email, admin_pw, admin=True)
            else:
                log.warning("admin not seeded: set ADMIN_EMAILS and SEED_ADMIN_PASSWORD (production never gets a default password)")

            summary = await seed_jobs(session)
            log.info("jobs: %s", summary)

            if not prod or settings.SEED_DEMO_USER:
                demo = await ensure_user(session, DEMO_EMAIL, DEMO_PASSWORD, admin=False)
                await session.commit()  # the Postgres storage backend writes on its own connection (FK to users)
                await seed_demo_profile(session, demo)
                await session.flush()
                visible = await score_for_user(session, demo.id)
                log.info("demo user %s: %d visible matches", DEMO_EMAIL, visible)
                log.info("demo applications: %d", await seed_applications(session, demo))
            else:
                log.info("demo user skipped (ENV=production and SEED_DEMO_USER is not true)")
            await session.commit()
        return 0
    finally:
        await dispose_engines()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
