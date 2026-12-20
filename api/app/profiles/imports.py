from __future__ import annotations

import csv
import io
import logging
import re
import uuid
import zipfile
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.matching.ontology import extract_skills_from_text
from app.models import ProfileImport
from app.profiles.service import apply_profile_suggestions, get_or_create_profile
from app.resumes.extract import build_profile_from_extraction

log = logging.getLogger("jobpilot.imports")

MAX_ZIP_BYTES = 10 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED = 25 * 1024 * 1024
MAX_PORTFOLIO_BYTES = 1024 * 1024


class ImportError_(Exception):
    pass


def _read_csv_member(zf: zipfile.ZipFile, names: list[str]) -> list[dict[str, str]]:
    target = None
    lower_map = {n.lower(): n for n in zf.namelist()}
    for name in names:
        if name.lower() in lower_map:
            target = lower_map[name.lower()]
            break
    if target is None:
        return []
    raw = zf.read(target)
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [{ (k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def parse_linkedin_export(data: bytes) -> dict[str, Any]:
    if len(data) > MAX_ZIP_BYTES:
        raise ImportError_("LinkedIn export ZIP is too large (max 10 MB)")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ImportError_("Uploaded file is not a valid ZIP archive") from exc
    total = sum(info.file_size for info in zf.infolist())
    if total > MAX_ZIP_UNCOMPRESSED:
        raise ImportError_("LinkedIn export is too large after decompression")
    profile_rows = _read_csv_member(zf, ["Profile.csv"])
    positions = _read_csv_member(zf, ["Positions.csv"])
    education_rows = _read_csv_member(zf, ["Education.csv"])
    skills_rows = _read_csv_member(zf, ["Skills.csv"])
    certs_rows = _read_csv_member(zf, ["Certifications.csv"])

    contact: dict[str, Any] = {}
    if profile_rows:
        row = profile_rows[0]
        first = row.get("First Name") or ""
        last = row.get("Last Name") or ""
        contact = {
            "name": f"{first} {last}".strip() or None,
            "email": row.get("Email Address") or None,
            "phone": row.get("Mobile Phone") or row.get("Phone Numbers") or None,
            "location": row.get("Geo Location") or row.get("Location") or None,
        }

    experience = []
    for row in positions:
        company = row.get("Company Name") or row.get("Company") or ""
        title = row.get("Title") or ""
        if not company and not title:
            continue
        experience.append(
            {
                "company": company,
                "title": title,
                "start": row.get("Started On") or None,
                "end": row.get("Finished On") or None,
                "description": (row.get("Description") or "")[:4000] or None,
            }
        )
    education = []
    for row in education_rows:
        inst = row.get("School Name") or ""
        if not inst:
            continue
        education.append(
            {
                "institution": inst,
                "degree": row.get("Degree Name") or "",
                "field": row.get("Field Of Study") or "",
                "start": row.get("Start Date") or None,
                "end": row.get("End Date") or None,
            }
        )
    skills = []
    for row in skills_rows:
        name = row.get("Name") or row.get("Skill") or ""
        if name:
            skills.append(name)
    certs = []
    for row in certs_rows:
        name = row.get("Name") or ""
        if not name:
            continue
        certs.append(
            {
                "name": name,
                "issuer": row.get("Authority") or row.get("Issuing Organization") or None,
                "year": (row.get("Time Period") or row.get("Start Date") or "")[:20] or None,
            }
        )
    extraction = {
        "contact": contact,
        "education": education,
        "experience": experience,
        "internships": [],
        "projects": [],
        "skills": {"languages": [], "frameworks": [], "tools": [], "other": skills},
        "certifications": certs,
        "achievements": [],
    }
    profile = build_profile_from_extraction(extraction, source="linkedin_export", confirmed=False)
    profile["full_name"] = profile.get("full_name") or contact.get("name")
    return {
        "extraction": extraction,
        "profile": profile,
        "counts": {
            "experience": len(experience),
            "education": len(education),
            "skills": len(skills),
            "certifications": len(certs),
        },
    }


def _github_owner(url: str) -> str | None:
    match = re.search(r"github\.com/([A-Za-z0-9_.-]+)", url)
    if not match:
        return None
    owner = match.group(1).strip("/")
    if owner.lower() in {"", "orgs", "settings", "features", "explore", "login"}:
        return None
    return owner


def portfolio_url_valid(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False


async def _robots_allowed(client: httpx.AsyncClient, url: str) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = await client.get(robots_url, timeout=10.0)
        if resp.status_code >= 400:
            return True
        parser = RobotFileParser()
        parser.parse(resp.text.splitlines())
        return parser.can_fetch(settings.HTTP_USER_AGENT, url)
    except Exception:
        return True


async def fetch_github_profile(url: str) -> dict[str, Any]:
    owner = _github_owner(url)
    if not owner:
        raise ImportError_("Invalid GitHub URL")
    headers = {"User-Agent": settings.HTTP_USER_AGENT, "Accept": "application/vnd.github+json"}
    if settings.GITHUB_API_TOKEN:
        headers["Authorization"] = f"Bearer {settings.GITHUB_API_TOKEN}"
    async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
        user_resp = await client.get(f"https://api.github.com/users/{owner}")
        if user_resp.status_code != 200:
            raise ImportError_(f"GitHub user not found or rate limited (HTTP {user_resp.status_code})")
        user_data = user_resp.json()
        repos_resp = await client.get(
            f"https://api.github.com/users/{owner}/repos",
            params={"per_page": 100, "sort": "updated", "type": "owner"},
        )
        if repos_resp.status_code != 200:
            raise ImportError_(f"GitHub repos unavailable (HTTP {repos_resp.status_code})")
        repos = repos_resp.json()

    skills: dict[str, None] = {}
    projects = []
    for repo in repos if isinstance(repos, list) else []:
        if repo.get("fork"):
            continue
        lang = repo.get("language")
        if lang:
            skills[lang] = None
        topics = repo.get("topics") or []
        for topic in topics[:6]:
            if re.fullmatch(r"[A-Za-z0-9.+#_-]{2,30}", str(topic)):
                skills[str(topic)] = None
        name = repo.get("name") or ""
        desc = repo.get("description") or ""
        if name:
            projects.append(
                {
                    "name": name,
                    "description": desc,
                    "url": repo.get("html_url"),
                    "skills": [s for s in ([lang] if lang else []) + list(topics[:6]) if s],
                }
            )
    profile_fragment = {
        "full_name": user_data.get("name"),
        "location": user_data.get("location"),
        "portfolio_url": user_data.get("blog") or None,
        "skills": [{"name": s} for s in skills],
        "projects": projects[:20],
    }
    if not profile_fragment.get("portfolio_url") and user_data.get("blog"):
        blog = str(user_data["blog"])
        if not blog.startswith("http"):
            blog = "https://" + blog
        profile_fragment["portfolio_url"] = blog
    return profile_fragment


async def fetch_portfolio_profile(url: str) -> dict[str, Any]:
    if not portfolio_url_valid(url):
        raise ImportError_("Invalid portfolio URL")
    headers = {"User-Agent": settings.HTTP_USER_AGENT}
    async with httpx.AsyncClient(timeout=15.0, headers=headers, follow_redirects=True) as client:
        if not await _robots_allowed(client, url):
            raise ImportError_("Portfolio site robots.txt disallows fetching")
        async with client.stream("GET", url) as resp:
            if resp.status_code >= 400:
                raise ImportError_(f"Portfolio page returned HTTP {resp.status_code}")
            content_type = resp.headers.get("content-type", "")
            if "html" not in content_type.lower() and content_type:
                raise ImportError_("Portfolio URL is not an HTML page")
            chunks = []
            total = 0
            async for chunk in resp.aiter_bytes():
                total += len(chunk)
                if total > MAX_PORTFOLIO_BYTES:
                    break
                chunks.append(chunk)
            html = b"".join(chunks).decode("utf-8", errors="replace")
            final_url = str(resp.url)
    soup = BeautifulSoup(html, "lxml")
    title = (soup.title.get_text(strip=True) if soup.title else "") or urlparse(final_url).netloc
    meta_desc = ""
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        meta_desc = meta.get("content")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())[:20_000]
    skills = extract_skills_from_text(text)

    projects = []
    for heading in soup.find_all(["h2", "h3"])[:20]:
        name = heading.get_text(" ", strip=True)
        if not name or len(name) > 120:
            continue
        if name.lower().strip(" :") in {"about", "contact", "skills", "experience", "education", "projects", "work", "resume"}:
            continue
        desc = ""
        nxt = heading.find_next_sibling()
        if nxt and nxt.name in {"p", "div"}:
            desc = nxt.get_text(" ", strip=True)[:400]
        skills_here = extract_skills_from_text(f"{name} {desc}")
        if desc or skills_here:
            projects.append({"name": name, "description": desc or None, "url": final_url, "skills": skills_here})
    if not projects:
        projects.append(
            {"name": title, "description": meta_desc or text[:200] or None, "url": final_url, "skills": skills}
        )

    contact: dict[str, Any] = {"portfolio_url": final_url}
    for a in soup.find_all("a", href=True)[:200]:
        href = str(a["href"])
        if "github.com/" in href and "github_url" not in contact:
            contact["github_url"] = urljoin(final_url, href)
        if "linkedin.com/in/" in href and "linkedin_url" not in contact:
            contact["linkedin_url"] = urljoin(final_url, href)
    profile_fragment = {
        **contact,
        "skills": [{"name": s} for s in skills],
        "projects": projects[:15],
    }
    return profile_fragment


async def process_profile_import(session: AsyncSession, import_id: uuid.UUID) -> dict[str, Any]:
    imp = await session.get(ProfileImport, import_id)
    if imp is None:
        return {"status": "not_found"}
    url = (imp.extracted_json or {}).get("url") if imp.extracted_json else None
    try:
        if imp.kind == "github":
            if not url:
                raise ImportError_("Missing GitHub URL")
            fragment = await fetch_github_profile(url)
            source = "github"
        elif imp.kind == "portfolio":
            if not url:
                raise ImportError_("Missing portfolio URL")
            fragment = await fetch_portfolio_profile(url)
            source = "portfolio"
        else:
            raise ImportError_(f"Unsupported import kind: {imp.kind}")
        profile, added, conflicts = await apply_profile_suggestions(session, imp.user_id, fragment, source)
        imp.status = "completed"
        imp.extracted_json = {
            "url": url,
            "added": added,
            "conflicts": conflicts,
            "suggested_skills": [s.get("name") for s in fragment.get("skills") or []],
            "suggested_projects": [p.get("name") for p in fragment.get("projects") or []],
        }
        await session.commit()
        return {"status": "completed", "added": added}
    except Exception as exc:
        log.warning("profile import %s failed: %s", import_id, exc)
        imp.status = "failed"
        imp.extracted_json = {**(imp.extracted_json or {}), "error": str(exc)}
        await session.commit()
        return {"status": "failed", "error": str(exc)}


__all__ = [
    "parse_linkedin_export",
    "process_profile_import",
    "fetch_github_profile",
    "fetch_portfolio_profile",
    "ImportError_",
    "portfolio_url_valid",
    "get_or_create_profile",
]
