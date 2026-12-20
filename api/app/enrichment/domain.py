from __future__ import annotations

import re
from dataclasses import dataclass

from app.matching.ontology import normalize_company_name

PARKING_FINGERPRINTS = (
    "this domain is for sale", "domain is for sale", "buy this domain", "domain parking", "parked free",
    "is parked", "godaddy.com/forsale", "sedoparking", "hugedomains", "dan.com", "afternic",
    "renew your domain", "this site can’t be reached", "default web site page", "future home of",
)
_TAG = re.compile(r"<(title|meta)[^>]*>(.*?)</title>|<meta[^>]+(?:name|property)=[\"'](?:description|og:site_name|og:title)[\"'][^>]*>", re.I | re.S)


@dataclass
class DomainCheck:
    verified: bool
    reason: str


def _name_tokens(company_name: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", normalize_company_name(company_name)) if len(t) >= 3]


def judge_page(company_name: str, domain: str, status: int, html: str, ats_links_back: bool = False) -> DomainCheck:
    """Accept a candidate domain only if it answers 200, is not a parked page, and names the company
    (title/meta/body) or the company's ATS board links to it. Pure function so it's trivially testable."""
    if status != 200:
        return DomainCheck(False, f"http {status}")
    low = html.lower()
    if any(fp in low for fp in PARKING_FINGERPRINTS) or len(low.strip()) < 200:
        return DomainCheck(False, "parked or empty page")
    if ats_links_back:
        return DomainCheck(True, "ats board links to this domain")
    tokens = _name_tokens(company_name)
    if not tokens:
        return DomainCheck(False, "company name too generic to verify")
    head = " ".join(m.group(0) for m in _TAG.finditer(html)).lower()
    if all(t in head for t in tokens):
        return DomainCheck(True, "company name in title/meta")
    if all(t in re.sub(r"<[^>]+>", " ", low) for t in tokens):
        return DomainCheck(True, "company name in page body")
    return DomainCheck(False, "page does not mention the company")
