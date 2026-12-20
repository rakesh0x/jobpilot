from __future__ import annotations

import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.enrichment.contacts import FoundContact
from app.enrichment.domain import judge_page
from app.enrichment.scan import scan_website
from app.jobs.dedup import extract_domain
from app.models import Company, CompanyContact

ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com")


async def store_contact(
    session: AsyncSession, company_id: uuid.UUID, contact: FoundContact, *, source: str, source_url: str | None
) -> bool:
    """Insert a *published* contact unless an identical one exists. Returns True if a row was added."""
    column = {"email": CompanyContact.email, "linkedin": CompanyContact.linkedin_url, "x": CompanyContact.source_url}[contact.kind]
    if contact.kind == "x":
        # No dedicated column for X handles: keep the profile URL as the contact's source link.
        exists = (await session.execute(select(CompanyContact.id).where(CompanyContact.company_id == company_id, column == contact.value))).first()
        row = CompanyContact(company_id=company_id, source=source, source_url=contact.value, confidence="published")
    else:
        exists = (await session.execute(select(CompanyContact.id).where(CompanyContact.company_id == company_id, column == contact.value))).first()
        row = CompanyContact(
            company_id=company_id, source=source, source_url=source_url, confidence="published",
            email=contact.value if contact.kind == "email" else None,
            linkedin_url=contact.value if contact.kind == "linkedin" else None,
        )
    if exists:
        return False
    session.add(row)
    return True


async def store_published_contacts(
    session: AsyncSession, company_id: uuid.UUID, contacts: list[FoundContact], *, source: str, source_url: str | None
) -> int:
    added = 0
    for c in contacts:
        added += await store_contact(session, company_id, c, source=source, source_url=source_url)
    return added


async def verify_company_domain(session: AsyncSession, company: Company, client: httpx.AsyncClient | None = None) -> str:
    """Set `domain_verified` only on evidence (see judge_page). Never clears an existing verification."""
    if company.domain_verified:
        return "already verified"
    domain = company.domain or extract_domain(company.website)
    if not domain:
        return "no domain"
    if any(domain.endswith(h) for h in ATS_HOSTS):
        return "ats/job-board domain is not the company's own"
    own = client is None
    client = client or httpx.AsyncClient(
        timeout=settings.HTTP_TIMEOUT_SECONDS, follow_redirects=True, headers={"User-Agent": settings.HTTP_USER_AGENT}
    )
    try:
        resp = await client.get(f"https://{domain}")
        verdict = judge_page(company.name, domain, resp.status_code, resp.text[:300_000])
    except httpx.HTTPError as exc:
        return f"unreachable: {type(exc).__name__}"
    finally:
        if own:
            await client.aclose()
    if verdict.verified:
        company.domain, company.domain_verified = domain, True
    return verdict.reason


async def enrich_company(session: AsyncSession, company_id: uuid.UUID, *, scan: bool = False) -> dict:
    company = await session.get(Company, company_id)
    if company is None:
        return {"error": "company not found"}
    summary: dict = {"domain": await verify_company_domain(session, company)}
    if scan and company.domain_verified and company.domain:
        result = await scan_website(company.domain)
        added = 0
        for contact, page in result.contacts:
            added += await store_contact(session, company.id, contact, source="website_scan", source_url=page)
        summary["scan"] = {"pages": result.pages_fetched, "robots_blocked": result.blocked_by_robots, "contacts_added": added}
    elif scan:
        summary["scan"] = "skipped: domain not verified"
    return summary
