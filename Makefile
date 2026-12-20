.PHONY: install dev api worker seed migrate revision test lint web-build web-dev

install:
	cd api && uv sync --extra dev
	cd web && npm install

dev: api

api:
	cd api && uv run uvicorn app.main:app --reload --port 8000

worker:
	cd api && uv run python -m app.worker --once --trigger local

seed:
	cd api && uv run python -m app.seed

migrate:
	cd api && uv run alembic upgrade head

revision:
	cd api && uv run alembic revision --autogenerate -m "$(m)"

test:
	cd api && uv run pytest

lint:
	cd api && uv run ruff check app tests

web-dev:
	cd web && npm run dev

web-build:
	cd web && npm run build

up:
	docker compose up -d postgres
