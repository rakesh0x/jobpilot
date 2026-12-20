from __future__ import annotations

import re
from dataclasses import dataclass

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
LINKEDIN_PERSON = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_%-]+/?", re.I)
X_PROFILE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/?(?=[\s)\]\"'<,.]|$)", re.I)
# Addresses that are never a person to contact, or that are placeholders in docs/templates.
JUNK_LOCAL = {"noreply", "no-reply", "donotreply", "do-not-reply", "example", "user", "name", "email", "your"}
JUNK_DOMAINS = {"example.com", "example.org", "domain.com", "email.com", "sentry.io", "wixpress.com"}
X_RESERVED = {"home", "share", "intent", "i", "search", "hashtag", "login", "explore", "settings", "about"}


@dataclass(frozen=True)
class FoundContact:
    kind: str  # email | linkedin | x
    value: str


def extract_published_contacts(text: str | None, *, max_items: int = 10) -> list[FoundContact]:
    """Contacts a post/page literally publishes. Nothing is ever constructed, guessed or pattern-derived."""
    if not text:
        return []
    found: list[FoundContact] = []
    seen: set[str] = set()

    def add(kind: str, value: str) -> None:
        key = f"{kind}:{value.lower()}"
        if key not in seen and len(found) < max_items:
            seen.add(key)
            found.append(FoundContact(kind, value))

    for m in EMAIL.finditer(text):
        email = m.group(0).strip(".")
        local, _, domain = email.lower().partition("@")
        if local in JUNK_LOCAL or domain in JUNK_DOMAINS or domain.endswith((".png", ".jpg", ".gif", ".svg", ".webp")):
            continue
        add("email", email)
    for m in LINKEDIN_PERSON.finditer(text):
        add("linkedin", m.group(0).rstrip("/"))
    for m in X_PROFILE.finditer(text):
        if m.group(1).lower() not in X_RESERVED:
            add("x", f"https://x.com/{m.group(1)}")
    return found
