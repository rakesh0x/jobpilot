from __future__ import annotations

import re
from collections.abc import AsyncIterator

from app.sources._common import get_json
from app.sources.base import (
    BaseConnector,
    NormalizedJob,
    RawJob,
    SyncContext,
    html_to_text,
    infer_remote_type,
    normalize_raw,
    parse_datetime,
)
from app.sources.registry import register

ATS_URL = re.compile(
    r"https?://(?:boards\.greenhouse\.io|job-boards\.greenhouse\.io|jobs\.lever\.co|jobs\.ashbyhq\.com|apply\.workable\.com)/([A-Za-z0-9_-]+)",
    re.I,
)
URL = re.compile(r"https?://[^\s<>\"')]+")
ATS_PROVIDER = {
    "greenhouse.io": "greenhouse",
    "lever.co": "lever",
    "ashbyhq.com": "ashby",
    "workable.com": "workable",
}


ROLE_WORDS = re.compile(
    r"\b(engineer|developer|designer|manager|scientist|analyst|architect|devops|sre|intern|lead|"
    r"researcher|founder|cto|recruiter|writer|support|sales|marketer|programmer|administrator|specialist)s?\b",
    re.I,
)
LOCATION_HINT = re.compile(r"remote|onsite|on-site|hybrid|\b[A-Z][a-z]+,\s?[A-Z]{2}\b|, (?:USA|UK|India|Germany|Japan|Canada|France)\b", re.I)


def parse_header(first_line: str) -> tuple[str | None, str | None, str | None]:
    """'Company | Role | Location | REMOTE | ...' (order varies) -> (company, role, location).

    The role is the first non-company field that names a job; posts without one are skipped (not guessed)."""
    parts = [p.strip() for p in re.split(r"\s*\|\s*", first_line) if p.strip()]
    if len(parts) < 2:
        return None, None, None
    company, rest = parts[0], parts[1:]
    role = next((p for p in rest if ROLE_WORDS.search(p) and len(p) <= 120), None)
    if role is None:
        return None, None, None
    location = next((p for p in rest if p != role and LOCATION_HINT.search(p)), None)
    return company, role, location


class HNConnector(BaseConnector):
    key = "hn"
    display_name = "HN Who's Hiring"
    default_interval_min = 720
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        stories = await get_json(
            ctx,
            "https://hn.algolia.com/api/v1/search_by_date",
            params={"query": "Ask HN: Who is hiring?", "tags": "story,author_whoishiring", "hitsPerPage": 5},
        )
        story = next((h for h in (stories or {}).get("hits", []) if "who is hiring" in (h.get("title") or "").lower()), None)
        if not story:
            return
        item = await get_json(ctx, f"https://hn.algolia.com/api/v1/items/{story['objectID']}")
        discovered: dict[str, list[str]] = ctx.cursor.setdefault("discovered_boards", {})
        for comment in (item or {}).get("children", [])[: ctx.max_records]:
            text = comment.get("text")
            if not text:
                continue
            plain = html_to_text(text.replace("<p>", "\n").replace("</p>", "\n")) or ""
            first = plain.splitlines()[0] if plain else ""
            company, role, location = parse_header(first)
            for m in ATS_URL.finditer(text):
                host = m.group(0).split("/")[2]
                prov = next((v for k, v in ATS_PROVIDER.items() if host.endswith(k)), None)
                if prov and m.group(1) not in discovered.setdefault(prov, []):
                    discovered[prov].append(m.group(1))
            if not (company and role):
                continue
            urls = URL.findall(text)
            hn_url = f"https://news.ycombinator.com/item?id={comment.get('id')}"
            apply_url = urls[0].rstrip(".,") if urls else hn_url
            yield RawJob(
                source=self.key,
                source_job_id=str(comment.get("id")),
                title=role[:200],
                company=company[:120],
                description=plain,
                location_raw=location,
                remote_type=infer_remote_type(first),
                job_url=hn_url,
                apply_url=apply_url,
                posted_at=parse_datetime(comment.get("created_at")),
                evidence="hn_post",
                raw={"story": story.get("objectID")},
            )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)


register(HNConnector())
