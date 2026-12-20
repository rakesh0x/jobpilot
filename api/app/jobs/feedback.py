from __future__ import annotations

import re
from typing import Any

from app.matching.requirements import normalize_seniority

FEEDBACK_REASONS = {
    "wrong_role",
    "too_senior",
    "too_junior",
    "location",
    "skills_mismatch",
    "company",
    "salary",
    "stale_listing",
    "already_applied",
    "not_interested",
    "other",
}

TITLE_STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "and",
    "for",
    "at",
    "in",
    "to",
    "or",
    "with",
    "engineer",
    "developer",
    "intern",
    "internship",
    "senior",
    "junior",
    "lead",
    "staff",
    "principal",
    "associate",
    "full",
    "part",
    "time",
    "remote",
    "software",
    "role",
    "position",
}


def dominant_title_keyword(title: str) -> str:
    tokens = [t for t in re.findall(r"[A-Za-z0-9+#]+", (title or "").lower()) if t not in TITLE_STOPWORDS]
    if not tokens:
        return (title or "").strip().lower().split(" ")[0] if title else ""
    # Prefer the longest meaningful token (e.g. "frontend", "backend", "sales", "data")
    return sorted(tokens, key=lambda t: (-len(t), tokens.index(t)))[0]


def _company_name(job: Any, company: Any) -> str:
    if company is not None and getattr(company, "name", None):
        return company.name
    return "Unknown Company"


def build_suggestions(
    job: Any,
    company: Any,
    profile: Any,
    prefs: dict[str, Any],
    rating: str,
    reasons: list[str],
) -> list[dict[str, Any]]:
    """One-click preference suggestions. Nothing changes until the user accepts."""
    suggestions: list[dict[str, Any]] = []
    keyword = dominant_title_keyword(job.title or "")
    excluded_companies = list(prefs.get("excluded_companies") or [])
    excluded_keywords = list(prefs.get("excluded_title_keywords") or [])
    boost_keywords = list(prefs.get("boost_title_keywords") or [])

    if rating == "relevant":
        if keyword and keyword not in [k.lower() for k in boost_keywords]:
            suggestions.append(
                {
                    "kind": "boost_keyword",
                    "label": f"Boost roles with '{keyword}' (+5 points)",
                    "changes": {"match_prefs": {"boost_title_keywords": boost_keywords + [keyword]}},
                }
            )
        return suggestions

    for reason in reasons:
        if reason == "company":
            name = _company_name(job, company)
            if name not in excluded_companies:
                suggestions.append(
                    {
                        "kind": "exclude_company",
                        "label": f"Hide all jobs from {name}",
                        "changes": {
                            "match_prefs": {"excluded_companies": excluded_companies + [name]}
                        },
                    }
                )
        elif reason in {"wrong_role", "skills_mismatch"}:
            if keyword and keyword not in [k.lower() for k in excluded_keywords]:
                suggestions.append(
                    {
                        "kind": "exclude_title_keyword",
                        "label": f"Add '{keyword}' to excluded title keywords",
                        "changes": {
                            "match_prefs": {
                                "excluded_title_keywords": excluded_keywords + [keyword]
                            }
                        },
                    }
                )
        elif reason == "too_senior":
            if int(prefs.get("max_seniority_gap", 1)) > 0:
                suggestions.append(
                    {
                        "kind": "tighten_seniority",
                        "label": "Only show roles at or below my level",
                        "changes": {"match_prefs": {"max_seniority_gap": 0}},
                    }
                )
        elif reason == "too_junior":
            req = job.requirements or {}
            job_level = normalize_seniority(req.get("seniority")) or "mid"
            suggestions.append(
                {
                    "kind": "raise_level",
                    "label": f"Set my experience level to {job_level}",
                    "changes": {"profile": {"experience_level": job_level}},
                }
            )
        elif reason == "location":
            if str(getattr(profile, "remote_pref", "") or "") != "onsite":
                suggestions.append(
                    {
                        "kind": "tighten_location",
                        "label": "Tighten location preference to on-site roles",
                        "changes": {"profile": {"remote_pref": "onsite"}},
                    }
                )
        elif reason == "salary":
            offer = job.salary_max if job.salary_max is not None else job.salary_min
            if offer is not None and float(offer) > 0:
                suggestions.append(
                    {
                        "kind": "raise_salary_min",
                        "label": f"Raise my salary minimum to {int(float(offer)):,}",
                        "changes": {"profile": {"salary_min": float(offer)}},
                    }
                )
        # stale_listing -> handled by enqueueing verification; already_applied / not_interested / other have no rule
    return suggestions
