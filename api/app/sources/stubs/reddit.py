from __future__ import annotations

from collections.abc import AsyncIterator

from app.sources.base import BaseConnector, NormalizedJob, RawJob, SyncContext, normalize_raw, parse_datetime
from app.sources.registry import register

SUBREDDITS = ["forhire", "remotejs", "hiring", "RemoteWork"]


class RedditConnector(BaseConnector):
    """Official Reddit API (OAuth app credentials). Disabled without keys."""

    key = "reddit"
    display_name = "Reddit"
    requires = ["REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"]
    default_enabled = False
    authoritative = False

    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]:
        from app.core.config import settings

        tok = await ctx.http.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(settings.REDDIT_CLIENT_ID, settings.REDDIT_CLIENT_SECRET),
            data={"grant_type": "client_credentials"},
            headers={"User-Agent": "jobpilot/1.0"},
        )
        if tok.status_code != 200:
            return
        headers = {"Authorization": f"bearer {tok.json()['access_token']}", "User-Agent": "jobpilot/1.0"}
        for sub in SUBREDDITS:
            resp = await ctx.http.get(f"https://oauth.reddit.com/r/{sub}/new", params={"limit": 50}, headers=headers)
            if resp.status_code != 200:
                continue
            for child in resp.json().get("data", {}).get("children", []):
                post = child.get("data", {})
                title = post.get("title") or ""
                if "[hiring]" not in title.lower() and "hiring" not in (post.get("link_flair_text") or "").lower():
                    continue
                yield RawJob(
                    source=self.key,
                    source_job_id=post.get("id"),
                    title=title.replace("[Hiring]", "").replace("[HIRING]", "").strip(" -:"),
                    company=post.get("author"),
                    description=post.get("selftext"),
                    job_url=f"https://www.reddit.com{post.get('permalink')}",
                    apply_url=f"https://www.reddit.com{post.get('permalink')}",
                    posted_at=parse_datetime(post.get("created_utc")),
                    evidence="reddit_post",
                )

    def normalize(self, raw: RawJob) -> NormalizedJob | None:
        return normalize_raw(raw)


register(RedditConnector())
