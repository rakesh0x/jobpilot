FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

# System deps: weasyprint (cairo/pango), libpq for asyncpg builds.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential libpq-dev libffi-dev \
       libpango-1.0-0 libpangoft2-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 shared-mime-info \
       curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install uv==0.5.11

COPY pyproject.toml ./
COPY app ./app
RUN uv pip install --system --no-cache ".[pdf]"

COPY alembic.ini ./
COPY alembic ./alembic
COPY seed ./seed

EXPOSE 8000

# Render sets PORT. Migrations run in the app lifespan under an advisory lock.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
