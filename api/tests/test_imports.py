from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from app.sources.registry import get_connector

INDEED_HTML = """<html><body>
<div class="job_seen_beacon"><h2 class="jobTitle"><a data-jk="abc123" href="/rc/clk?jk=abc123"><span>Python Developer</span></a></h2>
<span data-testid="company-name">Zenith Soft</span><div data-testid="text-location">Bengaluru, Karnataka</div>
<div class="job-snippet">Build APIs with Python and Django. Hybrid.</div></div>
<div class="job_seen_beacon"><h2 class="jobTitle"><a data-jk="def456" href="/rc/clk?jk=def456"><span>Data Analyst</span></a></h2>
<span data-testid="company-name">Orion Data</span><div data-testid="text-location">Remote</div></div>
<div class="job_seen_beacon"><h2 class="jobTitle"><a data-jk="nocompany" href="/x"><span>No Company Role</span></a></h2></div>
</body></html>"""


def test_fixture_normalizes_and_has_duplicates_stale_and_expired():
    rows = json.loads((Path(__file__).parent.parent / "seed" / "jobs.json").read_text())
    assert 150 <= len(rows) <= 200
    assert len({r["source"] for r in rows}) == 8
    assert sum(1 for r in rows if r.get("expired")) == 5
    from app.sources.base import RawJob

    norms = [get_connector(r["source"]).normalize(RawJob(**{k: v for k, v in r.items() if k != "expired"})) for r in rows]
    assert all(n is not None for n in norms)
    urls = [n.canonical_url for n in norms]
    assert len(set(urls)) < len(urls)  # deliberate duplicates collapse on canonical URL


@pytest.mark.asyncio(loop_scope="session")
async def test_indeed_import_parses_cards_skips_bad_ones_and_requires_files(client, user):
    h, _ = user
    page = INDEED_HTML.replace("abc123", uuid.uuid4().hex[:10]).replace("def456", uuid.uuid4().hex[:10]).replace("Zenith Soft", "Zenith " + uuid.uuid4().hex[:6]).replace("Orion Data", "Orion " + uuid.uuid4().hex[:6])
    r = await client.post("/api/imports/indeed", files={"file": ("saved.html", page.encode(), "text/html")}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["parsed"] == 3 and body["created"] + body["duplicates"] == 2 and body["skipped"] == 1
    again = await client.post("/api/imports/indeed", files={"file": ("saved.html", page.encode(), "text/html")}, headers=h)
    assert again.json()["created"] == 0  # re-importing the same page creates nothing new

    assert (await client.post("/api/imports/indeed", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=h)).status_code == 415
    assert (await client.post("/api/imports/indeed", files={"file": ("empty.html", b"", "text/html")}, headers=h)).status_code == 422
    assert (await client.post("/api/imports/indeed", files={"file": ("p.html", b"<html>no cards</html>", "text/html")}, headers=h)).status_code == 422
    assert (await client.post("/api/imports/indeed", files={"file": ("a.html", INDEED_HTML.encode())})).status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_tier3_export_import_csv_json_and_isolation(client, user):
    h, _ = user
    n = uuid.uuid4().hex[:8]  # unique per run: the test DB persists between runs
    csv_data = f"title,company,location,url,salary\nBackend Intern,Pixel Labs {n},Remote,https://pixel{n}.example/jobs/1,₹20k-30k/month\n,NoTitle,Pune,https://x.example/2,\n"
    r = await client.post("/api/imports/internshala", files={"file": ("e.csv", csv_data.encode(), "text/csv")}, headers=h)
    assert r.status_code == 200 and r.json()["created"] == 1 and r.json()["skipped"] == 1
    js = json.dumps({"jobs": [{"job_title": "Founding Engineer", "employer": f"Seedling {n}", "city": "Bengaluru", "link": f"https://seedling{n}.example/f"}]})
    r = await client.post("/api/imports/wellfound", files={"file": ("e.json", js.encode(), "application/json")}, headers=h)
    assert r.status_code == 200 and r.json()["created"] == 1

    # one user's export must not leak onto the shared connector singleton
    assert get_connector("wellfound").config == {} and get_connector("internshala").config == {}

    assert (await client.post("/api/imports/greenhouse", files={"file": ("e.csv", b"a,b\n1,2", "text/csv")}, headers=h)).status_code == 404
    assert (await client.post("/api/imports/unstop", files={"file": ("e.txt", b"hi", "text/plain")}, headers=h)).status_code == 415
    assert (await client.post("/api/imports/unstop", files={"file": ("e.json", b"{not json", "application/json")}, headers=h)).status_code == 422
