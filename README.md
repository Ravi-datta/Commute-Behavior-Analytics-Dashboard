# Commute Analytics

Commute Analytics is a local-first, containerised platform for managing commute survey programmes. It provides:

- Automated intake, validation, enrichment, and storage of commute survey responses
- A FastAPI service for programmatic access to survey data and analytics
- A Streamlit dashboard for transportation demand management (TDM) teams
- Automated PDF reporting backed by WeasyPrint
- Synthetic data loaders and ETL scripts for traffic monitoring correlations

The project is designed for transportation planners who need rapid insights into commute behaviour, carbon impacts, and congestion mitigation strategies.

## Features at a Glance

- **Data Intake**: CSV upload via Streamlit or API with pydantic validation, mode normalisation, and geospatial enrichment
- **Persistence**: PostgreSQL 15 + PostGIS for storing responses, traffic observations, and analytics rollups
- **ETL**: Python-based scripts compute distances, emissions, and daily rollups using ZIP centroids and emissions factors
- **Analytics**: FastAPI endpoints expose health checks, analytics timeseries, traffic peaks, and correlation metrics
- **Dashboard**: Streamlit pages for survey upload, mode share trends, mapping, carbon impact what-if modelling, traffic monitoring, and PDF report generation
- **Reporting**: WeasyPrint templates generate client-ready PDF reports in `/data/generated`

## Quick Start

### 1. Prerequisites

- Docker and Docker Compose
- GNU Make
- Python 3.11 (for running scripts locally)

### 2. Bootstrap Environment

```bash
cp .env.example .env
make up
```

The `make up` command builds and starts the PostgreSQL, FastAPI, and Streamlit containers. PostGIS extensions are enabled via `sql/00_init.sql` on startup.

### 3. Seed with Sample Data

```bash
make seed
```

This runs `scripts/seed_database.py`, loading ZIP centroids, survey samples, and traffic monitoring data. It also triggers rollup generation.

### 4. Access the Applications

- FastAPI docs: http://localhost:8000/docs
- Streamlit dashboard: http://localhost:8501

### 5. Run the ETL Pipeline Manually

```bash
make etl FILE=./data/samples/commute_survey_sample.csv
```

The ETL script prints a JSON summary of inserted, updated, and invalid records.

### 6. Tear Down

```bash
make down
```

## Development Workflow

### Code Quality

- `make fmt` – Format code with Black
- `make lint` – Lint with Ruff
- `make type` – Type-check with Mypy
- `make test` – Run unit tests with Pytest
- `make coverage` – Generate coverage report

The default configuration focuses on local execution. For full fidelity, run commands within the `api` container to match production dependencies.

### Alembic Migrations

- `make migrate` – Apply migrations (requires `alembic.ini` configuration)
- `make migrate-rev MESSAGE="Add survey indices"` – Create a new revision

### Troubleshooting

| Issue | Resolution |
|-------|------------|
| PostGIS extension missing | Ensure `sql/00_init.sql` ran; rerun container start or apply manually inside the DB |
| Migrations failing | Check DATABASE_URL in `.env`; verify Alembic configuration under `app/db/alembic` |
| Streamlit showing fallback data | Ensure FastAPI is up and ETL processed survey data |
| Report generation missing assets | Confirm WeasyPrint dependencies are installed in the API container |

### Extending Survey Intake (Qualtrics / Google Forms)

A stub for external survey ingestion will live in `app/services/etl.py`. Configure API credentials via environment variables (e.g., `QUALTRICS_API_TOKEN`, `GOOGLE_FORMS_CREDENTIALS_PATH`) and extend the ETL pipeline to fetch and normalise responses before persistence.

## Repository Structure

```text
commute-analytics/
├─ app/                # FastAPI application modules
├─ data/               # Sample datasets and generated outputs
├─ infra/              # Dockerfiles for API, Streamlit, and worker services
├─ scripts/            # CLI utilities for ETL, seeding, and synthetic data
├─ sql/                # Postgres/PostGIS initialization SQL
├─ web/                # Streamlit dashboard
└─ .github/workflows/  # Continuous integration configuration
```

## Continuous Integration

GitHub Actions workflow `.github/workflows/ci.yml` runs on pushes and pull requests:

1. Install Python 3.11
2. Cache pip dependencies
3. Install requirements for API and Streamlit
4. Run `make fmt`, `make lint`, `make type`, and `make test`

Ensure test data and configuration stay lightweight to keep CI responsive.

## License

Distributed under the MIT License. See `LICENSE` for details.
