# JobPilot

Job discovery and application tracking. It collects jobs from public sources, dedupes them, ranks them against your
resume with an explanation for each score, and tracks your applications. It never applies or contacts anyone for you.

- **Web:** https://jobpilot-web-8vjm.onrender.com
- **API:** https://jobpilot-api-dw8w.onrender.com (docs at `/api/docs`)

The API is on Render's free plan and sleeps after 15 idle minutes; the first request then takes up to a minute.

## Architecture

| Part | Runs on | Code |
|---|---|---|
| Web: Next.js static export | Render static site | `web/` |
| API: FastAPI | Render free web service (Docker, Ohio) | `api/app/main.py` |
| Worker: `python -m app.worker --once` | GitHub Actions, every ~6 h (`sync.yml`) | `api/app/worker.py` |
| Database, task queue and resume files | Neon Postgres (us-east-2) | `api/alembic/` |

```
api/app/sources/        one connector per job source
api/app/jobs/           dedup, freshness, feed
api/app/matching/       requirement extraction, role/skill ontology, scorer
api/app/resumes/        text extraction, parsing, never-invent guard
api/app/applications/   tracking, AI materials, PDF/DOCX export
api/app/sync/           task queue, planner, handlers
web/src/app/            pages
render.yaml             Render blueprint
spec.md                 full specification
```

## Run locally

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20+ and Docker (for Postgres).

```bash
cp .env.example .env
make install
make up           # Postgres on :5432
make migrate
make seed         # demo@example.com / demo1234
make api          # http://localhost:8000
make web-dev      # http://localhost:3000, in a second terminal
make worker       # optional: fetch real jobs once
```

Checks: `make test` (needs Postgres), `make lint`, `make web-build`, and `cd web && npm run e2e` (a browser test;
needs the seeded API running and the site built). CI runs all four on every push to `main`.

The web types are generated from the API schema. After changing an API schema, run `make openapi`; the web build then
fails anywhere the two disagree.

## Configuration

`.env.example` lists every variable. A missing optional key disables that feature and nothing else.

| Variable | Render API | Render web | GitHub env `production` |
|---|---|---|---|
| `DATABASE_URL` (Neon pooled) | yes | | |
| `DATABASE_URL_DIRECT` (Neon direct) | yes, for startup migrations | | yes |
| `SESSION_SECRET` | yes | | yes |
| `CORS_ORIGINS`, `APP_URL` (web URL) | yes | | |
| `NEXT_PUBLIC_API_URL` (read at build time) | | yes | |
| `LLM_API_KEY` | for AI materials | | optional |
| `LLM_MODEL_SMART`, `LLM_MODEL_FAST` | for AI materials, no defaults | | |
| `TAVILY_API_KEY` | optional | | optional |
| `ADMIN_EMAILS` | for `/admin` | | |
| `GITHUB_REPO`, `GITHUB_DISPATCH_TOKEN` | for on-demand discovery | | |
| `ALERT_WEBHOOK_URL` | | | optional |

If the API hostname changes, also update `connect-src` in `render.yaml`, or browsers will block API calls.

## Sources

| Access | Sources |
|---|---|
| No key needed | Greenhouse, Lever, Ashby, Workable, SmartRecruiters, YC, Hacker News, Remotive, RemoteOK, Jobicy, Himalayas, We Work Remotely, Working Nomads |
| Needs a key | LinkedIn and Indeed via Tavily search (`TAVILY_API_KEY`), Reddit (`REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`), X (`X_BEARER_TOKEN`, paid) |
| Your own export only | Indeed saved pages, Wellfound, Cutshort, Instahyre, Internshala, Unstop, Jobright |

## Status

**Working in production:** registration, resume upload and parsing, profile, ranked feed, and the scheduled sync.
Application tracking is deployed and covered by tests.

**Off until configured:** AI application materials and LLM resume parsing (LLM key and model names), LinkedIn/Indeed
search (Tavily key), on-demand discovery (GitHub token; until then discovery waits for the next scheduled run), and
paid enrichment providers.

**Tests:** 51 API tests cover admin, applications, enrichment, imports, matching, resume parsing, profile items and
configuration. Two browser tests cover the full journey (sign up, onboard, find a job, prepare and track an
application) and every signed-in page. Still missing from spec §14: connector fixtures, and worker and queue behaviour.

**Known limitations**

- Without an LLM key, resume parsing uses rules and works best with one `Title, Company, Dates` line per job.
- Missing job details score as neutral, so weak matches can still pass the default 40-point threshold. They rank low.
- Scanned resumes are not supported (no OCR).
- Render's 750 free hours a month are shared by every free service in the workspace. If they run out, the API is
  suspended until the next month.
- Neon's free plan has a storage cap, so uploads have quotas. GitHub's cron timing is best-effort.
