.PHONY: up down logs build fmt lint type test test-api coverage seed etl migrate migrate-rev cleanup

PYTHON?=python
POETRY?=poetry

.DEFAULT_GOAL := help

help:
	@echo "Available targets:"
	@echo "  up           Start the full docker-compose stack"
	@echo "  down         Stop the running containers"
	@echo "  logs         Tail docker-compose logs"
	@echo "  build        Build application containers"
	@echo "  fmt          Run code formatters (black)"
	@echo "  lint         Run linting (ruff)"
	@echo "  type         Run type checking (mypy)"
	@echo "  test         Run pytest suite"
	@echo "  test-api     Run API tests only"
	@echo "  coverage     Run tests with coverage report"
	@echo "  seed         Seed the database with sample data"
	@echo "  etl          Run one-off ETL on a CSV (FILE=...)"
	@echo "  migrate      Run Alembic migrations"
	@echo "  migrate-rev  Create a new Alembic revision"
	@echo "  cleanup      Remove __pycache__ and temporary files"

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f

build:
	docker compose build

fmt:
	$(PYTHON) -m black app scripts

lint:
	$(PYTHON) -m ruff app scripts web

type:
	$(PYTHON) -m mypy app scripts

test:
	$(PYTHON) -m pytest -m "not integration" --maxfail=1

test-api:
	$(PYTHON) -m pytest app/tests/test_api.py

coverage:
	$(PYTHON) -m pytest --cov=app --cov=scripts --cov-report=term-missing

seed:
	$(PYTHON) scripts/seed_database.py

etl:
ifndef FILE
	$(error FILE is required, e.g. make etl FILE=./data/samples/commute_survey_sample.csv)
endif
	$(PYTHON) scripts/run_etl_once.py $(FILE)

migrate:
	alembic upgrade head

migrate-rev:
ifndef MESSAGE
	$(error MESSAGE is required to create a new migration revision)
endif
	alembic revision --autogenerate -m "$(MESSAGE)"

cleanup:
	find . -type d -name "__pycache__" -prune -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
