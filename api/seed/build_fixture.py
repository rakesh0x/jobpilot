"""Regenerates seed/jobs.json: ~150 synthetic-but-realistic job snapshots across 8 sources.

Deterministic (fixed RNG) so the file is reviewable and stable. Run: python seed/build_fixture.py
Fixture records are *not* real postings; company names and URLs are fictional (`*.example`)."""
from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

rng = random.Random(20261220)
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)

COMPANIES = [
    ("Northwind Labs", "AI infrastructure"), ("Lumen Health", "health-tech"), ("Paperplane", "developer tools"),
    ("Orbit Freight", "logistics"), ("Quillbase", "data platform"), ("Tandem Pay", "fintech"),
    ("Fernhill", "climate software"), ("Kite & Co", "e-commerce"), ("Mosaic Robotics", "robotics"),
    ("Ledgerly", "accounting software"), ("Harbor AI", "applied ML"), ("Beacon Edu", "ed-tech"),
    ("Vantage Cloud", "cloud security"), ("Pinecone Street", "marketplace"), ("Runway Ops", "devops"),
    ("Saffron Foods", "food-tech"), ("Helix Genomics", "bio-tech"), ("Nimbus Mail", "email infrastructure"),
]
ROLES = [
    ("Backend Engineer", ["Python", "PostgreSQL", "FastAPI", "AWS"], "mid"),
    ("Senior Backend Engineer", ["Python", "Go", "PostgreSQL", "Kubernetes", "AWS"], "senior"),
    ("Full Stack Engineer", ["TypeScript", "React", "Node.js", "PostgreSQL"], "mid"),
    ("Frontend Engineer", ["TypeScript", "React", "Next.js", "CSS"], "mid"),
    ("Machine Learning Engineer", ["Python", "PyTorch", "MLOps", "SQL"], "senior"),
    ("AI Engineer", ["Python", "LLMs", "RAG", "FastAPI", "Docker"], "mid"),
    ("Data Engineer", ["Python", "SQL", "Airflow", "dbt", "Snowflake"], "mid"),
    ("DevOps Engineer", ["Kubernetes", "Terraform", "AWS", "CI/CD"], "mid"),
    ("Software Engineering Intern", ["Python", "JavaScript", "Git"], "intern"),
    ("Junior Software Engineer", ["JavaScript", "React", "SQL"], "junior"),
    ("Mobile Engineer", ["React Native", "TypeScript", "iOS", "Android"], "mid"),
    ("Product Designer", ["Figma", "Prototyping", "User research"], "mid"),
    ("Engineering Manager", ["Leadership", "Python", "System design"], "lead"),
    ("QA Automation Engineer", ["Playwright", "Python", "CI/CD"], "mid"),
]
LOCATIONS = [("Bengaluru, India", "hybrid"), ("Remote (India)", "remote"), ("Remote (Worldwide)", "remote"),
             ("Hyderabad, India", "onsite"), ("London, UK", "hybrid"), ("Berlin, Germany", "hybrid"),
             ("New York, NY", "hybrid"), ("Remote (EU)", "remote"), ("Pune, India", "hybrid")]
SOURCES = ["greenhouse", "lever", "ashby", "remotive", "remoteok", "hn", "yc", "wwr"]
ATS = {"greenhouse": "https://boards.greenhouse.io/{slug}/jobs/{id}", "lever": "https://jobs.lever.co/{slug}/{uuid}",
       "ashby": "https://jobs.ashbyhq.com/{slug}/{uuid}"}


def slug(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def description(company: str, domain: str, role: str, skills: list[str]) -> str:
    return (
        f"{company} builds {domain} products used by thousands of teams. We are hiring a {role}.\n\n"
        f"What you'll do\n- Design, build and ship features end to end\n- Work with product and design on scoping\n"
        f"- Improve reliability, performance and developer experience\n\n"
        f"What we're looking for\n- Experience with {', '.join(skills[:3])}\n- Clear written communication\n"
        f"- Nice to have: {', '.join(skills[3:]) or 'startup experience'}\n\nBenefits: flexible hours, learning budget, health cover."
    )


def build() -> list[dict]:
    jobs: list[dict] = []
    n = 0
    while len(jobs) < 168:
        company, domain = rng.choice(COMPANIES)
        role, skills, level = rng.choice(ROLES)
        loc, remote = rng.choice(LOCATIONS)
        source = rng.choice(SOURCES)
        n += 1
        age = rng.choice([1, 2, 3, 5, 8, 12, 20, 25, 45, 70]) if rng.random() < 0.85 else rng.randint(1, 5)
        posted = NOW - timedelta(days=age, hours=rng.randint(0, 20))
        s = slug(company)
        jid = 4_000_000 + n * 7
        uid = f"{rng.getrandbits(32):08x}-0000-4000-8000-{rng.getrandbits(48):012x}"
        if source in ATS:
            url = ATS[source].format(slug=s, id=jid, uuid=uid)
            ats = {"ats_provider": source, "ats_job_id": f"{s}:{jid if source == 'greenhouse' else uid}"}
        else:
            url = f"https://{s}.example/careers/{role.lower().replace(' ', '-')}-{n}"
            ats = {}
        jobs.append({
            "source": source, "source_job_id": f"{s}-{n}", "title": role, "company": company,
            "description": description(company, domain, role, skills), "location_raw": loc, "remote_type": remote,
            "employment_type": "internship" if level == "intern" else "full-time", "experience_level": level,
            "skills": skills, "job_url": url, "apply_url": url, "posted_at": posted.isoformat(),
            "company_domain": f"{s}.example", "company_website": f"https://{s}.example",
            "company_description": f"{company}: {domain}.", "authoritative": source in ATS,
            "salary_min": rng.choice([None, 1200000, 1800000, 90000, 120000]) if rng.random() < 0.4 else None,
            **ats,
        })
    # duplicates: the same posting seen via another source (same apply URL) -> must collapse to one job
    for original in rng.sample([j for j in jobs if j["source"] in ATS], 6):
        dup = dict(original, source="hn" if rng.random() < 0.5 else "remotive", source_job_id=original["source_job_id"] + "-dup",
                   authoritative=False)
        dup.pop("ats_provider", None)
        dup.pop("ats_job_id", None)
        jobs.append(dup)
    # expired: listings that have since been taken down
    for original in rng.sample(jobs[:100], 5):
        original["expired"] = True
    return jobs


if __name__ == "__main__":
    out = Path(__file__).with_name("jobs.json")
    data = build()
    out.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {len(data)} records to {out}")
