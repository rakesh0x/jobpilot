from __future__ import annotations

import io
import json

import pytest

from app.applications import export, materials
from tests.conftest import PROFILE

FAKE_OUTPUT = """=====RESUME=====
# Asha Rao
## Skills
Python, PostgreSQL, Kubernetes
## Experience
### Software Engineer — Globex Corp (2021-2024)
- Built **Python** services on PostgreSQL.
### Staff Engineer — Initech (2024-now)
- Led things.
## Education
### B.Tech — NIT Trichy
=====COVER_LETTER=====
Dear team,

I build APIs.
=====ANSWERS=====
### Why this role?
Because APIs.
"""


class FakeLLM:
    available = True

    async def stream_text(self, *, system, user, model=None):
        for i in range(0, len(FAKE_OUTPUT), 40):
            yield FAKE_OUTPUT[i : i + 40]


def test_split_sections_and_missing_marker():
    s = materials.split_sections(FAKE_OUTPUT)
    assert s["resume"].startswith("# Asha Rao") and s["cover_letter"].startswith("Dear team")
    assert materials.split_sections("no markers here") == {"resume": "", "cover_letter": "", "answers": ""}


def test_fact_guard_flags_unsupported_claims():
    pj = {"skills": ["Python", "PostgreSQL"], "experience": [{"company": "Globex Corp"}], "education": [{"institution": "NIT Trichy"}]}
    flags = materials.fact_guard(materials.split_sections(FAKE_OUTPUT)["resume"], pj)
    got = {(f["kind"], f["term"]) for f in flags}
    assert ("employer", "Initech") in got
    assert any(k == "skill" and "kubernetes" in t.lower() for k, t in got)
    assert not any(t == "Globex Corp" or t == "NIT Trichy" for _, t in got)


def test_export_formats_open_and_contain_text():
    md = "# Name\n## Skills\n- **Python**\n- SQL\n\nPlain & <tag> paragraph."
    from docx import Document

    doc = Document(io.BytesIO(export.to_docx(md)))
    assert "Plain & <tag> paragraph." in [p.text for p in doc.paragraphs]
    pdf = export.to_pdf(md)
    assert pdf.startswith(b"%PDF")


@pytest.mark.asyncio(loop_scope="session")
async def test_application_lifecycle(client, user, job_id, monkeypatch):
    headers, _ = user
    r = await client.post("/api/applications", json={"job_id": job_id}, headers=headers)
    assert r.status_code == 201 and r.json()["status"] == "interested"
    app_id = r.json()["id"]
    again = await client.post("/api/applications", json={"job_id": job_id}, headers=headers)
    assert again.status_code == 200 and again.json()["id"] == app_id  # idempotent

    # opening the official link logs an event but must NOT change status
    r = await client.post(f"/api/applications/{app_id}/apply-link-opened", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "interested"

    # generation needs a confirmed profile
    r = await client.post(f"/api/applications/{app_id}/materials/generate", headers=headers)
    assert r.status_code == 422
    assert (await client.put("/api/profile", json=PROFILE, headers=headers)).status_code == 200

    # LLM not configured -> clear 503
    r = await client.post(f"/api/applications/{app_id}/materials/generate", headers=headers)
    assert r.status_code == 503

    monkeypatch.setattr("app.applications.router.build_llm", lambda session: FakeLLM())

    async def ok_budget(*a, **k):
        return None

    monkeypatch.setattr("app.applications.router.budgets.check_budget", ok_budget)
    async with client.stream("POST", f"/api/applications/{app_id}/materials/generate", headers=headers) as resp:
        assert resp.status_code == 200
        lines = [json.loads(line) async for line in resp.aiter_lines() if line]
    assert lines[0]["type"] == "chunk" and lines[-1]["type"] == "done"
    done = lines[-1]
    assert [m["kind"] for m in done["materials"]] == ["resume", "cover_letter", "answers"]
    assert {"employer", "skill"} <= {f["kind"] for f in done["flagged"]}

    detail = (await client.get(f"/api/applications/{app_id}", headers=headers)).json()
    assert detail["status"] == "preparing" and len(detail["materials"]) == 3

    # editing creates a new version
    r = await client.put(f"/api/applications/{app_id}/materials/resume", json={"content_md": "# Edited"}, headers=headers)
    assert r.status_code == 200 and r.json()["version"] == 2
    assert (await client.put(f"/api/applications/{app_id}/materials/bogus", json={"content_md": "x"}, headers=headers)).status_code == 404

    docx = await client.get(f"/api/applications/{app_id}/materials/resume.docx", headers=headers)
    pdf = await client.get(f"/api/applications/{app_id}/materials/cover_letter.pdf", headers=headers)
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert (await client.get(f"/api/applications/{app_id}/materials/resume.exe", headers=headers)).status_code == 404

    # only an explicit update marks applied
    r = await client.patch(f"/api/applications/{app_id}", json={"status": "applied"}, headers=headers)
    assert r.json()["status"] == "applied" and r.json()["applied_at"]
    kinds = [e["kind"] for e in (await client.get(f"/api/applications/{app_id}/events", headers=headers)).json()]
    assert {"created", "apply_link_opened", "materials_saved", "status_changed"} <= set(kinds)


@pytest.mark.asyncio(loop_scope="session")
async def test_applications_are_private_to_their_owner(client, user, job_id):
    headers, _ = user
    app_id = (await client.post("/api/applications", json={"job_id": job_id}, headers=headers)).json()["id"]
    other = await client.post("/api/auth/register", json={"email": "other-" + app_id[:8] + "@example.com", "password": "password123"})
    h2 = {"Authorization": f"Bearer {other.json()['token']}"}
    for method, url in [("get", f"/api/applications/{app_id}"), ("get", f"/api/applications/{app_id}/events"),
                        ("get", f"/api/applications/{app_id}/materials/resume.pdf")]:
        assert (await getattr(client, method)(url, headers=h2)).status_code == 404
    assert (await client.patch(f"/api/applications/{app_id}", json={"status": "offer"}, headers=h2)).status_code == 404
    assert (await client.get("/api/applications", headers=h2)).json() == []


@pytest.mark.asyncio(loop_scope="session")
async def test_unknown_job_is_404(client, user):
    headers, _ = user
    r = await client.post("/api/applications", json={"job_id": "00000000-0000-0000-0000-000000000000"}, headers=headers)
    assert r.status_code == 404
