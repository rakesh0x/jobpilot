from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.core.time import ensure_utc, utcnow
from app.matching.ontology import (
    SENIORITY_RANK,
    canonicalize_skill,
    extract_skills_from_text,
    infer_seniority_from_title,
    is_agency_text,
    locations_match,
    normalize_company_name,
    normalize_seniority,
    role_similarity,
)
from app.matching.requirements import normalize_employment_type
from app.matching.weights import DEFAULT_PREFS, DEFAULT_WEIGHTS, merge_prefs, merge_weights

ATS_SOURCES = {
    "greenhouse",
    "lever",
    "ashby",
    "workable",
    "smartrecruiters",
}


@dataclass
class ScoreResult:
    score: int
    components: dict[str, dict[str, int]]
    explanation: dict[str, list[str]]
    excluded: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "components": self.components,
            "explanation": self.explanation,
            "excluded": self.excluded,
        }


def _v(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        value = obj.get(key, default)
    else:
        value = getattr(obj, key, default)
    return default if value is None else value


def _confirmed_skills(profile: Any) -> set[str]:
    out: set[str] = set()
    for item in _v(profile, "skills", []) or []:
        if isinstance(item, str):
            continue
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if name and item.get("confirmed") is True:
            out.add(canonicalize_skill(name))
    return out


def _confirmed_items(profile: Any, field: str) -> list[dict]:
    out = []
    for item in _v(profile, field, []) or []:
        if isinstance(item, dict) and item.get("confirmed") is True:
            out.append(item)
    return out


_DEGREE_RANK = {"phd": 4, "master": 3, "bachelor": 2, "degree": 1}


def _degree_rank_from_text(text: str | None) -> int:
    if not text:
        return 0
    t = text.lower()
    if any(k in t for k in ("phd", "ph.d", "doctorate")):
        return 4
    if any(k in t for k in ("master", "mtech", "m.tech", "m.s", "msc", "mba", "post graduate", "postgraduate")):
        return 3
    if any(k in t for k in ("bachelor", "btech", "b.tech", "b.e", "be ", "b.s", "bs ", "bsc", "undergraduate", "degree")):
        return 2
    return 1


def _candidate_education_rank(profile: Any) -> int:
    ranks = []
    for item in _confirmed_items(profile, "education"):
        text = " ".join(
            str(item.get(k, "")) for k in ("degree", "field", "level", "qualification")
        )
        ranks.append(_degree_rank_from_text(text))
    return max(ranks) if ranks else 0


def _component(score: float) -> int:
    return max(0, min(100, int(round(score))))


def _skills_component(profile: Any, req: dict, why: list[str], gaps: list[str]) -> int:
    required = {canonicalize_skill(s) for s in (req.get("required_skills") or []) if s}
    nice = {canonicalize_skill(s) for s in (req.get("nice_skills") or []) if s} - required
    if not required and not nice:
        why.append("No explicit skill requirements listed (neutral)")
        return 50
    have = _confirmed_skills(profile)
    matched_req = sorted(required & have)
    matched_nice = sorted(nice & have)
    missing_req = sorted(required - have)
    denom = 2 * len(required) + len(nice)
    raw = (2 * len(matched_req) + len(matched_nice)) / denom * 100 if denom else 0
    if matched_req or matched_nice:
        matched = matched_req + matched_nice
        label = ", ".join(matched[:6])
        why.append(f"{label} match required skills")
    if missing_req:
        gaps.append(f"{', '.join(missing_req[:6])} (required, not on your profile)")
    if not matched_req and not matched_nice and denom:
        gaps.append("No required skills found on your profile")
    return _component(raw)


def _role_component(profile: Any, job: Any, why: list[str], gaps: list[str]) -> int:
    title = _v(job, "title", "")
    target_roles = _v(profile, "target_roles", [])
    score = role_similarity(title, target_roles)
    if not target_roles:
        why.append("Role relevance neutral (no target roles set)")
    elif score >= 60:
        why.append(f'"{title}" aligns with your target roles')
    elif score > 0:
        why.append(f'"{title}" partially overlaps your target roles')
        gaps.append(f'Title "{title}" is only a partial match for your target roles')
    else:
        gaps.append(f'Title "{title}" does not match your target roles')
    return _component(score)


def _experience_component(
    profile: Any, job: Any, req: dict, prefs: dict, why: list[str], gaps: list[str], exclusions: list[str]
) -> int:
    profile_level = normalize_seniority(_v(profile, "experience_level", None))
    job_level = normalize_seniority(req.get("seniority")) or infer_seniority_from_title(_v(job, "title", ""))
    years = _v(profile, "years_experience", None)
    min_years = req.get("min_years")

    if years is not None and min_years is not None:
        if int(min_years) > float(years) + 2:
            exclusions.append(f"Requires {min_years}+ years of experience (you have {years:g})")

    if profile_level and job_level:
        gap = SENIORITY_RANK[job_level] - SENIORITY_RANK[profile_level]
        max_gap = prefs.get("max_seniority_gap")
        if max_gap is not None and gap > int(max_gap):
            exclusions.append(
                f"Seniority ({job_level}) is above your level ({profile_level}) by more than {max_gap}"
            )
        distance = abs(gap)
        level_score = {0: 100, 1: 75, 2: 45}.get(distance, 15)
    else:
        level_score = None

    if min_years is not None and years is not None:
        diff = float(min_years) - float(years)
        if diff <= 0:
            years_score = 100
        elif diff <= 1:
            years_score = 80
        elif diff <= 2:
            years_score = 60
        else:
            years_score = 20
        if diff > 0:
            gaps.append(f"Requires {min_years}+ years (you have {float(years):g})")
    else:
        years_score = None

    if level_score is not None and years_score is not None:
        score = 0.6 * level_score + 0.4 * years_score
    elif level_score is not None:
        score = level_score
    elif years_score is not None:
        score = years_score
    else:
        why.append("Seniority and years not specified (neutral)")
        return 50

    if profile_level and job_level:
        if abs(SENIORITY_RANK[job_level] - SENIORITY_RANK[profile_level]) == 0:
            why.append(f"Seniority matches ({job_level}-level)")
        else:
            why.append(f"Job is {job_level}-level, you are {profile_level}-level")
    if min_years is not None and years is not None and float(years) >= float(min_years):
        why.append(f"Requires {min_years}+ years (you have {float(years):g})")
    elif min_years is None and years is not None:
        why.append("No minimum years stated (neutral)")
    return _component(score)


def _location_component(
    profile: Any, job: Any, req: dict, prefs: dict, why: list[str], gaps: list[str], exclusions: list[str]
) -> int:
    remote_pref = str(_v(profile, "remote_pref", "any") or "any").lower()
    job_remote = str(_v(job, "remote_type", None) or req.get("remote_type") or "").lower()
    locations = [str(loc) for loc in (_v(job, "locations", []) or []) if loc]
    raw_loc = _v(job, "location_raw", None)
    if not locations and raw_loc:
        locations = [str(raw_loc)]
    if not job_remote:
        blob = " ".join(locations).lower()
        if "remote" in blob:
            job_remote = "remote"
        elif "hybrid" in blob:
            job_remote = "hybrid"
    preferred = [str(p) for p in (_v(profile, "preferred_locations", []) or []) if p]
    if _v(profile, "location", None):
        preferred.append(str(_v(profile, "location")))

    known = bool(locations or job_remote)
    if not known:
        if prefs.get("include_unknown_location", True):
            why.append("Location not specified (treated as neutral)")
            return 50
        exclusions.append("Location unknown (excluded by your preferences)")
        return 0

    if job_remote == "remote":
        if remote_pref in {"remote", "any"}:
            why.append("Remote (you accept remote)")
            return 100
        # Onsite/hybrid-preferring candidates may still accept remote roles.
        return 70  # allowed, not excluded - remote is broadly compatible

    if job_remote == "hybrid":
        if remote_pref in {"hybrid", "any"}:
            why.append("Hybrid (you accept hybrid)")
            return 100
        if preferred and any(
            locations_match(loc, p) >= 100 for loc in locations for p in preferred
        ):
            why.append(f"Hybrid role in {locations[0]} (matches your preferred location)")
            return 80
        exclusions.append("Hybrid role outside your preferred locations")
        return 0

    # onsite or unspecified remote type
    if not preferred:
        if remote_pref == "remote":
            exclusions.append("On-site role (you prefer remote)")
            return 0
        why.append("Location not constrained in your preferences")
        return 60
    best = 0
    best_label = None
    for loc in locations:
        for pref in preferred:
            m = locations_match(loc, pref)
            if m > best:
                best = m
                best_label = loc
    if best >= 100:
        why.append(f"{best_label or locations[0]} (preferred location)")
        return 100
    if best >= 60:
        why.append(f"{best_label or locations[0]} (same country as your preferred location)")
        return 60
    exclusions.append(f"Location not allowed: {locations[0] if locations else 'unknown'}")
    return 0


def _education_projects_component(
    profile: Any, req: dict, why: list[str], gaps: list[str]
) -> int:
    edu_req = str(req.get("education") or "").lower() or None
    req_rank = _DEGREE_RANK.get(edu_req, 0) if edu_req else 0
    if edu_req:
        req_rank = max(req_rank, 1)
    cand_rank = _candidate_education_rank(profile)
    if req_rank:
        if cand_rank >= req_rank:
            edu_score = 100
            why.append(f"Education requirement met ({edu_req})")
        elif cand_rank == 0:
            edu_score = 50
            gaps.append(f"Requires a {edu_req} degree (not listed on your profile)")
        else:
            edu_score = 30
            gaps.append(f"Requires a {edu_req} degree")
    else:
        edu_score = 60 if cand_rank else 60

    required = {
        canonicalize_skill(s) for s in (req.get("required_skills") or []) if s
    } | {canonicalize_skill(s) for s in (req.get("nice_skills") or []) if s}
    projects = _confirmed_items(profile, "projects")
    matched_project = None
    matched_skill = None
    project_skills: set[str] = set()
    for proj in projects:
        for skill in proj.get("skills") or []:
            project_skills.add(canonicalize_skill(str(skill)))
        text = f"{proj.get('name', '')} {proj.get('description', '')}"
        project_skills |= set(extract_skills_from_text(text))
    overlap = sorted(project_skills & required)
    if projects:
        if overlap:
            project_score = 100
            matched_skill = overlap[0]
            for proj in projects:
                pskills = {canonicalize_skill(str(s)) for s in (proj.get("skills") or [])}
                pskills |= set(extract_skills_from_text(f"{proj.get('name', '')} {proj.get('description', '')}"))
                if pskills & set(overlap):
                    matched_project = proj.get("name") or "Project"
                    break
            why.append(
                f'"{matched_project}" project uses {matched_skill} (required)' if matched_project else f"Projects use {matched_skill} (required)"
            )
        else:
            project_score = 40
            gaps.append("None of your projects overlap with the job's skills")
    else:
        project_score = 50

    if req_rank or projects:
        score = (0.6 * edu_score + 0.4 * project_score) if projects else edu_score
    else:
        score = 60
        why.append("No education requirement or projects listed (neutral)")
    if score > 0 and not why:
        why.append("Education and projects considered")
    return _component(score)


def _employment_salary_component(
    profile: Any, job: Any, req: dict, why: list[str], gaps: list[str], exclusions: list[str]
) -> int:
    job_type = normalize_employment_type(_v(job, "employment_type", None) or req.get("employment_type"))
    if not job_type:
        title = str(_v(job, "title", "")).lower()
        if "intern" in title:
            job_type = "internship"
    accepted = {normalize_employment_type(t) for t in (_v(profile, "employment_types", []) or []) if t}
    accepted.discard(None)
    if not accepted or not job_type:
        type_score = 70
        why.append("Employment type not specified or unconstrained (neutral)")
    elif job_type in accepted:
        type_score = 100
        why.append(f"{job_type.replace('_', ' ').title()} (you accept {job_type.replace('_', ' ')})")
    else:
        type_score = 0
        exclusions.append(f"Employment type not accepted: {job_type.replace('_', ' ')}")
        gaps.append(f"Employment type {job_type.replace('_', ' ')} is not in your accepted types")

    salary_min = _v(profile, "salary_min", None)
    job_min = _v(job, "salary_min", None)
    job_max = _v(job, "salary_max", None)
    job_offer = job_max if job_max is not None else job_min
    job_currency = _v(job, "salary_currency", None)
    prof_currency = _v(profile, "salary_currency", None)
    if salary_min is not None and job_offer is not None and (
        not job_currency or not prof_currency or str(job_currency).upper() == str(prof_currency).upper()
    ):
        if float(job_offer) >= float(salary_min):
            salary_score = 100
            why.append("Salary meets your expectation")
        else:
            salary_score = max(0, int(float(job_offer) / float(salary_min) * 100)) if salary_min else 0
            gaps.append("Salary below your expectation")
    else:
        salary_score = 70
        why.append("Salary not stated or no expectation set (neutral)")
    return _component(0.5 * type_score + 0.5 * salary_score)


def score_job(
    profile: Any,
    job: Any,
    requirements: dict[str, Any] | None = None,
    prefs: dict[str, Any] | None = None,
    weights: dict[str, Any] | None = None,
) -> ScoreResult:
    """Deterministic scoring of one job for one candidate. Pure Python; unit-tested."""
    req = requirements or {}
    p = merge_prefs(prefs)
    w = merge_weights(weights)
    why: list[str] = []
    gaps: list[str] = []
    exclusions: list[str] = []

    components: dict[str, dict[str, int]] = {}

    def add(name: str, value: int) -> None:
        components[name] = {"score": int(value), "weight": int(w.get(name, DEFAULT_WEIGHTS[name]))}

    add("skills", _skills_component(profile, req, why, gaps))
    add("role", _role_component(profile, job, why, gaps))
    add("experience", _experience_component(profile, job, req, p, why, gaps, exclusions))
    add("location", _location_component(profile, job, req, p, why, gaps, exclusions))
    add("education_projects", _education_projects_component(profile, req, why, gaps))
    add("employment_salary", _employment_salary_component(profile, job, req, why, gaps, exclusions))

    # Preferences-based hard exclusions
    title = str(_v(job, "title", "") or "")
    company_name = _v(job, "company_name", None)
    company_obj = _v(job, "company", None)
    if not company_name and isinstance(company_obj, dict):
        company_name = company_obj.get("name")
    company_name = company_name or ""
    normalized_company = normalize_company_name(company_name)
    for excluded in p.get("excluded_companies") or []:
        ex = str(excluded).strip().lower()
        if not ex:
            continue
        if ex in {company_name.lower(), normalized_company, normalize_company_name(ex)}:
            exclusions.append(f"Company excluded: {company_name}")
            break
    for kw in p.get("excluded_title_keywords") or []:
        k = str(kw).strip().lower()
        if k and k in title.lower():
            exclusions.append(f"Title contains excluded keyword: {kw}")
    if p.get("hide_agencies", True):
        if bool(_v(job, "is_agency", False)):
            exclusions.append(f"Agency listing excluded: {company_name}")
    description = _v(job, "description", "") or ""
    if not company_name or not _v(job, "is_agency", False):
        # agency keywords in the text (only when not explicitly marked non-agency)
        if _v(job, "is_agency", None) is None and is_agency_text(description, company_name):
            if p.get("hide_agencies", True):
                exclusions.append("Agency listing excluded")

    total_weight = sum(c["weight"] for c in components.values()) or 100
    raw_score = sum(c["score"] * c["weight"] for c in components.values()) / total_weight

    # Title keyword boosts (+5 each, capped at +15)
    boosts = []
    for kw in p.get("boost_title_keywords") or []:
        k = str(kw).strip().lower()
        if k and k in title.lower():
            boosts.append(str(kw).strip())
    if boosts and raw_score > 0:
        bonus = min(15, 5 * len(boosts))
        raw_score = min(100, raw_score + bonus)
        why.append(f"Boosted for {', '.join(boosts)} (+{bonus} points)")

    return ScoreResult(
        score=int(round(max(0, min(100, raw_score)))),
        components=components,
        explanation={"why": why, "gaps": gaps, "exclusions": exclusions},
        excluded=bool(exclusions),
    )


SOURCE_CONFIDENCE = {
    "greenhouse": 95,
    "lever": 95,
    "ashby": 95,
    "workable": 95,
    "smartrecruiters": 95,
    "yc": 90,
    "hn": 80,
    "remotive": 85,
    "remoteok": 85,
    "jobicy": 85,
    "himalayas": 85,
    "wwr": 85,
    "workingnomads": 85,
    "tavily_indeed": 60,
    "tavily_linkedin": 55,
    "indeed_upload": 60,
}


def base_hiring_confidence(source: str | None, ats_provider: str | None = None) -> int:
    if ats_provider and ats_provider.lower() in {s.lower() for s in ATS_SOURCES}:
        return 95
    if source and source.lower() in SOURCE_CONFIDENCE:
        return SOURCE_CONFIDENCE[source.lower()]
    return 50


def decay_confidence(base: int, last_verified_at: datetime | None, now: datetime | None = None) -> int:
    if last_verified_at is None:
        return max(0, base - 25)
    now = now or utcnow()
    age = now - ensure_utc(last_verified_at)
    score = base
    if age > timedelta(days=14):
        score -= 25
    elif age > timedelta(days=7):
        score -= 10
    return max(0, min(100, score))


def confidence_band(score: int) -> str:
    if score >= 80:
        return "High"
    if score >= 50:
        return "Medium"
    return "Low"


def is_stale(job: Any, now: datetime | None = None, stale_days: int = 30) -> bool:
    now = now or utcnow()
    posted = ensure_utc(_v(job, "posted_at", None))
    if posted is not None and (now - posted) > timedelta(days=stale_days):
        return True
    verified = ensure_utc(_v(job, "last_verified_at", None))
    if verified is not None and (now - verified) > timedelta(days=14):
        return True
    if verified is None:
        first_seen = ensure_utc(_v(job, "first_discovered_at", None))
        if first_seen is not None and (now - first_seen) > timedelta(days=14):
            return True
    return False


__all__ = [
    "ScoreResult",
    "score_job",
    "base_hiring_confidence",
    "decay_confidence",
    "confidence_band",
    "is_stale",
    "DEFAULT_PREFS",
    "ATS_SOURCES",
]
