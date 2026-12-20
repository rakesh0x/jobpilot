from __future__ import annotations

import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpx

from app.core.config import settings
from app.enrichment.contacts import FoundContact, extract_published_contacts

SCAN_PATHS = ("/", "/about", "/careers", "/contact", "/team")
MAX_BYTES = 400_000


@dataclass
class ScanResult:
    contacts: list[tuple[FoundContact, str]] = field(default_factory=list)  # (contact, source page url)
    pages_fetched: int = 0
    blocked_by_robots: int = 0


async def _robots(client: httpx.AsyncClient, base: str) -> urllib.robotparser.RobotFileParser:
    rp = urllib.robotparser.RobotFileParser()
    try:
        resp = await client.get(urljoin(base, "/robots.txt"))
        # No robots.txt (404) means "allowed"; an unreachable/erroring one is treated as disallow-all (conservative).
        rp.parse(resp.text.splitlines() if resp.status_code == 200 else (["User-agent: *", "Allow: /"] if resp.status_code == 404 else ["User-agent: *", "Disallow: /"]))
    except httpx.HTTPError:
        rp.parse(["User-agent: *", "Disallow: /"])
    return rp


async def scan_website(domain: str, client: httpx.AsyncClient | None = None) -> ScanResult:
    """Opt-in, robots-respecting scan of a few well-known pages for contacts the company itself publishes."""
    base = f"https://{domain}"
    own = client is None
    client = client or httpx.AsyncClient(
        timeout=settings.HTTP_TIMEOUT_SECONDS, follow_redirects=True, headers={"User-Agent": settings.HTTP_USER_AGENT}
    )
    result = ScanResult()
    try:
        rp = await _robots(client, base)
        for path in SCAN_PATHS:
            url = urljoin(base, path)
            if not rp.can_fetch(settings.HTTP_USER_AGENT, url):
                result.blocked_by_robots += 1
                continue
            try:
                resp = await client.get(url)
            except httpx.HTTPError:
                continue
            if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", ""):
                continue
            result.pages_fetched += 1
            for contact in extract_published_contacts(resp.text[:MAX_BYTES]):
                # An email only counts as the company's own if it is on the company's domain.
                if contact.kind == "email" and not contact.value.lower().endswith("@" + domain.lower()):
                    continue
                result.contacts.append((contact, str(resp.url)))
    finally:
        if own:
            await client.aclose()
    return result
