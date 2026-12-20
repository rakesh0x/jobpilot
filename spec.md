# JobPilot — AI Job Discovery & Application Platform

**Status:** Final spec for MVP (rev. 2: free-tier cloud architecture) · **Date:** 2026-12-20 · **Repo:** greenfield (empty)

A candidate uploads a resume once, sets preferences once, and gets a continuously updated, ranked, explained feed of real job openings from many sources, plus application prep (tailored resume, cover letter, answers) and a tracker — in one dashboard.

---

## 0. Changes from the original brief (and why)

These are deliberate edits to make the MVP shippable fast, cheap to run (free tier), and fast to use.

| # | Change | Why |
|---|---|---|
| 1 | **Postgres is the queue.** No Redis/Celery. `tasks` table + `SELECT … FOR UPDATE SKIP LOCKED`, drained by a bounded, on-demand worker (`python -m app.worker --once`) that GitHub Actions runs on a schedule (§9). | No always-on process to host or pay for; one fewer service; plenty for MVP volume. |
| 2 | **Matching is deterministic first, LLM second.** Scores and explanations come from a rules/embedding scorer computed in the worker. LLM is used only for (a) resume extraction, (b) job-requirement extraction (once per job, cached), (c) application materials. | Dashboard reads precomputed scores → sub-100 ms feed. No LLM call on page load. Cost is bounded per job, not per user×job. |
| 3 | **Matches are precomputed and stored** (`matches` table), recomputed when a job arrives or a profile changes. | Feed is a single indexed query. |
| 4 | **Connectors are tiered** (see §5). Tier 1 ships fully working without keys. Tier 2 needs a search key. Tier 3 ships as "upload/import" or disabled adapters with honest status. | Several listed sites (Cutshort, Instahyre, Wellfound, Jobright, Unstop, Internshala) have no public API and prohibit/block automated access. We won't pretend; we ship the adapter interface + a user-import path. |
| 5 | **Contact enrichment is out of the MVP critical path.** Only "published contact" extraction (from job text / company pages) ships. Paid people-search/email-finder providers are adapter stubs behind flags. | It's a supporting feature; it adds cost, legal risk, and latency. Never needed for the core loop. |
| 6 | **Auth is first-party** (email + password, argon2, opaque bearer session token — static frontend and API are on different origins). No third-party auth provider. | Fewer moving parts; one backend owns user isolation. |
| 7 | **Files go through one `Storage` interface** with three backends: `local` (dev only), `postgres` (MVP production: bytes in Neon), `s3` (later upgrade). Never Render's filesystem. | Render Free has an ephemeral disk; Postgres storage needs no extra account; S3/R2 is a config switch later. |
| 8 | **Generated documents export as DOCX + PDF** rendered on demand from stored markdown (not stored as files). | Users need downloadable files; markdown keeps editing simple; saves storage quota. |
| 9 | "Latency should be very high" is read as **"the app should feel very fast"** — perf budgets in §11. | Obvious intent. |
| 10 | **Everything runs in the cloud.** Job discovery, connector syncs, matching, resume parsing, and AI generation all run on cloud services (§2a). Nothing runs on the user's computer or the developer's/host's machine in production. A laptop is only used to write code and push to git. | Users just open a URL. Discovery runs whether or not anyone's computer is on. Outbound traffic to job sites comes from cloud IPs (GitHub Actions runners), not the host's. |
| 11 | **Free-tier infrastructure:** Render Free (static web + one API web service), Neon Free (Postgres), GitHub Actions (background sync). No Render Background Worker, no Render Postgres Free, no Google Cloud Run, no Oracle Cloud. | Payment verification blocks GCP/Oracle; Render Free has no workers or durable disk; Render Free Postgres expires. |
| 12 | **$0 to run, audited (§2b).** Frontend is a Next.js static export on a Render **Static Site** (CDN, never sleeps, uses no instance hours). The API is the only Render Free web service and is kept warm by a free uptime ping. Default LLM is a **free-tier** provider (Groq); job-requirement extraction is rule-based by default. Paid-only providers (X API, enrichment, Firecrawl beyond its free credits) are off. No payment method is added anywhere, so nothing can bill. | User requirement: pay nothing, and still feel fast. |

---

## 1. Goals / non-goals

**Goals (MVP)**
- Full workflow: register → upload resume → review/edit profile → preferences → discovery → ranked feed → job detail → prepare materials → open official link → mark applied → track.
- ≥10 working no-key sources on day one; background sync independent of the browser and of any always-on server.
- Every score has an explanation. Nothing invented: missing data is `null`.
- Fast: feed and detail pages feel instant (once the free-tier services are warm, see §11).
- Discovery failures never block access to saved jobs, profile, or application history.

**Non-goals (this version)**
- Browser automation of any kind: no Chromium, no Playwright application automation, no browser extensions, no computer-use agents (CUA), no automatic form submission.
- Bulk/cold email sending of any kind.
- Scraping login-protected content (including LinkedIn profiles), bypassing CAPTCHA/Cloudflare, reading browser cookies.
- Guessed email addresses as contacts.
- Mobile native apps (responsive web only).
- Anything in §18 (future phases).

---

## 2. Stack

| Layer | Choice |
|---|---|
| Frontend | Next.js (App Router, `output: 'export'` static build) + React + TypeScript + Tailwind + shadcn/ui, TanStack Query for client data fetching/cache. No server components/SSR (static hosting); dynamic pages use query params (`/app/job?id=…`). |
| Backend API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async, asyncpg), Alembic |
| DB | PostgreSQL 16 on Neon + `pg_trgm` (+ optional `pgvector`) |
| Worker | Same Python package, `python -m app.worker --once` — bounded run that drains the Postgres task queue and exits |
| Scheduler | GitHub Actions workflow (`sync.yml`): cron + `workflow_dispatch` |
| LLM | Provider interface (OpenAI-compatible + Anthropic). **Default: Groq free tier** (OpenAI-compatible endpoint, no card). Optional fallback: OpenRouter free models. Optional paid: Anthropic (`claude-sonnet-5-5` / `claude-haiku-5-5`). JSON-schema-constrained output, validated with Pydantic, one repair retry. |
| Embeddings (optional) | Provider interface; if unset, matching uses lexical + skill-ontology only |
| Resume parsing | `pypdf` / `pdfplumber` for PDF, `python-docx` for DOCX → text → LLM → JSON |
| Docs export | `python-docx` for DOCX; HTML→PDF via `weasyprint` |
| File storage | `Storage` interface: `local` (dev) · `postgres` (MVP prod) · `s3` (later) |
| HTTP | `httpx` async, per-source rate limiter + response cache table |
| Tests | `pytest` + `respx` (mocked HTTP), `vitest` for a few UI utils |
| Dev (optional) | `docker compose` (postgres only) + `make dev` |

### 2a. Cloud deployment (production = the only runtime)

```
            Render Static Site (free CDN, never sleeps)
 Browser ──▶ web: static Next.js export (HTML/JS/CSS)
    │
    └──── fetch + Bearer token (CORS) ────▶ Render Free Web Service: api (FastAPI)
                                              ▲ uptime ping /healthz every 5 min (no DB)
                                              │ pooled conn          optional GitHub API
                                              ▼                      workflow_dispatch
                                     ┌─────────────────┐ ◀──────────────────┐
                                     │   Neon Postgres │                    │
                                     │ data · tasks ·  │       api ─────────┘
                                     │ files · cache   │
                                     └────────▲────────┘
                                              │ direct conn
                         ┌────────────────────┴───────────────────┐
                         │ GitHub Actions `sync.yml` (cron 6 h +   │──▶ job sources / ATS APIs /
                         │ manual dispatch): python -m app.worker  │    Tavily / LLM API (free tiers)
                         │ --once  (bounded, then exits)           │
                         └────────────────────────────────────────┘
```

| Component | Platform | Runs |
|---|---|---|
| `web` | **Render Static Site** (free; global CDN; does not spin down; uses no instance hours) | static Next.js export; calls `api` directly by its public URL |
| `api` | **Render Free** Web Service (Docker) — the **only** Render compute service in the workspace | FastAPI: auth, profile, feed, applications, materials, imports, discovery requests. Never runs connectors. Kept warm by a free external uptime monitor hitting `/healthz` every 5 min. |
| `db` | **Neon Free** Postgres | all data, task queue, HTTP cache, small file blobs |
| background sync | **GitHub Actions** | `python -m app.worker --once` on schedule (~every 6 h) and on manual/API dispatch |
| file storage | `postgres` storage backend (Neon) | resumes; optional R2/S3 later via `STORAGE_BACKEND=s3` |
| AI | external LLM API, free tier (Groq) | configurable provider/key |
| keep-warm | UptimeRobot (or any free uptime monitor), 5-min HTTP check | `GET /healthz` on `api` (does not touch the DB, so Neon can still sleep) |
| secrets | Render env group (api) + GitHub Actions environment secrets (worker) | never in the repo, never on a laptop; `web` has no secrets (only the public `NEXT_PUBLIC_API_URL`) |

**Regions:** put Render (`api`, Singapore) and Neon (`aws-ap-southeast-1`, Singapore) in the same region, closest to users (India). Cross-region DB calls would add ~100–200 ms per query.

Rules:
- **All job discovery runs in GitHub Actions runners.** The browser never calls job sites; it only calls our `api`. The `api` never runs connectors. The host machine never runs connectors.
- **Not used:** Render Background Workers, Render Cron Jobs, Render Persistent Disks (all paid), Render Postgres Free (expires), Render's filesystem for anything durable.
- **Not used either:** Render static-site rewrites to proxy `/api` (users report ~0.5 s added per call), Render PR preview environments (each preview is another free web service and would burn instance hours), a second Render web service.
- `web` and `api` are independently deployable (separate Render services, separate root dirs, separate build filters). The worker ships from the same `api` package — there is one connector implementation, used identically by GitHub Actions, local dev, and tests.
- `git push` to `main` → Render auto-deploys `web` and `api`. **Migrations:** Render Free has no pre-deploy command, so the `api` runs `alembic upgrade head` on startup guarded by a Postgres advisory lock (`pg_advisory_lock(<migrate-key>)`, direct connection). The worker checks `alembic_version` on start and exits with a clear error if the schema is behind.
- Seed data: run once via `workflow_dispatch` input `task=seed` (same workflow, `python -m app.seed`) — not from a laptop.
- CI tests also run on GitHub Actions (`ci.yml`).
- Local `docker compose` is an optional developer convenience only; never used to run discovery for real users.

Neon connections: the `api` uses the **pooled** endpoint (`-pooler` host, PgBouncer transaction mode); the worker and migrations use the **direct** endpoint (advisory locks need a session).

### 2b. Zero-cost audit (checked 2026-12-20; re-check before launch, providers change limits)

**Golden rule: never add a payment method to Render, Neon, GitHub, Groq, Tavily, or anything else.** Without one, hitting a limit means "paused / throttled / 429", never a bill. Every external call is also capped by our own budgets (§9) well below the provider limit.

| Service | Free allowance (current) | Our worst-case usage | Verdict / guard |
|---|---|---|---|
| Render Static Site (`web`) | free; CDN; doesn't sleep; no instance hours | static files | ✅ $0 |
| Render Free web service (`api`) | 750 instance-hours / workspace / month; sleeps after 15 min idle (~1 min wake-up); ephemeral disk | kept warm 24×7 ≈ 744 h (31-day month) | ✅ $0 **only if `api` is the only free web service in the workspace** (no second service, no PR previews). If hours run out, Render suspends free services until the month resets — it does not bill. Admin page shows instance-hours used (from Render API, optional). |
| Neon Free | 1 GB storage / project; 100 CU-hours / project / month; scales to zero after 5 min idle | compute capped at **0.25 CU** (autoscaling max) → 100 CU-h = 400 active hours; usage ≈ worker 4×10 min/day (~20 h/mo) + user traffic. `/healthz` never touches the DB, so the keep-warm ping does not keep Neon awake | ✅ $0. Storage guarded by quotas + daily purge (§9); alert at 800 MB. Over the cap Neon blocks writes, not bills. |
| GitHub Actions | **public repo:** standard runners free, unlimited minutes · **private repo (Free plan):** 2,000 min/month (per-job, rounded up per minute) | scheduled 4×/day × ≤ 9 billed min = 36 · dispatched ≤ 3/day × ≤ 6 min = 18 · CI ≈ 5/day × 3 min = 15 → **≈ 69 min/day ≈ 2,100/month** worst case | ⚠️ **Recommended: public repo** (code is visible; secrets stay private in environment secrets; fork PRs never get them) → $0 with headroom. **If private:** set `WORKER_MAX_SECONDS=420`, `DISCOVERY_DISPATCH_MAX_PER_DAY=2`, CI only on PRs → ≈ 1,500 min/month. Without a payment method, GitHub stops runs at the quota instead of billing. |
| LLM — Groq free tier | rate-limited per model (order of ~30 req/min and a few hundred–1,000 req/day; tokens/day capped); no card | resume parse 1 call/upload; materials 1 call/prepare; requirement extraction **rule-based by default** (no LLM) | ✅ $0 for MVP scale (tens of users/day). Budget `LLM_DAILY_CALL_BUDGET=300`. On 429/budget exhausted: resume falls back to heuristic parsing, materials show "AI limit reached today — try later", optional fallback to OpenRouter free models. Check provider data-use terms; never send data to a provider whose free tier trains on inputs. |
| Tavily (Tier 2) | 1,000 credits/month, no card | basic search = 1 credit | ✅ $0 with `TAVILY_DAILY_BUDGET=30` and `TAVILY_MONTHLY_BUDGET=900` (was 200/day = 6,000/mo — would have blocked mid-month). |
| Firecrawl | small free credit allowance | off by default | ✅ disabled unless key set; `FIRECRAWL_DAILY_BUDGET=5`. |
| X / Twitter API | pay-per-use only for reading/search | — | ❌ **paid → disabled in MVP.** Adapter stays, off. |
| Reddit API | free for low-volume non-commercial OAuth apps | optional, ≤ 1 run/day | ✅ optional; off without keys. |
| Enrichment (Context.dev, Mailmeteor, LeadOcean, Apify, OpenEnrich, SocialCrawl) | paid / trial credits | — | ❌ off in MVP (already flags). |
| Tier 1 sources (ATS APIs, YC, HN, remote boards) | public, free | rate-limited by us | ✅ $0 |
| Uptime monitor (UptimeRobot free) | 50 monitors, 5-min interval | 1 monitor | ✅ $0 |
| Email reminders | optional; free SMTP (e.g. Gmail app password, Brevo free tier) | ≤ few/day | ✅ $0 or off |
| Domain | `*.onrender.com` subdomains | — | ✅ $0 (custom domain optional, paid) |
| Object storage (R2/S3) | not used in MVP | — | ✅ $0 |

**Total infrastructure + API cost: $0/month**, provided the four guards hold: (1) no payment methods; (2) one Render free web service only; (3) public repo, or the private-repo budget settings; (4) free-tier LLM + budgets as configured.

**Speed under $0:**
- Frontend: static files from Render's CDN → instant first paint, no cold start ever.
- API: kept warm by the 5-min ping → no ~1 min wake-up for users. Neon may still be asleep: the first DB query after > 5 min of no traffic adds ~0.3–1 s once; then normal.
- Same-region Render + Neon (Singapore) → feed query p95 < 150 ms warm (§11).
- No LLM, no third-party calls in any read path.
- If the keep-warm ping is ever disabled (or hours run out), the UI's "Waking up the server…" state covers the ~1 min cold start (§11).

### Repo layout
```
/web                Next.js app (static export → Render Static Site)
/api
  app/
    main.py         FastAPI app (+ startup migration under advisory lock)
    core/           config, db (pooled/direct engines), security, storage, llm, rate_limit, cache, budgets
    auth/           register/login/logout/session
    profiles/       candidate profile CRUD, LinkedIn export / GitHub / portfolio import, provenance
    resumes/        upload, text extraction, LLM structuring
    jobs/           normalized job schema, dedup, freshness, verification, queries
    sources/
      base.py       Connector protocol + registry
      yc.py hn.py greenhouse.py lever.py ashby.py workable.py smartrecruiters.py
      remotive.py remoteok.py jobicy.py himalayas.py wwr.py workingnomads.py
      tavily_indeed.py tavily_linkedin.py indeed_upload.py
      stubs/        cutshort.py instahyre.py wellfound.py internshala.py unstop.py jobright.py reddit.py x.py
    enrichment/     published-contact extraction, domain verification, provider stubs
    matching/       requirement extraction, scorer, explanations, weights, feedback rules
    applications/   materials generation, tracker, history, ApplicationSubmitter (interface only)
    discovery/      discovery requests, GitHub dispatch client, status aggregation
    sync/           queue, planner, worker (--once), leases, retries, worker runs, source health
    admin/          connector management, worker runs, budgets
    audit/          audit log
    worker.py       `python -m app.worker --once` entrypoint
    seed.py         `python -m app.seed`
  alembic/
  tests/
  seed/             seed jobs + demo resume
render.yaml         static site `web` + free web service `api` only (no previews)
api/Dockerfile  web/package.json
.github/workflows/  ci.yml  sync.yml
docker-compose.yml (optional dev only)  .env.example  Makefile  spec.md
```

---

## 3. Data model (PostgreSQL)

All user-owned tables have `user_id` FK + index; every query is scoped by the session user in a repository layer (never in handlers ad hoc).

- **users** — id (uuid), email (unique, citext), password_hash, is_admin, created_at, deleted_at
- **sessions** — id, user_id, token_hash, expires_at, created_at
- **candidate_profiles** — user_id (PK), full_name, email, phone, linkedin_url, github_url, portfolio_url, location, experience_level (`intern|entry|mid|senior|lead`), years_experience, target_roles text[], preferred_locations text[], remote_pref (`remote|hybrid|onsite|any`), employment_types text[], salary_min, salary_currency, skills jsonb (`[{name, source, confirmed}]`), education jsonb, experience jsonb, projects jsonb, certifications jsonb, achievements jsonb, source_resume_id, profile_version int, updated_at
  - Every item in `skills/education/experience/projects/certifications/achievements` carries `source` (`resume|manual|linkedin_export|linkedin_text|github|portfolio`) and `confirmed` bool (§4).
- **profile_imports** — id, user_id, kind (`linkedin_export|linkedin_text|github|portfolio`), storage_key null, status, extracted_json, created_at
- **resumes** — id, user_id, storage_key, filename, mime, size, sha256, extracted_text, parsed_json, parse_status, created_at (keep latest 3 per user)
- **stored_files** — key (PK), user_id, mime, size, sha256, data bytea, created_at (the `postgres` storage backend; `TOAST`-compressed)
- **companies** — id, name, normalized_name, website, domain, domain_verified bool, description, size_range, founded_year, yc_batch, is_agency bool, source_refs jsonb; unique(normalized_name, domain)
- **company_contacts** — id, company_id, name, title, linkedin_url, email, source, source_url, confidence (`published|verified|low`), created_at. **No `guessed` value exists.**
- **jobs** — id, company_id, title, description, location_raw, locations text[], remote_type, employment_type, experience_level, skills text[], salary_min, salary_max, salary_currency, job_url, canonical_url (unique), apply_url, source, source_job_id, ats_provider, ats_job_id,
  **posted_at** (original posting date, only if the source states it), **first_discovered_at**, **last_seen_at** (last sync that returned it), **last_verified_at** (last time the listing was directly confirmed live: ATS/API returned it, or a verification check passed), **closes_at** (if stated), is_active, **is_stale** (computed, §5), **expired_at**, **expiry_reason** (`removed_from_source|http_gone|missed_syncs|closing_date_passed|user_reports`),
  hiring_confidence (0–100), requirements jsonb (LLM-extracted, cached), content_hash, raw jsonb (trimmed to 32 KB)
  - unique(ats_provider, ats_job_id) where not null; unique(source, source_job_id) where not null; unique(canonical_url)
  - indexes: (is_active, first_discovered_at desc), (is_active, last_verified_at), gin(skills), gin trigram on title, company_id
- **job_sources** — job_id, source, source_url, source_job_id, first_seen_at, last_seen_at (many sources can point at one deduped job)
- **company_leads** — company with hiring *signals* but no verified listing (kept separate from jobs; never scored, never shown in the job feed)
- **matches** — user_id, job_id, score int, components jsonb, explanation jsonb (`{why:[], gaps:[], exclusions:[]}`), excluded bool, computed_at, profile_version; PK(user_id, job_id); index (user_id, excluded, score desc)
- **user_job_state** — user_id, job_id, saved, hidden, hidden_reasons text[], seen_at
- **match_feedback** — id, user_id, job_id, rating (`relevant|not_relevant`), reasons text[] (`wrong_role|too_senior|too_junior|location|skills_mismatch|company|salary|stale_listing|already_applied|not_interested|other`), note, created_at
- **applications** — id, user_id, job_id, status (`interested|saved|preparing|applied|assessment|interview|offer|rejected|withdrawn`), applied_at, next_follow_up_at, notes, created_at, updated_at; unique(user_id, job_id)
- **application_events** — id, application_id, kind (`status_change|note|apply_link_opened|materials_saved`), from_status, to_status, note, created_at
- **application_materials** — id, application_id, kind (`resume|cover_letter|answers`), content_md, version, created_at
- **sources** — key (PK), enabled, interval_minutes, rate_limit_per_min, max_seconds_per_run, max_records_per_run, last_attempt_at, last_success_at, last_count, last_error, consecutive_failures, paused_reason, config jsonb, cursor jsonb (incremental state), cache_hits, cache_misses
- **sync_runs** — id, source_key, worker_run_id, task_id, started_at, finished_at, status (`succeeded|partial|failed`), fetched, inserted, updated, deactivated, error
- **discovery_requests** — id, user_id, status (`queued|running|completed|partially_completed|failed`), dispatch_status (`dispatched|not_configured|throttled|dispatch_failed`), created_at, started_at, finished_at, summary jsonb (per-source counts/errors), new_matches int
- **tasks** — id, kind (`sync_source|match_job|rematch_user|extract_requirements|verify_job|import_profile|purge`), payload jsonb, priority int, idempotency_key, discovery_request_id null, run_at, attempts, max_attempts, status (`pending|running|succeeded|partial|failed|dead`), locked_by (worker_run_id), lease_until, last_error, created_at, finished_at
  - unique(idempotency_key) where status in (`pending`,`running`); index (status, priority desc, run_at)
- **worker_runs** — id, trigger (`schedule|dispatch|manual|local`), gh_run_id, gh_run_url, started_at, finished_at, status (`running|succeeded|partial|failed|skipped_locked`), exit_reason (`queue_empty|time_budget|error`), tasks_claimed, tasks_succeeded, tasks_failed, log_excerpt text (last 200 lines)
- **provider_usage** — provider (`tavily|firecrawl|llm|x|github_dispatch|…`), day date, calls int, units int (tokens/credits); PK(provider, day)
- **http_cache** — key (sha256 of provider+request), provider, response jsonb/text, fetched_at, ttl_seconds (raw Tavily/Firecrawl/API responses — reprocessable without repaying)
- **audit_log** — id, user_id, action, target, meta jsonb, ip, created_at
- **user_settings** — user_id, notify_email bool, digest_frequency, source_prefs jsonb, match_weights jsonb, match_prefs jsonb (§7)

Future phases (§18) add their own tables later; none are created now.

---

## 4. Candidate profile & resume intelligence

**Upload:** `POST /api/resumes` — PDF/DOCX only (magic-byte check, not just extension), ≤ `MAX_UPLOAD_MB` (default 5), counted against `USER_STORAGE_QUOTA_MB`, stored via the `Storage` interface under a random key, never publicly served (download via authenticated endpoint).

**Parse pipeline (synchronous in `api`, ~5–10 s, with progress UI):**
1. Extract text (pdfplumber → fallback pypdf; python-docx). Scanned PDFs with no text → tell user "we couldn't read text; please upload a text PDF/DOCX" (no OCR in MVP).
2. LLM call with a strict JSON schema: contact, education[], experience[], internships[], projects[], skills{languages, frameworks, tools, other}, certifications[], achievements[]. System prompt: *extract only what's written; use null/empty when absent; do not infer.*
3. Post-validation: every extracted skill/employer/title must appear (case-insensitive, fuzzy) in the resume text; anything not found is dropped. This is the "never invent" guard.
4. Derive normalized profile (target_roles suggestion, experience_level from dated experience, skills canonicalized through a skill-alias map e.g. `postgres → PostgreSQL`, `k8s → Kubernetes`). Items get `source=resume, confirmed=true`.
5. Show review screen; user edits everything; save bumps `profile_version` → enqueue `rematch_user`.

### Additional profile sources (all optional)
- **LinkedIn URL:** validated format, stored as a reference only. **Never fetched or scraped.**
- **LinkedIn information provided by the user:**
  - *Pasted text* (e.g. their About/Experience sections) → same LLM extractor with "extract only what's written".
  - *LinkedIn data export* (the official "Get a copy of your data" ZIP the user downloads themselves) → local CSV parser for `Profile.csv`, `Positions.csv`, `Education.csv`, `Skills.csv`, `Certifications.csv`. Processed in `api` with size limits; the ZIP is discarded after parsing.
- **GitHub URL:** public GitHub REST API (unauthenticated or with an optional token) → public repos' languages/topics/descriptions as **suggested** skills and projects. Runs as an `import_profile` task in the worker (no third-party fetch in the request path).
- **Portfolio URL:** optional single-page fetch (robots-respecting, 1 page, 1 MB cap) in the worker → suggested projects/skills.
- **Manual editing:** every field is editable at any time.

### Provenance rule — the resume is authoritative
- Employment, education and certifications from the **resume** (or added manually by the user) are `confirmed=true`.
- Items from LinkedIn text/export, GitHub, or portfolio arrive as `confirmed=false` and are shown with a source badge ("from GitHub — confirm?"). They conflict-check against resume items (same employer/dates → merge, mismatch → flagged for the user).
- Unconfirmed items **never** appear in tailored resumes or cover letters and contribute only to skill *suggestions*, not to matching, until the user confirms them.

---

## 5. Lead discovery engine

### Connector contract
```python
class Connector(Protocol):
    key: str                 # "yc", "greenhouse", ...
    requires: list[str]      # env keys needed; empty = works out of the box
    default_interval_min: int
    async def fetch(self, ctx: SyncContext) -> AsyncIterator[RawJob]: ...
    def normalize(self, raw: RawJob) -> NormalizedJob | None: ...
```
`SyncContext` provides: rate-limited `httpx` client (per-source token bucket, timeouts 15 s, robots.txt check for HTML fetches), `cache.get/put`, `budget` (per-provider daily budget check, §9), `deadline` (per-connector time budget), `cursor` (incremental state), `log`. Connectors never touch the DB or matching. The sync runner does: fetch → normalize → validate → dedup/upsert → mark seen/verified → enqueue `extract_requirements` + `match_job` for new/changed jobs. Connectors are plain Python and run unchanged in GitHub Actions, local dev, and tests.

`NormalizedJob` = the brief's common record + `source_job_id`, `ats_provider/ats_job_id`, `apply_url`, `posted_at` (only when stated), `closes_at`, `raw`. Unknown fields stay `None`. Pydantic validates.

### Tiers

**Tier 1 — no key needed, ship fully working**
| Source | Method | Notes |
|---|---|---|
| YC | Public Algolia index `YCCompany_production` with `isHiring` facet; app ID + search key discovered at runtime from the public companies page bundle (cached 24 h, never hardcoded). Split queries by batch/industry facets to stay under hit limits. Then company page Inertia `data-page` JSON for jobs + founders (public links only). | Incremental: store known companies + `updated_at`/hash; fetch company pages only for new/changed or hiring-flagged companies. |
| HN Who's Hiring | HN Algolia API: find latest "Ask HN: Who is hiring?" story, pull comments. Parse first line `Company \| Role \| Location \| REMOTE \| ...`, extract URLs/emails written in the post. | Each ATS URL found (`jobs.ashbyhq.com/x`, `boards.greenhouse.io/x`, `jobs.lever.co/x`) is added to the ATS board registry. |
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | Board tokens from registry (seeded list + discovered from HN/YC/search). |
| Lever | `api.lever.co/v0/postings/{company}?mode=json` | same |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true` | same; salary only when returned |
| Workable | `apply.workable.com/api/v1/widget/accounts/{sub}` | same |
| SmartRecruiters | `api.smartrecruiters.com/v1/companies/{id}/postings` | same |
| Remotive | public API | respect their rate guidance |
| Remote OK | `remoteok.com/api` | attribution link required |
| Jobicy | public API | |
| Himalayas | public jobs API | |
| We Work Remotely | public RSS feeds per category | |
| Working Nomads | public API/feed | |

**Tier 2 — needs a search key (Tavily; Firecrawl optional)**
| Source | Method |
|---|---|
| Indeed (search index) | Tavily search scoped `site:in.indeed.com` with role+location queries. Store only URL/title/snippet actually returned. No fetch of Indeed pages. |
| LinkedIn hiring posts | Tavily queries (`"hiring" "AI engineer intern" site:linkedin.com/posts`, founder/CTO variants, per target role × location). LLM classifier rejects coaching ads/advice/spam; extracts fields only if present in snippet. Stored as `company_leads` unless a concrete role + apply link is present. |
| ATS board discovery | Tavily `site:jobs.lever.co <role>`, etc. → feeds board registry. |
| Company domain discovery | Tavily/Firecrawl for missing websites; verified (see §6). |

All Tavily/Firecrawl responses cached in `http_cache` (default TTL 24 h), with a per-day request budget per provider.

**Tier 3 — user import or disabled adapters (honest)**
| Source | MVP behaviour |
|---|---|
| Indeed saved pages | Upload `.html`/`.mhtml` saved by the user → parser for job cards (title, company, location, remote, type, salary, snippet, posted, URL). Parsed in `api`; the file is not kept. |
| Cutshort, Instahyre, Wellfound, Internshala, Unstop, Jobright | Adapter files exist with the contract + normalization + tests against fixture data. `fetch()` runs only if an authorized integration/API key or user-provided export (CSV/JSON/HTML) is configured; otherwise status shows "Needs authorized access". Agency filter and size filters implemented in normalization. Where a site's robots/ToS allow public listing pages, a public-page fetcher can be enabled per source in admin — default **off**. |
| Reddit | Official Reddit API (OAuth app creds). Disabled without keys. |
| X / Twitter | Official API v2 recent search — **paid-only (pay-per-use), so off in the $0 MVP**. Disabled without key. Hard caps: `X_MAX_REQUESTS_PER_DAY`, `X_MAX_POSTS_PER_RUN`. |

### Normalization & dedup
1. **Canonical URL:** lowercase host, strip `utm_*`, `ref`, `source`, `gh_src`, fragments, trailing slashes; map known ATS URL shapes to `(ats_provider, ats_job_id)`.
2. **Match order:** `(ats_provider, ats_job_id)` → `canonical_url` → `(company_id, normalized_title, primary_location)` with trigram similarity ≥ 0.9 within 30 days.
3. On match: attach a `job_sources` row, update `last_seen_at` (and `last_verified_at` when the source is authoritative — ATS/official API), fill nulls (never overwrite non-null with null). `first_discovered_at` is set once and never changed.
4. **Company dedup:** normalized name (strip Inc/Pvt Ltd/Technologies/etc.) + domain.
5. **Agency filter:** keyword + known-agency list + "on behalf of our client" patterns → `companies.is_agency = true`, hidden by default.
6. **hiring_confidence:** base by evidence — ATS/official API listing = 95; YC jobs page = 90; job board API = 85; HN post (current month) = 80; Tavily Indeed snippet = 60; LinkedIn post = 40–70 by recency — then decays with `last_verified_at` age (−10 after 7 days, −25 after 14 days). Signal-only evidence (company growing, funding news, generic "we're hiring" with no role) goes to `company_leads`, **never** becomes a job, and never raises a job's confidence.

### Freshness & expiry
- **Timestamps:** `posted_at` (only if the source states it), `first_discovered_at`, `last_seen_at`, `last_verified_at`, `closes_at`.
- **Stale** (`is_stale=true`, badge + ranked lower, hidden if user setting `include_stale=false`): `posted_at` older than `JOB_STALE_DAYS` (default 30), or `last_verified_at` older than 14 days.
- **Expired** (`is_active=false`, `expired_at`, `expiry_reason`):
  - ATS/API source no longer returns it on a successful full sync (`removed_from_source`);
  - verification check returns 404/410 (`http_gone`);
  - not seen for 2 consecutive successful syncs of an incremental source (`missed_syncs`);
  - `closes_at` passed (`closing_date_passed`);
  - ≥ 2 distinct users report `stale_listing` and a verification check fails (`user_reports`).
- **Verification:** `verify_job` tasks (budgeted per run) re-check saved/applied jobs and top-matched jobs whose `last_verified_at` > 7 days, via the source API or one robots-allowed GET of the apply URL. Never for blocked sites (Indeed, LinkedIn).
- Expired jobs leave the feed but stay visible in Saved and Applications with a "No longer listed" badge.

### Security for untrusted content
Job text is data. LLM prompts wrap it in delimited blocks with an instruction that it cannot change instructions; outputs are schema-validated; no tools are exposed to the LLM in any job-processing call. HTML is sanitized (bleach) before display.

---

## 6. Company & contact enrichment (supporting, minimal)

MVP ships:
- **Published contacts** found in job text/HN posts/YC founder data (public LinkedIn/X links) → `company_contacts` with `confidence='published'` and `source_url`.
- **Domain verification:** candidate domain accepted only if (a) HTTP 200, not parked (parking-page fingerprints, registrar landing), and (b) page title/meta/body contains the normalized company name, or the job's ATS board links back to it.
- **Website scan** (opt-in per company, robots-respecting): `/`, `/about`, `/careers`, `/contact`, `/team` for published business emails + social links.

Behind flags (adapter stubs + interface + tests with mocks): Context.dev, Mailmeteor, LeadOcean, Apify, OpenEnrich, SocialCrawl. Only `verified` results stored. **No pattern-guessed emails, ever. No email sending.** (Outreach is a future phase, §18.)

---

## 7. Matching engine

### Requirement extraction (once per job, cached in `jobs.requirements`)
**Default (free): rule-based** — skill dictionary + regex for years/seniority/education/remote/type, run inline in the sync (no LLM, no cost). **Optional** (`REQUIREMENTS_LLM=true`, within the LLM budget): cheap LLM call as an `extract_requirements` task, only for jobs that already match ≥ 1 user above 40 → `{required_skills[], nice_skills[], min_years, seniority, education, employment_type, remote_type, locations[]}`. Fallback when LLM unavailable or over budget: the rule-based extractor.

### Scoring (pure Python, deterministic, unit-tested)
| Component | Default weight | Logic |
|---|---|---|
| Skills | 30 | weighted overlap: required skills ×2, nice ×1, via canonical skill aliases (+ embedding similarity if enabled); confirmed profile skills only |
| Role relevance | 25 | title vs target_roles: normalized token/synonym match (e.g. "ML Engineer" ≈ "AI Engineer") + embedding if enabled |
| Experience/seniority | 15 | distance between candidate level and job level; years vs min_years |
| Location/remote | 10 | exact city / remote acceptable / country match |
| Education & projects | 10 | degree requirement satisfied; project skills overlap with required skills |
| Employment type & salary | 10 | type in accepted set; salary ≥ expectation when both known (unknown = neutral, not penalised) |

Weights stored per user (`user_settings.match_weights`), defaults in config, must sum to 100.

### Matching preferences (`user_settings.match_prefs`, editable in Settings)
`min_score_to_show` (default 40) · `include_stale` (default false) · `include_unknown_location` (default true) · `excluded_companies[]` · `excluded_title_keywords[]` (e.g. "sales", "senior") · `boost_title_keywords[]` · `hide_agencies` (default true) · `max_seniority_gap` (default 1). Applied deterministically after scoring.

**Hard exclusions** (→ `excluded=true`, shown only under "Excluded" filter with reason): min_years > candidate years + 2; seniority above `max_seniority_gap`; location not allowed and not remote-compatible; employment type not accepted; company in `excluded_companies`; title hits `excluded_title_keywords`.

### Feedback on relevance
- Every card/detail has 👍 / 👎 ("Relevant?"). 👎 and **Hide** open an optional reason picker (`match_feedback.reasons`, `user_job_state.hidden_reasons`).
- Feedback adjusts the user's own ranking via explicit, explainable rules — no opaque model:
  - `company` → offer "Hide all jobs from X" (adds to `excluded_companies`).
  - `wrong_role` → offer to add a dominant title keyword to `excluded_title_keywords`.
  - `too_senior` / `too_junior` → offer to adjust `max_seniority_gap` / experience level.
  - `location`, `salary` → offer to tighten those preferences.
  - `stale_listing` → enqueue `verify_job`.
  - 👍 on a title → offer to add to `boost_title_keywords` (+5 points, shown in explanation).
  - Rules are offered as one-click suggestions; nothing changes silently. Change → `rematch_user`.
- Feedback rows are kept for future weight tuning.

**Explanation** is built from component evidence, never free-form:
```
92% match — AI Engineer Intern
Why it matches: Python, LLMs, FastAPI match required skills · "Agentic RAG" project uses LangChain (required) · Internship (you accept) · Bangalore (preferred)
Gaps: Kubernetes (required, not on your profile)
Hiring confidence: High — listed on company's Greenhouse board, verified 2 h ago · posted 3 days ago
```
**Job fit** (score) and **hiring confidence** are separate numbers, stored separately, shown as two badges, and never combined into one score. Sort options: best fit (default), newest, highest confidence.

### When matching runs
- New/changed job → `match_job` task scores it for all active users (vectorised batch; ~ms per pair). Runs in the worker.
- Profile/preferences/feedback-rule change → `rematch_user` task. Because the worker is not always on, the `api` additionally runs a **bounded inline rematch** (top 500 active jobs by recency, < 1 s of pure-Python scoring, no LLM) right after a profile save, so the feed updates immediately; the full `rematch_user` completes on the next worker run.
- Never on page load.

---

## 8. Application engine (user-controlled, dashboard-based)

**Explicit limitations of this version:** no Chromium, no Playwright application automation, no browser extensions, no computer-use agents (CUA), no automatic form submission, no remote browsers. The user submits every application themselves on the official site.

Flow on **Prepare application**:
1. Create/upgrade application to `preparing`.
2. One LLM call (`LLM_MODEL_SMART`, free tier by default) in `api` streams three sections: tailored resume (markdown, reorders/rephrases **only** confirmed profile facts; prompt receives confirmed profile JSON, not the raw resume, plus the job), cover letter, answers to common questions (why us, why this role, notice period/availability from profile, relevant project).
3. Fact-guard: any skill/employer/degree in the output not present in the confirmed profile is flagged in the UI ("not on your profile — remove or add to profile").
4. User edits in the editor; saving creates a new `application_materials` version (`materials_saved` event).
5. Download DOCX/PDF — rendered on demand from the saved markdown (not stored).
6. **Open official application** button → `apply_url` in a new tab. Logs an `apply_link_opened` event. **Does not change status.** On return to the tab, a non-blocking prompt asks "Did you submit your application?" → [Yes, mark as applied] [Not yet].
7. **Mark as applied** → status `applied`, `applied_at`, event row. Only an explicit user action sets this.

Tracker: kanban (desktop) / list (mobile) by status, drag or select to change, notes, dates, follow-up reminder (shows on Overview; email reminder if SMTP configured), full event history.

Future: an `ApplicationSubmitter` interface (`can_submit(job) -> bool`, `submit(application, materials) -> SubmissionResult`) exists in `applications/submitter.py` with **no implementations** and no callers; it is the hook for official application APIs or §18 automation.

---

## 9. Background sync & reliability

### Execution model: bounded, on-demand worker
`python -m app.worker --once [--max-seconds N] [--trigger schedule|dispatch|manual|local]`

1. Connect to Neon via the **direct** URL (`DATABASE_URL_DIRECT`), pool size `WORKER_DB_POOL_SIZE` (default 3).
2. Check schema version; exit 2 if migrations are behind.
3. Take `pg_try_advisory_lock(<worker-key>)`. If not acquired → record `worker_runs.status=skipped_locked`, exit 0 (**duplicate-worker prevention**, independent of GitHub's concurrency group).
4. Insert a `worker_runs` row (with `GITHUB_RUN_ID` / run URL when present).
5. **Reclaim** tasks with `status=running AND lease_until < now()` → back to `pending` (attempt counted) — recovers from a killed previous run.
6. **Plan:** for each enabled, non-paused source with `now ≥ last_attempt_at + interval_minutes`, enqueue `sync_source(key)` with idempotency key `sync:<key>:<window>` (no duplicates). Also enqueue `verify_job` (capped) and daily `purge`.
7. **Drain loop** (concurrency `WORKER_CONCURRENCY`, default 3): claim the next task —
   `UPDATE tasks SET status='running', locked_by=:run, lease_until=now()+:lease, attempts=attempts+1 WHERE id = (SELECT id FROM tasks WHERE status='pending' AND run_at<=now() ORDER BY priority DESC, run_at LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *`
   Priority: user discovery syncs (100) > `extract_requirements` (80) > `match_job`/`rematch_user` (70) > scheduled syncs (50) > `verify_job` (30) > `purge` (10). Match tasks spawned by syncs in the same run are processed in the same run.
   - Don't start a task if the remaining run budget < `WORKER_TASK_SAFETY_MARGIN_SECONDS` (default 60).
   - Each `sync_source` gets its own `deadline = min(source.max_seconds_per_run, remaining budget)` and `max_records_per_run`; on hitting either it saves the cursor and finishes as `partial` (the next run continues from the cursor).
   - Task handlers are **idempotent**: job upserts by unique keys, matches by PK upsert, cursor saved only after the batch commits.
8. **Results:** success → `succeeded`/`partial`; error → `failed` with `run_at = now() + backoff(attempts)` (2 min, 10 min, then next scheduled run) while `attempts < max_attempts` (default 3); after that → **`dead`** (never retried automatically; visible in admin with error; admin can requeue). Source bookkeeping (`last_attempt_at`, `last_success_at`, `last_count`, `last_error`, `consecutive_failures`) updated; `consecutive_failures ≥ 5` → auto-pause source (`paused_reason`) + admin badge.
9. **Exit** when no eligible task remains (`exit_reason=queue_empty`) or the time budget `WORKER_MAX_SECONDS` is spent (`time_budget`; unfinished tasks stay `pending`). Update `discovery_requests` statuses, finalize `worker_runs`, release lock. Exit code 0 even if some tasks failed (they're recorded); non-zero only on infrastructure failure (DB unreachable, schema mismatch, crash) so GitHub marks the run failed.

**Isolation:** every task runs in its own try/except and its own transactions; a failing connector never affects other tasks. **Rate limits:** per-source token bucket + per-host concurrency 2 (single worker per run, guaranteed by the advisory lock). **Incremental:** cursors (YC company hashes, HN last comment id, ATS content hashes, feed `last_seen` GUIDs).

### Scheduling: GitHub Actions (`.github/workflows/sync.yml`)
```yaml
on:
  schedule: [{ cron: "17 */6 * * *" }]      # ~every 6 h, off the top of the hour
  workflow_dispatch:
    inputs:
      trigger: { default: manual }            # "dispatch" when called by the api
      max_seconds: { default: "480" }
      task: { default: worker }               # worker | seed
concurrency: { group: jobpilot-sync, cancel-in-progress: false }   # never overlap; one run queued at most
permissions: { contents: read }
jobs:
  sync:
    runs-on: ubuntu-latest
    timeout-minutes: 12                       # hard kill > WORKER_MAX_SECONDS + setup
    environment: production                   # secrets scoped to this environment
    steps:
      - checkout · setup-python 3.12 · uv sync --frozen (cached)
      - run: python -m app.worker --once --trigger "${{ inputs.trigger || 'schedule' }}" --max-seconds "${{ inputs.max_seconds || '480' }}"
      - if: failure()  → POST to ALERT_WEBHOOK_URL (if set)
```
- **Secrets** (GitHub environment `production`): `DATABASE_URL_DIRECT`, `LLM_API_KEY`, `TAVILY_API_KEY`, `FIRECRAWL_API_KEY`, optional source keys. Workflows run only on the default branch; fork PRs never receive secrets. `permissions: contents: read` only.
- **Max duration:** worker budget 480 s (scheduled) / 300 s (dispatched); job `timeout-minutes: 12` (hard kill). Setup is kept < 1 min with `uv` + dependency cache. Minutes math and the public/private repo decision are in §2b (public repo = unlimited free minutes; private = settings that fit 2,000 min/month).
- **Cron caveats:** GitHub may delay or drop scheduled runs; the design tolerates it (tasks just wait). The admin page raises a **"sync overdue"** alert when the last successful `worker_runs` row is older than `SYNC_STALE_ALERT_HOURS` (default 9). Public-repo scheduled workflows are disabled after 60 days of repo inactivity → the same alert catches it.
- **Failure notifications:** (1) GitHub's built-in failed-workflow email; (2) optional `ALERT_WEBHOOK_URL` (Slack/Discord) step on failure; (3) admin page alerts for failed/overdue runs, dead tasks, auto-paused sources, and exhausted budgets.

### Discovery trigger ("Discover Jobs")
1. `POST /api/discovery/start` creates a `discovery_requests` row (`queued`) and child `sync_source` tasks (priority 100, idempotency `discover:<source>:<30-min window>` — sources synced < 30 min ago are skipped and reported as "fresh") plus `rematch_user`.
2. If `GITHUB_DISPATCH_TOKEN` is configured and the dispatch throttle allows (`DISCOVERY_DISPATCH_MIN_INTERVAL_MINUTES` global, default 15; `DISCOVERY_DISPATCH_MAX_PER_DAY`, default 3), the `api` calls `POST /repos/{GITHUB_REPO}/actions/workflows/{GITHUB_WORKFLOW_FILE}/dispatches` with `trigger=dispatch`, `max_seconds=300`. Token: fine-grained PAT limited to this one repo with **Actions: read & write** only, stored as a Render secret. `dispatch_status` = `dispatched | throttled | not_configured | dispatch_failed`.
3. If dispatch is unavailable, tasks stay queued for the next scheduled run. If a run is already in progress, GitHub queues one more run (concurrency group), and the in-progress run will likely pick up the tasks anyway.
4. Status shown to the user (polling `GET /api/discovery/{id}` every 5 s while open):
   - **Queued** — tasks pending; shows "Starting shortly" (dispatched) or "Next scheduled run ≈ HH:MM" (not dispatched).
   - **Running** — at least one child task claimed by a worker.
   - **Completed** — all child tasks `succeeded`, and `rematch_user` finished.
   - **Partially completed** — all child tasks finished, some `partial`/`failed`/`dead`; lists which sources.
   - **Failed** — all child sync tasks ended `failed`/`dead`.
   - Status is derived only from task rows written by the worker. **"Completed" is never shown before the worker actually finishes.** A request still queued after 2 scheduled windows shows "Delayed" with the reason (e.g. sync overdue).

### Budgets
| Budget | Default | Enforced by |
|---|---|---|
| Worker run time | 480 s scheduled / 300 s dispatched | worker deadline |
| Per-connector time / records per run | 120 s / 2,000 (per-source overridable) | `SyncContext.deadline` |
| Tavily calls/day · month | 30 · 900 (free tier = 1,000/mo) | `provider_usage` check before each call |
| Firecrawl calls/day | 5 (off unless key set) | same |
| LLM calls/day · tokens/day (api + worker) | 300 · 300 k (under Groq free limits) | same; over budget/429 → rule-based fallbacks, materials "try later" |
| X API | disabled (paid-only) | connector off |
| GitHub dispatches/day | 3 | `api` throttle |
| `verify_job` per run | 50 | planner |

### Database connection limits
- `api`: Neon **pooled** URL; SQLAlchemy pool 5, max_overflow 0; asyncpg `statement_cache_size=0` (PgBouncer transaction mode); statement timeout 15 s.
- worker & migrations: **direct** URL; pool 3; statement timeout 120 s; advisory locks.
- Neon cold start (compute auto-suspend) tolerated via connect retry (3 tries, 1 s backoff).

### Data retention (keeps Neon Free under its storage cap)
Daily `purge`: `http_cache` past TTL or > 7 days · `sync_runs`/`worker_runs` > 30 days · expired jobs > 90 days unless saved/applied by someone · `raw` trimmed to 32 KB · old resume versions beyond 3 per user. Admin shows DB size vs `DB_SIZE_ALERT_MB`.

### Degraded mode
The `api` never depends on the worker, GitHub, or job sites to serve reads. If discovery fails or is overdue, users still see their feed (last computed matches), saved jobs, profile, applications, and materials; a banner says "Job discovery delayed — last updated X ago".

Default source intervals (eligibility checked when a run starts; effective minimum ≈ the 6 h cron): ATS boards 6 h, remote boards 6 h, YC 12 h, HN 24 h (daily until the 5th of the month, then weekly), Tavily sources 24 h.

Source health is visible to all users (read-only summary) and to admins (full).

---

## 10. API (FastAPI, all under `/api`, JSON, `Authorization: Bearer <session token>`, CORS allow-list = `APP_URL` only)

```
POST   /auth/register | /auth/login | /auth/logout      GET /auth/me
POST   /resumes (multipart)          GET /resumes/{id}/file
GET/PUT /profile                     POST /profile/from-resume/{id}
POST   /profile/imports/linkedin-export (zip) | /linkedin-text | /github | /portfolio
POST   /profile/items/{id}/confirm   (confirm an unconfirmed imported item)
GET/PUT /settings                    (incl. match_weights, match_prefs)
GET    /jobs?q&skills&location&remote&type&level&size&source&min_score&posted_within&include_stale&sort&saved&hidden&cursor
GET    /jobs/{id}                    (job + company + match + sources + freshness + user state)
POST   /jobs/{id}/save | /unsave | /hide {reasons[]} | /unhide
POST   /jobs/{id}/feedback {rating, reasons[], note}
POST   /discovery/start              GET /discovery/{id}      GET /discovery/latest
GET    /sync/status                  (source health summary + last successful run)
GET    /applications                 POST /applications {job_id, status}
PATCH  /applications/{id}            (status, notes, dates)
POST   /applications/{id}/apply-link-opened
GET    /applications/{id}/events
POST   /applications/{id}/materials/generate   (streamed response read via fetch + ReadableStream; EventSource can't send the bearer header)
PUT    /applications/{id}/materials/{kind}
GET    /applications/{id}/materials/{kind}.docx|.pdf
POST   /imports/indeed  /imports/{source}   (saved page / export upload)
GET    /overview                     (counts + recent activity, one query bundle)
GET    /me/export   DELETE /me
GET    /healthz                      (no DB; used by Render)
admin: GET /admin/sources  PATCH /admin/sources/{key}  POST /admin/sources/{key}/test  POST /admin/sources/{key}/run
       GET /admin/sync-runs  GET /admin/worker-runs  GET /admin/tasks?status=dead  POST /admin/tasks/{id}/requeue
       GET /admin/budgets  GET /admin/alerts
```
Pagination is keyset (`score desc, job_id`). Pydantic validates every input. Admin routes require `is_admin`. `POST /admin/sources/{key}/test` runs the connector's `fetch` against a 10-record, 20 s limit **inside the worker** (enqueued + dispatched), not in the `api`.

---

## 11. Frontend & UX

**Pages:** `/` (landing + sign up), `/login`, `/onboarding` (3 steps), `/app` Overview, `/app/jobs` Discover, `/app/job?id=` (detail), `/app/applications`, `/app/application?id=` (materials editor), `/app/profile`, `/app/settings`, `/admin/sources` (sources, worker runs, dead tasks, budgets, alerts).

**Onboarding (target: < 2 minutes):**
1. Upload resume + LinkedIn URL (email prefilled from account); optional GitHub/portfolio URLs; optional "Import LinkedIn data export / paste LinkedIn text".
2. Review extracted profile — editable chips/tables, inline add/remove; imported items show source badges and a Confirm button.
3. Preferences — roles (suggested from resume), locations, remote, types, level, salary (optional) → "Find jobs" → lands on Discover. Inline rematch shows matches from already-collected jobs immediately (seed + previously synced) so it's never empty, with a discovery status chip (Queued / Running / Completed / Partially completed / Failed).

**Discover:** left filter rail (sheet on mobile), sticky search, cards with company, role, location, type, salary (only if known), fit score ring + separate confidence badge, freshness ("posted 3 d ago" / "found 5 h ago" / Stale badge), source chip, 2-line snippet, actions (Save, Hide (with reasons), 👍/👎, Prepare, Apply ↗, Mark applied). Optimistic updates for save/hide/status. Keyboard: `j/k` navigate, `s` save, `h` hide, `enter` open.

**Detail:** description (sanitized), company overview, requirements, match explanation + gaps, freshness timeline (posted / first found / last seen / last verified), sources list, apply link, prepare button.

**Performance budgets (the "feels instant" requirement, measured on warm services):**
- Feed API p95 < 150 ms (precomputed matches, single indexed query, 25 per page, keyset pagination).
- Detail API p95 < 100 ms.
- First load JS < 200 KB on app routes; static HTML shell from the CDN, data via TanStack Query (cached, stale-while-revalidate, persisted per session); prefetch detail on card hover; infinite scroll.
- No LLM in any read path. LLM generation streams (first tokens < 2 s).
- Resume parse shows step progress; profile appears in < 15 s.

**Free-tier cold starts:** the static frontend never sleeps. The `api` is kept warm by the 5-min uptime ping (§2b). As a safety net, every page fires a `GET /api/healthz` warm-up on load; if the API is asleep (ping disabled or free hours exhausted), the UI shows "Waking up the server…" with auto-retry instead of an error. The first DB query after Neon idles (> 5 min) adds ~0.3–1 s once.

Design: neutral shadcn theme, dark mode, responsive down to 360 px.

---

## 12. Security & privacy

- argon2id password hashing; session token random 32 bytes, stored hashed server-side, 30-day sliding expiry, revocable on logout. Because `web` (static site) and `api` are different `onrender.com` sites (cross-site; third-party cookies are blocked by Safari/Chrome), the token is sent as `Authorization: Bearer` and kept in `localStorage`; no cookies → no CSRF surface. XSS mitigations: strict Content-Security-Policy on the static site (Render static-site headers: `script-src 'self'`, `connect-src` = API origin), no `dangerouslySetInnerHTML` except sanitized job HTML, React escaping. CORS: only `APP_URL`, no credentials mode needed.
- Rate limit auth endpoints (per IP + per email).
- Row-level isolation via repository functions that require `user_id`; tests assert cross-user access returns 404.
- Upload validation (magic bytes, size, extension), per-user and global storage quotas, random storage keys, no public URLs; files served only through authenticated endpoints from the `Storage` backend.
- Secrets only via env (Render env groups; GitHub environment secrets); `.env` gitignored; settings via `pydantic-settings`. GitHub dispatch PAT is fine-grained, single-repo, Actions-only.
- Audit log: login, resume upload, profile change/import, material generation, status change, apply-link opened, export, deletion, admin source/task changes.
- `/me/export` → JSON + resume files zip. `DELETE /me` → hard-delete user data and stored files within the request; audit row keeps only user_id hash.
- External fetching (worker only): robots.txt honoured for HTML fetches, identifying User-Agent (generic app name + app URL), no CAPTCHA/Cloudflare bypass, no auth-walled pages (including LinkedIn profiles), no cookie use.
- Prompt-injection defence per §5.

---

## 13. Configuration (`.env.example`)

```
# Core
ENV=development                    # development | production (production refuses STORAGE_BACKEND=local)
APP_URL=http://localhost:3000
NEXT_PUBLIC_API_URL=http://localhost:8000   # web build-time: public api URL (https://jobpilot-api.onrender.com)
CORS_ORIGINS=http://localhost:3000          # api: allowed web origin(s)
DATABASE_URL=postgresql+asyncpg://jobpilot:jobpilot@localhost:5432/jobpilot          # api: Neon POOLED endpoint in prod
DATABASE_URL_DIRECT=postgresql+asyncpg://jobpilot:jobpilot@localhost:5432/jobpilot   # worker + migrations: Neon DIRECT endpoint
DB_POOL_SIZE=5
WORKER_DB_POOL_SIZE=3
SESSION_SECRET=change-me
ADMIN_EMAILS=                      # comma-separated; these users get is_admin

# LLM
LLM_PROVIDER=openai_compatible     # openai_compatible (Groq free, default) | anthropic (paid, optional) | none
LLM_API_KEY=
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_FALLBACK_BASE_URL=             # optional, e.g. OpenRouter (free models)
LLM_FALLBACK_API_KEY=
LLM_FALLBACK_MODEL=
LLM_MODEL_SMART=                   # a current Groq free-tier model that supports JSON mode (check console limits page)
LLM_MODEL_FAST=
LLM_DAILY_CALL_BUDGET=300
LLM_DAILY_TOKEN_BUDGET=300000
REQUIREMENTS_LLM=false             # rule-based requirement extraction by default ($0)
EMBEDDINGS_PROVIDER=none           # none | openai_compatible
EMBEDDINGS_API_KEY=
EMBEDDINGS_MODEL=

# Storage
STORAGE_BACKEND=postgres           # local (dev only) | postgres | s3
STORAGE_LOCAL_DIR=./data/uploads
S3_ENDPOINT=
S3_BUCKET=
S3_ACCESS_KEY_ID=
S3_SECRET_ACCESS_KEY=
MAX_UPLOAD_MB=5
USER_STORAGE_QUOTA_MB=20
TOTAL_STORAGE_QUOTA_MB=200
DB_SIZE_ALERT_MB=800               # Neon Free cap is 1 GB per project

# Worker (python -m app.worker --once)
WORKER_MAX_SECONDS=480
WORKER_TASK_SAFETY_MARGIN_SECONDS=60
WORKER_CONCURRENCY=3
TASK_LEASE_SECONDS=300
TASK_MAX_ATTEMPTS=3
CONNECTOR_MAX_SECONDS=120
CONNECTOR_MAX_RECORDS=2000
VERIFY_JOBS_PER_RUN=50
JOB_STALE_DAYS=30
HTTP_TIMEOUT_SECONDS=15
HTTP_USER_AGENT=JobPilotBot/1.0 (+${APP_URL}/bot)

# GitHub Actions dispatch (optional; api → workflow_dispatch)
GITHUB_DISPATCH_TOKEN=             # fine-grained PAT, this repo only, Actions: read & write
GITHUB_REPO=                       # owner/name
GITHUB_WORKFLOW_FILE=sync.yml
GITHUB_REF=main
DISCOVERY_DISPATCH_MIN_INTERVAL_MINUTES=15
DISCOVERY_DISPATCH_MAX_PER_DAY=3

# Alerts
ALERT_WEBHOOK_URL=                 # optional Slack/Discord webhook for failed runs
SYNC_STALE_ALERT_HOURS=9

# Search / crawl
TAVILY_API_KEY=
TAVILY_DAILY_BUDGET=30
TAVILY_MONTHLY_BUDGET=900          # free plan = 1,000 credits/month
FIRECRAWL_API_KEY=
FIRECRAWL_DAILY_BUDGET=5

# Optional profile sources
GITHUB_API_TOKEN=                  # optional; raises GitHub public-API rate limit for profile import

# Optional sources
REDDIT_CLIENT_ID=
REDDIT_CLIENT_SECRET=
X_BEARER_TOKEN=                    # X API is paid-only (pay-per-use) → leave empty for $0
X_MAX_REQUESTS_PER_DAY=20
X_MAX_POSTS_PER_RUN=100

# Optional enrichment (all off unless set)
CONTEXT_DEV_API_KEY=
MAILMETEOR_API_KEY=
LEADOCEAN_API_KEY=
APIFY_TOKEN=
OPENENRICH_API_KEY=
SOCIALCRAWL_API_KEY=

# Optional email (reminders only — never outreach)
SMTP_URL=
```
Where each variable lives: **Render `api`** — everything except worker-only tuning; **Render static site `web`** — `NEXT_PUBLIC_API_URL` (build-time, public); **GitHub environment `production`** — `DATABASE_URL_DIRECT`, LLM, search, source and enrichment keys, worker tuning, `ALERT_WEBHOOK_URL`.

Missing key ⇒ connector/provider reports `disabled: missing <KEY>` in health; never crashes. Missing `GITHUB_DISPATCH_TOKEN` ⇒ discovery waits for the next scheduled run (`dispatch_status=not_configured`). `LLM_PROVIDER=none` ⇒ resume parsing falls back to heuristic section parsing and materials generation is disabled with a clear message.

---

## 14. Testing

All external HTTP mocked with `respx` + fixture files in `tests/fixtures/<source>/`. DB tests run against a real Postgres service container in CI (needed for `SKIP LOCKED` and advisory locks).

- **Resume:** PDF + DOCX fixtures → text; LLM mocked → profile JSON; hallucination guard drops a skill not in text.
- **Profile:** create/update, version bump enqueues rematch; LinkedIn export CSV parsing; GitHub import produces `confirmed=false` items; unconfirmed items excluded from matching and tailored materials until confirmed.
- **Connectors:** one normalization test per connector (Tier 1–3) from fixtures; YC runtime key discovery from a fixture HTML; HN comment parser table tests; agency filter; Indeed saved-page parser.
- **Dedup:** ATS id, canonical URL variants (utm, trailing slash, gh_src), fuzzy title+company; null-fill without overwrite; `first_discovered_at` immutable.
- **Job freshness:** `last_seen_at`/`last_verified_at` updates; stale rule; each expiry reason (removed from source, 404/410, 2 missed syncs, closing date, user reports + failed verify); expired jobs leave the feed but stay in saved/applications; confidence decay.
- **Matching:** component scores, weights sum, each exclusion rule, explanation contains evidence for every nonzero component, unknown salary neutral, fit and confidence stored separately; company leads never scored.
- **Matching feedback:** 👍/👎 and hide reasons persisted; each reason yields the right one-click suggestion; accepting a suggestion updates `match_prefs` and rematches; `stale_listing` enqueues `verify_job`; nothing changes without acceptance.
- **Applications:** create, status transitions write events, materials versioning; `apply-link-opened` logs an event and does **not** change status; mark-applied only via explicit call.
- **AuthZ:** user B gets 404 on user A's resume, stored file, application, materials, match, discovery request.
- **Persistent file retrieval:** upload → retrieve byte-identical via `postgres` backend after an app restart (new process); quota enforcement; `local` backend refused in `ENV=production`; `s3` backend contract test with a mocked client.
- **Worker bounded execution:** exits with `queue_empty` when nothing eligible; exits with `time_budget` when the budget is spent and leaves remaining tasks `pending`; doesn't start a task inside the safety margin; per-connector deadline → `partial` + cursor saved.
- **PostgreSQL task claiming:** two concurrent claimers never get the same task (`SKIP LOCKED`); priority ordering; idempotency key prevents duplicate pending tasks; expired leases reclaimed.
- **Duplicate worker prevention:** second worker started while the first holds the advisory lock records `skipped_locked` and exits 0.
- **Worker failure and retry:** failing connector → backoff → retries → `dead` after max attempts; other tasks still complete; source auto-pauses after 5 consecutive failures; DB unreachable → non-zero exit; budget caps stop Tavily/LLM/X calls.
- **Discovery task state transitions:** queued → running → completed / partially_completed / failed derived from child tasks; never `completed` while any child is pending/running; dispatch statuses (`dispatched`, `throttled`, `not_configured`, `dispatch_failed`) with the GitHub API mocked.
- **Manual workflow dispatch:** dispatch client sends the correct endpoint, ref, and inputs; throttle limits respected; token never logged.
- **GitHub Actions scheduling assumptions:** a test parses `sync.yml` and asserts: cron present (6-hourly), `workflow_dispatch` with `trigger`/`max_seconds`/`task` inputs, `concurrency.group` set with `cancel-in-progress: false`, `timeout-minutes` > `WORKER_MAX_SECONDS`/60, `permissions` read-only, and the run command is `python -m app.worker --once`. Also: a run with tasks left over from a "missed" cron simply processes them next time.
- **Degraded mode:** with no worker runs / failed runs, feed, saved jobs, profile and applications endpoints still return 200 and the overdue banner flag is set.
- **E2E (one Playwright test in CI only, not product code):** the 12-step workflow against seeded data with LLM mocked; the worker is invoked in-process via `--once`.

---

## 15. Seed data

`python -m app.seed` (run via `sync.yml` with `task=seed` in the cloud, or `make seed` locally): admin + demo user (`demo@example.com` / `demo1234`, disabled when `ENV=production` unless `SEED_DEMO_USER=true`), demo resume, ~150 jobs from fixture snapshots across 8 sources (with companies, some duplicates to show dedup, some stale/expired), precomputed matches, a few applications in different statuses. Dashboard is useful the moment it boots.

---

## 16. Fastest path to a finished MVP

Build in vertical slices so there is a working app at the end of every step. Rough effort for one engineer + AI assistance.

| Step | Deliverable | Done when |
|---|---|---|
| 1. Skeleton (½ day) | Neon project (pooled + direct URLs), `render.yaml` (static site `web` + free web service `api`, Singapore), Dockerfile, FastAPI + Alembic (startup migration under advisory lock), Next.js static export + shadcn, bearer-token auth + CORS, UptimeRobot ping, `postgres` storage backend, auth end to end, `ci.yml`; **deployed on day 1** | can register/login/logout on the live Render URL |
| 2. Onboarding (1 day) | upload, parse, LLM extract, review/edit, preferences, provenance fields; LinkedIn text/export import | profile saved from a real resume |
| 3. Jobs core + worker (1 day) | schema, connector contract, sync runner, dedup, freshness fields, task queue, `python -m app.worker --once`, `sync.yml` (cron + dispatch + concurrency), **Greenhouse/Lever/Ashby + Remotive + RemoteOK** | a manual GitHub Actions run fills the Neon jobs table |
| 4. Matching + feed (1 day) | requirement extraction, scorer, explanations, matches table, inline rematch, Discover + Detail pages | ranked, explained feed with filters |
| 5. Apply loop (1 day) | prepare (streamed), editor, DOCX/PDF export, open link (no status change), mark applied, tracker + history | 12-step workflow passes on the live URL |
| 6. Discovery trigger + more sources (1 day) | discovery requests + status UI, GitHub dispatch client + throttle; YC, HN, Jobicy, Himalayas, WWR, Working Nomads, Workable, SmartRecruiters, ATS discovery | ≥10 live sources; "Discover Jobs" shows queued → running → completed |
| 7. Ops (½ day) | admin sources/worker runs/dead tasks/budgets/alerts, overdue alert, failure webhook, purge, overview, settings, export/delete, audit | admin can toggle/test/run sources and see run history |
| 8. Tier 2/3 + feedback (1 day) | Tavily Indeed + LinkedIn, Indeed upload, Tier-3 adapters + import, enrichment basics, verification tasks, match feedback + prefs, GitHub/portfolio import | key-gated sources light up when keys added; feedback suggestions work |
| 9. Hardening (½ day) | tests green, perf budgets checked (warm), cold-start UX, README | complete |

**≈ 7–8 working days.** Steps 1–5 alone (~4½ days) are a shippable MVP (discovery then runs on the 6-hour schedule and manual dispatch from the GitHub UI).

### Shortcuts we take on purpose
- One Render static site + one free Render web service + one free Neon database + GitHub Actions. No always-on worker, no Redis, no object store yet.
- Deterministic scoring; LLM only where it adds unique value, and cached.
- shadcn components, no custom design system.
- Tier 3 as import + adapters instead of fragile scrapers.
- Seeded fixtures double as test data and demo data.

### Deploy
1. Create a Neon project → copy the **pooled** and **direct** connection strings.
2. Connect the GitHub repo to Render → apply `render.yaml` (static site `jobpilot-web`, web service `jobpilot-api` plan `free`, region Singapore; PR previews off) → fill the `api` env group (`DATABASE_URL` = pooled, `STORAGE_BACKEND=postgres`, `ENV=production`, `CORS_ORIGINS`, Groq key, optional `GITHUB_DISPATCH_TOKEN`) and the static site's `NEXT_PUBLIC_API_URL`. **Do not add a payment method.**
2b. Create a free UptimeRobot HTTP monitor on `https://<api>.onrender.com/api/healthz`, every 5 min.
3. In GitHub → Settings → Environments → `production`: add worker secrets (`DATABASE_URL_DIRECT`, LLM/Tavily keys, `ALERT_WEBHOOK_URL`).
4. Push to `main` → Render deploys and the API migrates on startup → run `sync.yml` manually with `task=seed`, then once with `task=worker`.
5. Every later step is verified on the deployed URL, not on a laptop. Optional for developers: `docker compose up` + `python -m app.worker --once --trigger local` to iterate locally; never used for real users.

**Upgrade path (no code changes, only if ever wanted):** Render Starter for `api` (no keep-warm ping needed) · `STORAGE_BACKEND=s3` with R2 · Neon paid tier · shorter cron interval or a paid always-on runner executing the same `--once` command in a loop.

---

## 17. Completion report (to be produced at the end of implementation)

What was implemented · project structure · how to run · env vars (and where each lives: Render vs GitHub) · connectors working without keys (Tier 1) · integrations needing keys/authorized access (Tier 2/3, enrichment, GitHub dispatch) · known limitations · tests run and results.

### Known limitations (expected)
- Render Free: if the keep-warm ping stops or free hours run out, the API cold-starts (~1 min) or is suspended until the month resets; the frontend stays up and shows a waking/maintenance state.
- Free LLM tier is rate-limited: heavy days may show "AI limit reached — try later" for materials; resume parsing falls back to heuristics.
- X API and paid enrichment providers are disabled (paid-only).
- Discovery latency: scheduled every ~6 h (GitHub cron is best-effort); "Discover Jobs" is near-immediate only when dispatch is configured, otherwise it waits for the next scheduled run.
- Neon Free 1 GB storage cap → strict file quotas and data purging; resumes are small but this is not a document store.
- No OCR for scanned resumes.
- Tier-3 sites only via user import/authorized access.
- LinkedIn/Indeed coverage limited to what search providers index; LinkedIn profiles are never fetched.
- One worker at a time (advisory lock); fine to ~10k jobs/day within run budgets.
- Salary data sparse; never inferred.

---

## 18. Future phases (not in MVP — documented only)

These must not add tables, services, or dependencies now. Existing extension points: `ApplicationSubmitter` (interface only), `company_contacts` (published/verified only), the `Notifier` interface used for email reminders, and the task queue (new task kinds).

**Phase A — Career communication**
- WhatsApp Business API integration (official API, user opt-in).
- Daily WhatsApp job notifications (top new matches).
- Conversational career agent over the user's own profile, feed and tracker.
- User-controlled application approvals ("approve / skip" per prepared application).

**Phase B — Founder outreach**
- Founder and recruiter enrichment via the §6 provider adapters.
- Verified email discovery only (never pattern-guessed).
- Personalized cold outreach drafted per job, sent only with explicit per-message user approval.
- Follow-up sequences with limits and unsubscribe handling.
- Reply monitoring via the user's authorized mailbox integration.

**Phase C — Cloud application automation**
- Remote browser execution in an isolated cloud sandbox (never on the host or user machine).
- Playwright DOM interaction for supported ATS forms.
- Vision-based fallback for unknown forms.
- Application submission agents implementing `ApplicationSubmitter`, gated by per-application user approval, with full audit trails. Requires infrastructure beyond the free tier.
