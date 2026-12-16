.PHONY: up down build logs test lint format typecheck migrate seed

up:
	docker compose up -d --build

down:
	docker compose down -v

build:
	docker compose build

logs:
	docker compose logs -f api worker beat

test:
	pytest --cov=app --cov-report=term-missing

lint:
	ruff check app tests
	mypy app

format:
	ruff format app tests
	ruff check --fix app tests

typecheck:
	mypy app

migrate:
	alembic upgrade head

seed:
	python -m app.db.seed
