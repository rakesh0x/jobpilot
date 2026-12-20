from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PARAMS = {
    "ref",
    "source",
    "gh_src",
    "fbclid",
    "gclid",
    "trk",
    "trackingid",
    "lever-source",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gh_jid",
    "ashby_jid",
}


def canonicalize_url(url: str | None) -> str:
    if not url:
        return ""
    raw = url.strip()
    if not raw:
        return ""
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = "https://" + raw
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = parsed.port
    if (scheme == "https" and port in (None, 443)) or (scheme == "http" and port in (None, 80)):
        netloc = host
    else:
        netloc = f"{host}:{port}" if port else host

    path = re.sub(r"/+", "/", parsed.path or "/")
    if len(path) > 1:
        path = path.rstrip("/")
    if path == "/":
        path = ""

    query_pairs = []
    for key, value in parse_qsl(parsed.query, keep_blank_values=False):
        lower = key.lower()
        if lower.startswith("utm_") or lower in TRACKING_PARAMS:
            continue
        query_pairs.append((key, value))
    query_pairs.sort()
    query = urlencode(query_pairs)
    return urlunparse((scheme, netloc, path or "/", "", query, ""))


def detect_ats(url: str | None) -> tuple[str, str] | None:
    """Map known ATS URL shapes to (ats_provider, ats_job_id)."""
    if not url:
        return None
    try:
        parsed = urlparse(url if "://" in url else "https://" + url)
    except Exception:
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = [p for p in parsed.path.split("/") if p]
    query = dict(parse_qsl(parsed.query))

    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io"}:
        # /{token}/jobs/{id}
        if "jobs" in path:
            idx = path.index("jobs")
            if idx > 0 and idx + 1 < len(path):
                return "greenhouse", path[idx + 1]
        if "embed" in path and query.get("token"):
            return "greenhouse", query["token"]
    if host == "greenhouse.io" and "jobs" in path:
        idx = path.index("jobs")
        if idx > 0 and idx + 1 < len(path):
            return "greenhouse", path[idx + 1]

    if host == "jobs.lever.co" or host.endswith(".lever.co"):
        if len(path) >= 2:
            return "lever", path[1]
        if len(path) == 1 and query.get("id"):
            return "lever", query["id"]

    if host == "jobs.ashbyhq.com":
        if len(path) >= 2:
            return "ashby", path[1]

    if host in {"apply.workable.com", "www.workable.com", "workable.com"}:
        if host == "apply.workable.com" and len(path) >= 3 and path[1] == "j":
            return "workable", path[2]
        if host == "apply.workable.com" and len(path) >= 2:
            return "workable", path[1]
        if "j" in path:
            idx = path.index("j")
            if idx + 1 < len(path):
                return "workable", path[idx + 1]

    if host == "jobs.smartrecruiters.com":
        if len(path) >= 2:
            return "smartrecruiters", path[1]
    if host == "api.smartrecruiters.com" and len(path) >= 5 and path[0] == "v1":
        # /v1/companies/{company}/postings/{id}
        if "postings" in path:
            idx = path.index("postings")
            if idx + 1 < len(path):
                return "smartrecruiters", path[idx + 1]

    if host == "ycombinator.com" or host == "www.ycombinator.com":
        if "jobs" in path:
            idx = path.index("jobs")
            if idx + 1 < len(path):
                return "yc", path[idx + 1]
    if host == "news.ycombinator.com":
        if parsed.query:
            item_id = dict(parse_qsl(parsed.query)).get("id")
            if item_id:
                return "hn", item_id
    return None


def normalize_title_for_dedup(title: str) -> str:
    t = (title or "").lower()
    t = re.sub(r"\([^)]*\)", " ", t)
    t = re.sub(r"[^a-z0-9+# ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()
