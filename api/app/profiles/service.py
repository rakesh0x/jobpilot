from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.matching.ontology import canonicalize_skill, normalize_company_name
from app.models import CandidateProfile, UserSettings
from app.schemas.profile import ProfileUpdate

PROFILE_LIST_FIELDS = (
    "target_roles",
    "preferred_locations",
    "employment_types",
    "skills",
    "education",
    "experience",
    "projects",
    "certifications",
    "achievements",
)

ITEM_FIELDS = ("skills", "education", "experience", "projects", "certifications", "achievements")


async def get_or_create_profile(session: AsyncSession, user_id: uuid.UUID) -> CandidateProfile:
    profile = await session.get(CandidateProfile, user_id)
    if profile is None:
        profile = CandidateProfile(user_id=user_id)
        session.add(profile)
        await session.flush()
    return profile


async def get_or_create_settings(session: AsyncSession, user_id: uuid.UUID) -> UserSettings:
    us = await session.get(UserSettings, user_id)
    if us is None:
        us = UserSettings(user_id=user_id)
        session.add(us)
        await session.flush()
    return us


def _with_ids(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for item in items:
        d = dict(item)
        if not d.get("id"):
            d["id"] = uuid.uuid4().hex[:12]
        out.append(d)
    return out


async def save_profile_update(
    session: AsyncSession, user_id: uuid.UUID, payload: ProfileUpdate
) -> CandidateProfile:
    profile = await get_or_create_profile(session, user_id)
    data = payload.model_dump()
    for field in ITEM_FIELDS:
        data[field] = _with_ids(data.get(field) or [])
    for field, value in data.items():
        setattr(profile, field, value)
    profile.updated_at = utcnow()
    await session.flush()
    return profile


def _conflict_key_experience(item: dict[str, Any]) -> tuple[str, str]:
    return normalize_company_name(str(item.get("company") or "")), str(item.get("title") or "").strip().lower()


async def apply_profile_suggestions(
    session: AsyncSession,
    user_id: uuid.UUID,
    extracted_profile: dict[str, Any],
    source: str,
) -> tuple[CandidateProfile, dict[str, int], list[dict[str, Any]]]:
    """Merge imported (unconfirmed) items into the profile. Never overwrites resume items."""
    profile = await get_or_create_profile(session, user_id)
    added: dict[str, int] = {}
    conflicts: list[dict[str, Any]] = []

    def _prepare(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for item in items or []:
            d = dict(item)
            d["source"] = source
            d["confirmed"] = False
            if not d.get("id"):
                d["id"] = uuid.uuid4().hex[:12]
            out.append(d)
        return out

    # Skills: dedupe by canonical name
    existing_skills = list(profile.skills or [])
    existing_skill_names = {canonicalize_skill(str(s.get("name") or "")).lower() for s in existing_skills}
    new_skills = 0
    for skill in _prepare(extracted_profile.get("skills") or []):
        name = str(skill.get("name") or "").strip()
        if not name:
            continue
        canon = canonicalize_skill(name)
        if canon.lower() in existing_skill_names:
            continue
        skill["name"] = canon
        existing_skills.append(skill)
        existing_skill_names.add(canon.lower())
        new_skills += 1
    if new_skills:
        profile.skills = existing_skills
        added["skills"] = new_skills

    # Education: conflict when same institution with different degree
    existing_edu = list(profile.education or [])
    existing_inst = {normalize_company_name(str(e.get("institution") or "")): e for e in existing_edu if e.get("institution")}
    new_edu = 0
    for edu in _prepare(extracted_profile.get("education") or []):
        inst = str(edu.get("institution") or "")
        if not inst:
            continue
        key = normalize_company_name(inst)
        existing = existing_inst.get(key)
        if existing:
            if (existing.get("degree") or "").strip().lower() != (edu.get("degree") or "").strip().lower():
                edu["conflict"] = True
                edu["conflict_with"] = existing.get("degree") or existing.get("institution")
                conflicts.append({"kind": "education", "item": edu, "existing": existing})
                existing_edu.append(edu)
                new_edu += 1
            continue
        existing_inst[key] = edu
        existing_edu.append(edu)
        new_edu += 1
    if new_edu:
        profile.education = existing_edu
        added["education"] = new_edu

    # Experience: dedupe exact company+title; same company different title is a conflict
    existing_exp = list(profile.experience or [])
    existing_by_company: dict[str, list[dict[str, Any]]] = {}
    for e in existing_exp:
        existing_by_company.setdefault(normalize_company_name(str(e.get("company") or "")), []).append(e)
    new_exp = 0
    for exp in _prepare(extracted_profile.get("experience") or []):
        company = str(exp.get("company") or "")
        title = str(exp.get("title") or "")
        key = normalize_company_name(company)
        matches = existing_by_company.get(key, []) if key else []
        if any(str(m.get("title") or "").strip().lower() == title.strip().lower() for m in matches):
            continue
        if matches:
            exp["conflict"] = True
            exp["conflict_with"] = f"{matches[0].get('company')} — {matches[0].get('title')}"
            conflicts.append({"kind": "experience", "item": exp, "existing": matches[0]})
        existing_exp.append(exp)
        existing_by_company.setdefault(key, []).append(exp)
        new_exp += 1
    if new_exp:
        profile.experience = existing_exp
        added["experience"] = new_exp

    for field, name_key in (("projects", "name"), ("certifications", "name"), ("achievements", "title")):
        existing = list(getattr(profile, field) or [])
        names = {str(i.get(name_key) or "").strip().lower() for i in existing}
        count = 0
        for item in _prepare(extracted_profile.get(field) or []):
            label = str(item.get(name_key) or "").strip().lower()
            if not label or label in names:
                continue
            names.add(label)
            existing.append(item)
            count += 1
        if count:
            setattr(profile, field, existing)
            added[field] = count

    # Contact/reference fields: only fill blanks; never overwrite user/resume data
    for field in ("full_name", "email", "phone", "linkedin_url", "github_url", "portfolio_url", "location"):
        if not getattr(profile, field) and extracted_profile.get(field):
            setattr(profile, field, extracted_profile.get(field))

    profile.updated_at = utcnow()
    await session.flush()
    return profile, added, conflicts


async def confirm_item(session: AsyncSession, user_id: uuid.UUID, item_id: str) -> bool:
    profile = await get_or_create_profile(session, user_id)
    found = False
    for field in ITEM_FIELDS:
        # Copy each item: mutating the loaded dicts in place hides the change from SQLAlchemy.
        items = [dict(i) if isinstance(i, dict) else i for i in getattr(profile, field) or []]
        changed = False
        for item in items:
            if isinstance(item, dict) and str(item.get("id")) == item_id:
                item["confirmed"] = True
                item.pop("conflict", None)
                item.pop("conflict_with", None)
                changed = True
                found = True
        if changed:
            setattr(profile, field, items)
    if found:
        profile.updated_at = utcnow()
    await session.flush()
    return found
