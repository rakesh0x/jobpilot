from __future__ import annotations

from functools import lru_cache
from urllib.parse import urlparse

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven configuration (see .env.example)."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
        case_sensitive=True,
    )

    # Core
    ENV: str = "development"
    APP_URL: str = "http://localhost:3000"
    NEXT_PUBLIC_API_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:3000"
    DATABASE_URL: str = "postgresql+asyncpg://jobpilot:jobpilot@localhost:5432/jobpilot"
    DATABASE_URL_DIRECT: str = "postgresql+asyncpg://jobpilot:jobpilot@localhost:5432/jobpilot"
    DB_POOL_SIZE: int = 5
    WORKER_DB_POOL_SIZE: int = 3
    SESSION_SECRET: str = "change-me"
    ADMIN_EMAILS: str = ""
    RUN_MIGRATIONS_ON_STARTUP: bool = True

    # LLM
    LLM_PROVIDER: str = "openai_compatible"
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = "https://api.groq.com/openai/v1"
    LLM_FALLBACK_BASE_URL: str = ""
    LLM_FALLBACK_API_KEY: str = ""
    LLM_FALLBACK_MODEL: str = ""
    LLM_MODEL_SMART: str = ""
    LLM_MODEL_FAST: str = ""
    LLM_DAILY_CALL_BUDGET: int = 300
    LLM_DAILY_TOKEN_BUDGET: int = 300_000
    REQUIREMENTS_LLM: bool = False
    EMBEDDINGS_PROVIDER: str = "none"
    EMBEDDINGS_API_KEY: str = ""
    EMBEDDINGS_MODEL: str = ""

    # Storage
    STORAGE_BACKEND: str = "postgres"
    STORAGE_LOCAL_DIR: str = "./data/uploads"
    S3_ENDPOINT: str = ""
    S3_BUCKET: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    MAX_UPLOAD_MB: int = 5
    USER_STORAGE_QUOTA_MB: int = 20
    TOTAL_STORAGE_QUOTA_MB: int = 200
    DB_SIZE_ALERT_MB: int = 800

    # Worker
    WORKER_MAX_SECONDS: int = 480
    WORKER_TASK_SAFETY_MARGIN_SECONDS: int = 60
    WORKER_CONCURRENCY: int = 3
    TASK_LEASE_SECONDS: int = 300
    TASK_MAX_ATTEMPTS: int = 3
    CONNECTOR_MAX_SECONDS: int = 120
    CONNECTOR_MAX_RECORDS: int = 2000
    VERIFY_JOBS_PER_RUN: int = 50
    JOB_STALE_DAYS: int = 30
    HTTP_TIMEOUT_SECONDS: int = 15
    HTTP_USER_AGENT: str = "JobPilotBot/1.0 (+http://localhost:3000/bot)"

    # GitHub dispatch
    GITHUB_DISPATCH_TOKEN: str = ""
    GITHUB_REPO: str = ""
    GITHUB_WORKFLOW_FILE: str = "sync.yml"
    GITHUB_REF: str = "main"
    DISCOVERY_DISPATCH_MIN_INTERVAL_MINUTES: int = 15
    DISCOVERY_DISPATCH_MAX_PER_DAY: int = 3

    # Alerts
    ALERT_WEBHOOK_URL: str = ""
    SYNC_STALE_ALERT_HOURS: int = 9

    # Search / crawl
    TAVILY_API_KEY: str = ""
    TAVILY_DAILY_BUDGET: int = 30
    TAVILY_MONTHLY_BUDGET: int = 900
    FIRECRAWL_API_KEY: str = ""
    FIRECRAWL_DAILY_BUDGET: int = 5

    # Optional profile sources
    GITHUB_API_TOKEN: str = ""

    # Optional sources
    REDDIT_CLIENT_ID: str = ""
    REDDIT_CLIENT_SECRET: str = ""
    X_BEARER_TOKEN: str = ""
    X_MAX_REQUESTS_PER_DAY: int = 20
    X_MAX_POSTS_PER_RUN: int = 100

    # Optional enrichment
    CONTEXT_DEV_API_KEY: str = ""
    MAILMETEOR_API_KEY: str = ""
    LEADOCEAN_API_KEY: str = ""
    APIFY_TOKEN: str = ""
    OPENENRICH_API_KEY: str = ""
    SOCIALCRAWL_API_KEY: str = ""

    # Optional email
    SMTP_URL: str = ""

    # Seed
    SEED_DEMO_USER: bool = False

    # Safety rails used by tests / local dev
    RATE_LIMIT_ENABLED: bool = True
    STATEMENT_TIMEOUT_MS: int = 15_000
    WORKER_STATEMENT_TIMEOUT_MS: int = 120_000

    @property
    def is_production(self) -> bool:
        return self.ENV.lower() == "production"

    @property
    def cors_origins(self) -> list[str]:
        raw = self.CORS_ORIGINS or self.APP_URL
        return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]

    @property
    def admin_emails(self) -> set[str]:
        return {e.strip().lower() for e in self.ADMIN_EMAILS.split(",") if e.strip()}

    @property
    def llm_enabled(self) -> bool:
        return self.LLM_PROVIDER != "none" and bool(self.LLM_API_KEY or self.LLM_PROVIDER == "anthropic")

    @property
    def api_host(self) -> str:
        return urlparse(self.NEXT_PUBLIC_API_URL).netloc or "jobpilot-api.onrender.com"

    def validate_runtime(self) -> None:
        if self.is_production and self.STORAGE_BACKEND == "local":
            raise RuntimeError("STORAGE_BACKEND=local is refused in production (ephemeral disk).")
        if self.is_production and self.SESSION_SECRET == "change-me":
            raise RuntimeError("SESSION_SECRET must be set in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
