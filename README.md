# TaskForge API

[![CI](https://github.com/vipin-dev3/Taskforge-api/actions/workflows/ci.yml/badge.svg)](https://github.com/vipin-dev3/Taskforge-api/actions/workflows/ci.yml)
[![Python 3.12 | 3.13](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Release v0.1.0](https://img.shields.io/badge/release-v0.1.0-orange.svg)](CHANGELOG.md)

**A production-style, multi-tenant Team Task Management SaaS backend API** built with FastAPI, PostgreSQL (SQLAlchemy 2.0 + Alembic), Redis, and Celery.

---

## 1. What Does It Do?

Most task tracker tutorials ignore the hardest parts of real SaaS backends: **strict tenant data isolation**, **role-based access control**, **token rotation security**, **cache invalidation**, and **reliable asynchronous background jobs**. **TaskForge API** solves this with a clean, layered architecture (`routers -> services -> repositories`) you can deploy locally with a single Docker Compose command or adapt as a backend foundation.

### Core Features

- **Accounts & Security**: Argon2id password hashing, short-lived JWT access tokens, SHA-256 hashed refresh tokens with rotation & reuse detection, email verification, and password reset.
- **Multi-Tenancy & RBAC**: Organization workspaces, email invitations, and 4 hierarchical roles (`Owner > Admin > Member > Viewer`) enforced via reusable `require_role(...)` FastAPI dependencies.
- **Projects, Tasks & Comments**: Project archiving/restoring, soft deletes, validated task workflow (`todo -> in_progress -> review -> done`), filtering, sorting, pagination, full-text substring search, and task comments.
- **Activity Feed & Notifications**: Immutable per-project/org audit feed, in-app notifications with read/mark-all-read endpoints, and scheduled 24-hour due-date reminders via Celery Beat + MailHog.
- **Resilience & Observability**: Redis fixed-window rate limiting on `/auth/*`, O(1) organization-versioned Redis caching, `structlog` JSON logging with `X-Request-ID`, and PostgreSQL + Redis `/health` and `/ready` probes.

### Live API Demo (Captured From Real Execution)

The sample below was generated directly from live ASGI execution using [`docs/generate_demo.py`](docs/generate_demo.py) (full 8-step transcript in [`docs/demo_output.md`](docs/demo_output.md)):

```http
POST /api/v1/orgs/ba7d64bc-b209-4c3b-8904-a185763e156d/projects/4a8c3b36-844c-486d-8973-c5235a04d472/tasks HTTP/1.1
Content-Type: application/json

{
  "title": "Configure Redis caching",
  "priority": "high"
}

HTTP/1.1 201
Content-Type: application/json

{
  "id": "0b8cfa7f-c35f-47d6-a961-405e5f4a5120",
  "organization_id": "ba7d64bc-b209-4c3b-8904-a185763e156d",
  "project_id": "4a8c3b36-844c-486d-8973-c5235a04d472",
  "title": "Configure Redis caching",
  "description": null,
  "status": "todo",
  "priority": "high",
  "due_date": null,
  "assignee_id": null,
  "created_by": "ec666a13-92a0-4b57-ba07-3b77576ec232",
  "created_at": "2026-12-16T14:52:32",
  "updated_at": "2026-12-16T14:52:32"
}
```

---

## 2. How Does It Work?

```mermaid
flowchart LR
    Client["Client / Swagger UI"] --> Middleware["Request-ID & Structured Logging"]
    Middleware --> RateLimit["Redis Auth Rate Limiter"]
    RateLimit --> Router["FastAPI v1 Routers & RBAC Guards"]
    Router --> Service["Service Layer (Business Rules)"]
    Service --> Repo["Repositories (Org-Scoped SQLAlchemy 2.0)"]
    Service --> Cache["Redis Versioned Cache"]
    Service --> Broker["Celery Broker (Redis)"]
    Repo --> Postgres["PostgreSQL 16"]
    Broker --> Worker["Celery Worker & Beat Scheduler"]
    Worker --> Postgres
    Worker --> MailHog["SMTP / MailHog"]
```

Every HTTP request receives a correlation `X-Request-ID`, passes Redis rate limits (for `/auth/*`), resolves JWT identity and `Membership` role (`require_role`), and delegates to a framework-agnostic service layer. Services coordinate atomic PostgreSQL writes, O(1) cache version bumps (`INCR cache:ver:org:{org_id}`), audit logs, in-app notifications, and Celery background emails. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full design breakdown.

### Annotated Repository Structure

```text
Taskforge-api/
├── app/
│   ├── api/
│   │   ├── deps.py              # DI wiring: JWT auth, get_current_membership, require_role, rate limits
│   │   └── v1/                  # Versioned HTTP routers (auth, orgs, projects, tasks, activity, notifications, health)
│   ├── core/                    # Config (pydantic-settings), security, Redis cache, rate limiter, structlog, errors
│   ├── db/                      # SQLAlchemy 2.0 DeclarativeBase mixins, async/sync sessions, idempotent seed.py
│   ├── models/                  # Typed ORM entities and workflow/RBAC enums
│   ├── repositories/            # Organization-scoped SQLAlchemy data access layer
│   ├── schemas/                 # Pydantic v2 request/response envelopes and pagination schemas
│   ├── services/                # Pure business logic, transactions, email dispatch, and cache invalidation
│   └── workers/                 # Celery app, Beat schedule, SMTP retry tasks, due-date reminder job
├── alembic/                     # Database migrations (0001_initial_schema.py)
├── docs/
│   ├── ARCHITECTURE.md          # Request flow, multi-tenancy isolation, and RBAC specification
│   ├── generate_demo.py         # Reproducible script producing real API request/response transcripts
│   └── demo_output.md           # Captured live ASGI output from docs/generate_demo.py
├── tests/
│   ├── unit/                    # Service, security, cache, rate-limit, and Celery task unit tests
│   └── integration/             # End-to-end HTTPX ASGI tests for auth, RBAC, tenant isolation, workflows
├── .github/workflows/           # CI matrix (lint, mypy, pip-audit, Postgres/Redis tests) & tag release workflow
├── docker-compose.yml           # Full local stack: postgres, redis, mailhog, api, worker, beat
├── Dockerfile                   # Multi-stage slim Python 3.12 runtime image
└── pyproject.toml               # Package metadata, Ruff, strict mypy, pytest, and coverage config
```

---

## 3. How Do I Run It?

### Option A: Quick Start with Docker (< 60 seconds)

```bash
git clone https://github.com/vipin-dev3/Taskforge-api.git
cd Taskforge-api
cp .env.example .env
docker compose up -d --build
```

Seed demo data (`owner@acme.io`, `admin@acme.io`, `member@acme.io`, `viewer@acme.io` — password `DemoPassword!123`):

```bash
docker compose exec api python -m app.db.seed
```

- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`
- **MailHog Inbox**: `http://localhost:8025`

### Option B: Install & Run From Source

Requires **Python 3.12+**, **PostgreSQL 16**, and **Redis 7** (or use SQLite/in-memory doubles for tests):

```bash
git clone https://github.com/vipin-dev3/Taskforge-api.git
cd Taskforge-api
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

cp .env.example .env
# Update DATABASE_URL, DATABASE_URL_SYNC, and REDIS_URL in .env for your local instances
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload
```

In a separate terminal, start the Celery worker and Beat scheduler:

```bash
celery -A app.workers.celery_app.celery_app worker --loglevel=info
celery -A app.workers.celery_app.celery_app beat --loglevel=info
```

### Makefile Commands

| Target | Command | Purpose |
| :--- | :--- | :--- |
| `make up` | `docker compose up -d --build` | Build and start full Docker stack |
| `make down` | `docker compose down -v` | Stop containers and remove volumes |
| `make logs` | `docker compose logs -f api worker beat` | Tail API and Celery logs |
| `make migrate` | `alembic upgrade head` | Apply Alembic database migrations |
| `make seed` | `python -m app.db.seed` | Seed demo organization, users, projects, and tasks |
| `make lint` | `ruff check app tests && mypy app` | Run Ruff linter and strict mypy type-checker |
| `make test` | `pytest --cov=app --cov-report=term-missing` | Run full test suite with coverage report |

### API Sample Usage (`curl`)

```bash
# 1. Register & log in
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@acme.io","password":"StrongPassword!123","full_name":"Alice Johnson"}'

TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@acme.io","password":"StrongPassword!123"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 2. Create an organization and project
ORG_ID=$(curl -s -X POST http://localhost:8000/api/v1/orgs \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Acme Engineering"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

PROJECT_ID=$(curl -s -X POST "http://localhost:8000/api/v1/orgs/$ORG_ID/projects" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Core API Platform"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

# 3. Create, transition, and filter tasks
TASK_ID=$(curl -s -X POST "http://localhost:8000/api/v1/orgs/$ORG_ID/projects/$PROJECT_ID/tasks" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"title":"Configure Redis caching","priority":"high"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

curl -X PATCH "http://localhost:8000/api/v1/orgs/$ORG_ID/tasks/$TASK_ID/status" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"status":"in_progress"}'

curl "http://localhost:8000/api/v1/orgs/$ORG_ID/projects/$PROJECT_ID/tasks?status=in_progress&search=Redis&page=1&page_size=20" \
  -H "Authorization: Bearer $TOKEN"
```

### Environment Variables

All configuration is typed via `pydantic-settings` in [`app/core/config.py`](app/core/config.py) and documented in [`.env.example`](.env.example):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_NAME` | `"TaskForge API"` | OpenAPI service title |
| `APP_VERSION` | `"0.1.0"` | API semantic version |
| `ENVIRONMENT` | `"development"` | Runtime mode (`development`, `test`, `staging`, `production`) |
| `DEBUG` | `false` | Enables verbose debug mode |
| `LOG_LEVEL` | `"INFO"` | Structured log level |
| `API_V1_PREFIX` | `"/api/v1"` | Versioned API prefix |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Allowed CORS origins |
| `APP_BASE_URL` | `"http://localhost:8000"` | Base URL used inside verification emails |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async PostgreSQL URI for FastAPI |
| `DATABASE_URL_SYNC` | `postgresql+psycopg://...` | Sync PostgreSQL URI for Alembic & Celery |
| `TEST_DATABASE_URL` | `postgresql+asyncpg://...` | Separate test database URI |
| `REDIS_URL` | `redis://redis:6379/0` | Redis URI for caching, rate limiting, and readiness |
| `CELERY_BROKER_URL` | `redis://redis:6379/1` | Celery task broker |
| `CELERY_RESULT_BACKEND` | `redis://redis:6379/2` | Celery task result backend |
| `JWT_SECRET_KEY` | *(required in prod)* | Secret key for signing JWT access tokens (min 32 bytes) |
| `JWT_ALGORITHM` | `"HS256"` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | JWT access token TTL |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Opaque refresh token TTL |
| `EMAIL_VERIFICATION_EXPIRE_HOURS` | `24` | Verification token TTL |
| `PASSWORD_RESET_EXPIRE_MINUTES` | `30` | Password reset token TTL |
| `INVITATION_EXPIRE_DAYS` | `7` | Organization invitation TTL |
| `RATE_LIMIT_AUTH_REQUESTS` | `10` | Max auth requests per window per client IP |
| `RATE_LIMIT_AUTH_WINDOW_SECONDS` | `60` | Rate-limit window length in seconds |
| `CACHE_TTL_SECONDS` | `60` | Redis read-through cache TTL |
| `SMTP_HOST` | `mailhog` | SMTP host (`mailhog` in Docker) |
| `SMTP_PORT` | `1025` | SMTP port |
| `SMTP_USER` / `SMTP_PASSWORD` | `""` | Optional SMTP authentication credentials |
| `SMTP_USE_TLS` | `false` | Enable STARTTLS for production relays |
| `EMAIL_FROM` | `noreply@taskforge.local` | Sender address for transactional emails |

---

## 4. What Did I Build It With?

| Dependency | Tested Version | Why It Was Chosen |
| :--- | :--- | :--- |
| `fastapi` | `0.168.1` | Async-first Python web framework with automatic OpenAPI docs and DI |
| `pydantic` / `pydantic-settings` | `2.14.4` / `2.16.4` | Fast v2 schema validation and typed environment configuration |
| `sqlalchemy` | `2.1.10` | Modern typed ORM supporting both async FastAPI and sync Celery sessions |
| `asyncpg` / `psycopg` | `0.32.0` / `3.3.10` | High-throughput async Postgres driver for API and sync Postgres for workers/Alembic |
| `alembic` | `1.20.1` | Versioned, reversible SQL schema migrations |
| `redis` | `5.3.1` | Low-latency atomic counters for rate limiting, O(1) cache versioning, and Celery broker |
| `celery` | `5.7.0` | Distributed background email queue with exponential backoff retries and Beat scheduling |
| `pwdlib[argon2]` | `0.4.2` | Memory-hard Argon2id password hashing resistant to GPU cracking |
| `pyjwt` | `2.15.1` | Actively maintained, lightweight JWT encoding/decoding |
| `structlog` | `25.5.0` | Structured JSON logs with automatic `request_id` context binding |
| `pytest` / `httpx` | `9.2.0` / `0.29.0` | Async ASGI integration testing and coverage reporting (`87.68%` total coverage) |
| `ruff` / `mypy` | `0.17.7` / `1.20.2` | Fast linting/formatting and strict static type checking |

---

## Testing & Verification

```bash
ruff check app tests
mypy app
pytest --cov=app --cov-report=term-missing
python docs/generate_demo.py   # Regenerates docs/demo_output.md from live ASGI calls
```

- **Current verified suite**: 36 unit & integration tests passing with **87.68%** statement coverage (enforced `>= 80%` in `pyproject.toml`).

---

## Roadmap

- [ ] Cursor-based keyset pagination for very large task boards
- [ ] Webhook subscriptions for `task.status_changed` and `project.archived` events
- [ ] Optional OpenTelemetry OTLP trace exporter for API + Celery workers

---

## Contributing & License

- Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
- Released under the [MIT License](LICENSE).
