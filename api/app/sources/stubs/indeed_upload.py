from __future__ import annotations

from bs4 import BeautifulSoup

from app.sources.base import (
    BaseConnector,
    NormalizedJob,
    RawJob,
    infer_remote_type,
    normalize_raw,
    parse_salary_text,
)
from app.sources.registry import register


def parse_indeed_html(html: str) -> list[RawJob]:
    """Parse a user-saved Indeed results page (.html/.mhtml text) into RawJobs. The file itself is never stored."""
    soup = BeautifulSoup(html, "lxml")
    jobs: list[RawJob] = []
    for card in soup.select("div.job_seen_beacon, li div.cardOutline, [data-jk]"):
        title_el = card.select_one("h2.jobTitle a, h2 a, a.jcs-JobTitle")
        if not title_el:
            continue
        jk = title_el.get("data-jk") or card.get("data-jk")
        href = title_el.get("href") or ""
        url = f"https://in.indeed.com/viewjob?jk={jk}" if jk else (href if href.startswith("http") else f"https://in.indeed.com{href}")

        def text(sel: str, card=card) -> str | None:
            el = card.select_one(sel)
            return el.get_text(" ", strip=True) if el else None

        loc = text('[data-testid="text-location"], .companyLocation')
        salary = text('[data-testid="attribute_snippet_testid"], .salary-snippet-container, .estimated-salary')
        smin, smax, cur = parse_salary_text(salary)
        jobs.append(
            RawJob(
                source="indeed_upload",
                source_job_id=jk or url,
                title=title_el.get_text(" ", strip=True),
                company=text('[data-testid="company-name"], .companyName'),
                description=text(".job-snippet, [class*=snippet]"),
                location_raw=loc,
                remote_type=infer_remote_type(f"{loc or ''} {card.get_text(' ')[:300]}"),
                salary_min=smin,
                salary_max=smax,
                salary_currency=cur,
                job_url=url,
                apply_url=url,
                evidence="indeed_upload",
            )
        )
    return jobs


class IndeedUploadConnector(BaseConnector):
    """Not scheduled: jobs arrive through the authenticated upload endpoint, which calls parse_indeed_html."""

    key = "indeed_upload"
    display_name = "Indeed saved pages"
    default_enabled = False
    default_interval_min = 10_080
    authoritative = False

    def disabled_reason(self) -> str | None:
        return None

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)


register(IndeedUploadConnector())
