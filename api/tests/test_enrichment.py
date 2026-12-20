from __future__ import annotations

import httpx
import pytest

from app.enrichment import providers
from app.enrichment.contacts import extract_published_contacts
from app.enrichment.domain import judge_page
from app.enrichment.scan import scan_website


def test_contacts_only_what_is_literally_published():
    text = (
        "Acme is hiring! Apply: jobs@acme.io or ping our CTO https://www.linkedin.com/in/jane-doe/ "
        "and https://twitter.com/janedoe. Ignore noreply@acme.io, x@example.com, logo@2x.png "
        "and https://x.com/home https://linkedin.com/company/acme"
    )
    got = {(c.kind, c.value) for c in extract_published_contacts(text)}
    assert ("email", "jobs@acme.io") in got
    assert ("linkedin", "https://www.linkedin.com/in/jane-doe") in got
    assert ("x", "https://x.com/janedoe") in got
    assert not any("noreply" in v or "example.com" in v or v.endswith(".png") or "/company/" in v or v.endswith("/home") for _, v in got)
    assert extract_published_contacts(None) == [] and extract_published_contacts("no contacts here") == []


def test_no_email_is_ever_constructed():
    # a name + domain must NOT yield jane@acme.io: only literal addresses are extracted
    assert extract_published_contacts("Jane Doe, CTO at acme.io") == []


PAGE = "<html><head><title>Acme Robotics — build robots</title></head><body>" + "welcome " * 60 + "</body></html>"


@pytest.mark.parametrize(
    ("status", "html", "ats", "ok"),
    [
        (200, PAGE, False, True),
        (404, PAGE, False, False),
        (200, "<html><title>Acme Robotics</title>This domain is for sale. " + "x" * 300 + "</html>", False, False),
        (200, "<html><title>Totally Different</title>" + "lorem " * 80 + "</html>", False, False),
        (200, "<html><title>Totally Different</title>" + "lorem " * 80 + "</html>", True, True),
        (200, "<html></html>", True, False),
    ],
)
def test_domain_verification(status, html, ats, ok):
    assert judge_page("Acme Robotics Inc", "acme.com", status, html, ats_links_back=ats).verified is ok


def test_generic_company_name_is_not_verified():
    assert judge_page("The Co", "x.com", 200, PAGE).verified is False


@pytest.mark.asyncio
async def test_scan_respects_robots_and_only_keeps_own_domain_emails():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /team")
        if request.url.path == "/contact":
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  text="<p>hello@acme.io and partner@other.com</p>")
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>nothing</p>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await scan_website("acme.io", client)
    assert "/team" not in seen and result.blocked_by_robots == 1
    assert [c.value for c, _ in result.contacts] == ["hello@acme.io"]


@pytest.mark.asyncio
async def test_scan_treats_unreachable_robots_as_disallow():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await scan_website("acme.io", client)
    assert result.pages_fetched == 0


@pytest.mark.asyncio
async def test_paid_providers_are_off_and_only_verified_results_are_usable():
    assert set(providers.PROVIDERS) == {"context_dev", "mailmeteor", "leadocean", "apify", "openenrich", "socialcrawl"}
    for p in providers.PROVIDERS.values():
        assert p.enabled() is False
        with pytest.raises(providers.NotConfigured):
            await p.find_contacts("Acme", "acme.io")
    c = providers.ProviderContact
    kept = providers.usable([c("A", None, "a@x.io", None, None, True), c("B", None, "b@x.io", None, None, False),
                             c("C", None, None, None, None, True)])
    assert [k.name for k in kept] == ["A"]
