from __future__ import annotations

from typing import Any

DEFAULT_WEIGHTS: dict[str, int] = {
    "skills": 30,
    "role": 25,
    "experience": 15,
    "location": 10,
    "education_projects": 10,
    "employment_salary": 10,
}

COMPONENT_LABELS = {
    "skills": "Skills",
    "role": "Role relevance",
    "experience": "Experience/seniority",
    "location": "Location/remote",
    "education_projects": "Education & projects",
    "employment_salary": "Employment type & salary",
}

DEFAULT_PREFS: dict[str, Any] = {
    "min_score_to_show": 40,
    "include_stale": False,
    "include_unknown_location": True,
    "excluded_companies": [],
    "excluded_title_keywords": [],
    "boost_title_keywords": [],
    "hide_agencies": True,
    "max_seniority_gap": 1,
}


def merge_weights(stored: dict[str, Any] | None) -> dict[str, int]:
    weights = dict(DEFAULT_WEIGHTS)
    if stored:
        for key in DEFAULT_WEIGHTS:
            if key in stored and stored[key] is not None:
                weights[key] = int(stored[key])
    return weights


def validate_weights(weights: dict[str, Any]) -> dict[str, int]:
    cleaned: dict[str, int] = {}
    for key in DEFAULT_WEIGHTS:
        value = weights.get(key, DEFAULT_WEIGHTS[key])
        if value is None:
            value = 0
        value = int(value)
        if value < 0 or value > 100:
            raise ValueError(f"weight '{key}' must be between 0 and 100")
        cleaned[key] = value
    if sum(cleaned.values()) != 100:
        raise ValueError("match weights must sum to 100")
    return cleaned


def merge_prefs(stored: dict[str, Any] | None) -> dict[str, Any]:
    prefs = {**DEFAULT_PREFS}
    if stored:
        for key, default in DEFAULT_PREFS.items():
            if key in stored and stored[key] is not None:
                value = stored[key]
                if isinstance(default, list):
                    prefs[key] = [str(v).strip() for v in value if str(v).strip()]
                elif isinstance(default, bool):
                    prefs[key] = bool(value)
                elif isinstance(default, int):
                    prefs[key] = int(value)
                else:
                    prefs[key] = value
    return prefs
