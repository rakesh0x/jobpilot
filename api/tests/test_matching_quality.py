from __future__ import annotations

import pytest

from app.matching.ontology import role_similarity
from app.matching.scorer import score_job
from app.resumes.extract import build_profile_from_extraction, heuristic_extract, post_validate

RESUME = """Jane Doe
jane@example.com | +1 (415) 555-0134
Experience
Backend Engineer, Acme Corp, 2019-2024
- Mentored engineers at three offices
Software Engineer Intern | Globex | Jun 2018 - Aug 2018
Education
B.Tech Computer Science, State University, 2015-2019
Skills
Python, FastAPI, PostgreSQL
"""


def _profile(text: str) -> dict:
    validated, _ = post_validate(heuristic_extract(text), text)
    return build_profile_from_extraction(validated)


def test_resume_lines_split_into_title_company_dates():
    profile = _profile(RESUME)
    assert profile["phone"] == "+1 (415) 555-0134"
    assert profile["target_roles"] == ["Backend Engineer", "Software Engineer Intern"]
    job, intern = profile["experience"]
    assert (job["company"], job["start"], job["end"]) == ("Acme Corp", "2019", "2024")
    assert intern["company"] == "Globex"
    assert 5 <= profile["years_experience"] <= 5.5
    assert profile["education"][0]["degree"] == "B.Tech Computer Science"
    assert profile["education"][0]["institution"] == "State University"


@pytest.mark.parametrize("line", ["2019-2024", "2019 - 2024", "06/2019 - 08/2024", "2019-06 to 2024-08", "Jun 2019 – Present"])
def test_date_ranges_are_not_phone_numbers(line):
    assert heuristic_extract(f"Jane Doe\nExperience\nBackend Engineer, Acme, {line}")["contact"]["phone"] is None


@pytest.mark.parametrize("phone", ["+91 98765 43210", "9876543210", "415-555-0134", "(415) 555-0134"])
def test_phone_formats(phone):
    assert heuristic_extract(f"Jane Doe\nPhone: {phone}")["contact"]["phone"] == phone


def test_dates_on_their_own_line_attach_to_the_entry_above():
    exp = heuristic_extract("Jane\nExperience\nData Analyst at Initech\n2020 - 2022")["experience"]
    assert exp == [{"company": "Initech", "title": "Data Analyst", "start": "2020", "end": "2022", "description": None}]


@pytest.mark.parametrize(
    ("title", "low", "high"),
    [
        ("Senior Backend Engineer", 100, 100),
        ("Full Stack Engineer", 70, 90),
        ("Software Engineer", 60, 70),
        ("Software Engineer, Payments", 50, 60),
        ("Software Engineer, Backend, Growth", 100, 100),
        ("Web Design Manager", 0, 35),
        ("Engineering Manager, Backend", 0, 35),
        ("Product Designer", 0, 0),
        ("Account Executive", 0, 0),
    ],
)
def test_role_similarity_for_backend_engineer(title, low, high):
    assert low <= role_similarity(title, ["Backend Engineer"]) <= high


def test_role_synonyms_still_match():
    assert role_similarity("ML Engineer", ["AI Engineer"]) == 100


def test_engineering_manager_is_not_a_product_manager():
    assert role_similarity("Engineering Manager, Ads Product Catalogs", ["Product Manager"]) <= 35
    assert role_similarity("Product Manager, Connections", ["Product Manager"]) == 100


def test_backend_job_outranks_web_design_manager():
    profile = _profile(RESUME)
    good = score_job(profile, {"title": "Backend Engineer"}, {"required_skills": ["Python", "PostgreSQL"]})
    bad = score_job(profile, {"title": "Web Design Manager"}, {})
    assert good.score >= bad.score + 20
