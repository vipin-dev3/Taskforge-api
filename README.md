# TeamTask SaaS API

A production-style **Multi-Tenant Team Task Management API** built with Python 3.12, FastAPI, PostgreSQL (SQLAlchemy 2.0 + Alembic), Redis, and Celery. Designed with strict layered separation (`routers -> services -> repositories`), Argon2id + JWT rotation security, organization-scoped RBAC, Redis read-through caching, auth rate limiting, and background email/reminder workers.

---

## Architecture Overview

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

For deeper architectural details on request flow, tenant isolation, and RBAC enforcement, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Tech Stack

- **API Framework**: FastAPI, Pydantic v2 (`pydantic-settings`), Uvicorn
- **Database**: PostgreSQL 16, SQLAlchemy 2.0 (`asyncpg` for API, `psycopg` for Alembic/Celery), Alembic
- **Security**: Argon2id (`pwdlib`), PyJWT access tokens, SHA-256 hashed refresh/verification/invite tokens with reuse detection
- **Cache, Rate Limiting & Queue**: Redis 7, Celery 5 + Celery Beat, MailHog (local SMTP)
- **Quality & CI**: Pytest, `pytest-asyncio`, `httpx`, Ruff, mypy (strict), pre-commit, GitHub Actions

---

## Quickstart (Docker-First)

1. **Copy environment configuration**:
   ```bash
   cp .env.example .env
   ```

2. **Start the entire stack** (`postgres`, `redis`, `mailhog`, `api`, `worker`, `beat`):
   ```bash
   make up
   # or: docker compose up -d --build
   ```

3. **Seed demo data** (creates `owner@acme.io`, `admin@acme.io`, `member@acme.io`, `viewer@acme.io`, password `DemoPassword!123`):
   ```bash
   docker compose exec api python -m app.db.seed
   ```

4. **Explore interactive docs & local mail**:
   - Swagger UI: `http://localhost:8000/docs`
   - ReDoc: `http://localhost:8000/redoc`
   - MailHog Web UI: `http://localhost:8025`

### Makefile Targets

| Target | Command | Purpose |
| :--- | :--- | :--- |
| `make up` | `docker compose up -d --build` | Build and start full Docker stack |
| `make down` | `docker compose down -v` | Stop stack and remove volumes |
| `make logs` | `docker compose logs -f api worker beat` | Tail API and Celery logs |
| `make migrate` | `alembic upgrade head` | Apply database migrations |
| `make seed` | `python -m app.db.seed` | Seed demo organization, users, projects, tasks |
| `make lint` | `ruff check app tests && mypy app` | Run linter and strict type-checker |
| `make test` | `pytest --cov=app --cov-report=term-missing` | Run tests with coverage report |

---

## API Examples (`curl`)

### 1. Register & Log In
```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@acme.io","password":"StrongPass!23","full_name":"Alice Johnson"}'

TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@acme.io","password":"StrongPass!23"}' | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

### 2. Create Organization & Invite Member
```bash
ORG_ID=$(curl -s -X POST http://localhost:8000/api/v1/orgs \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Acme Platform"}' | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

curl -X POST "http://localhost:8000/api/v1/orgs/$ORG_ID/invitations" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"email":"bob@acme.io","role":"member"}'
```

### 3. Create Project, Create Task, Filter & Transition Status
```bash
PROJECT_ID=$(curl -s -X POST "http://localhost:8000/api/v1/orgs/$ORG_ID/projects" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Core API","description":"Backend services"}' | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

TASK_ID=$(curl -s -X POST "http://localhost:8000/api/v1/orgs/$ORG_ID/projects/$PROJECT_ID/tasks" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Wire Redis cache","priority":"high"}' | python -c "import sys,json; print(json.load(sys.stdin)['id'])")

curl -X PATCH "http://localhost:8000/api/v1/orgs/$ORG_ID/tasks/$TASK_ID/status" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"status":"in_progress"}'

curl "http://localhost:8000/api/v1/orgs/$ORG_ID/projects/$PROJECT_ID/tasks?status=in_progress&search=Redis&sort_by=priority&page=1&page_size=20" \
  -H "Authorization: Bearer $TOKEN"
```

### 4. Activity Feed & Notifications
```bash
curl "http://localhost:8000/api/v1/orgs/$ORG_ID/projects/$PROJECT_ID/activity" \
  -H "Authorization: Bearer $TOKEN"

curl "http://localhost:8000/api/v1/notifications?unread_only=true" \
  -H "Authorization: Bearer $TOKEN"
```

---

## Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_NAME` | `"TeamTask SaaS API"` | OpenAPI service title |
| `ENVIRONMENT` | `"development"` | Runtime mode (`development`, `test`, `staging`, `production`) |
| `LOG_LEVEL` | `"INFO"` | Structured log verbosity |
| `API_V1_PREFIX` | `"/api/v1"` | Versioned API path prefix |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async PostgreSQL connection URI |
| `DATABASE_URL_SYNC` | `postgresql+psycopg://...` | Sync PostgreSQL URI for Alembic and Celery |
| `TEST_DATABASE_URL` | `postgresql+asyncpg://...` | Isolated test database URI |
| `REDIS_URL` | `redis://redis:6379/0` | Redis URL for cache, rate limits, readiness |
| `CELERY_BROKER_URL` | `redis://redis:6379/1` | Celery task broker |
| `CELERY_RESULT_BACKEND` | `redis://redis:6379/2` | Celery task result backend |
| `JWT_SECRET_KEY` | *(required in prod)* | HMAC signing secret for JWT access tokens |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | JWT access token TTL |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Refresh token TTL |
| `RATE_LIMIT_AUTH_REQUESTS` | `10` | Allowed requests per auth route window |
| `RATE_LIMIT_AUTH_WINDOW_SECONDS` | `60` | Auth rate-limit window duration |
| `CACHE_TTL_SECONDS` | `60` | Redis cache entry TTL |
| `SMTP_HOST` | `mailhog` | SMTP relay host |
| `SMTP_PORT` | `1025` | SMTP relay port |
| `EMAIL_FROM` | `noreply@teamtask.local` | Sender address for transactional emails |

---

## Testing & Quality

Run the test suite locally (uses isolated test DB and in-memory test doubles by default, or `TEST_DATABASE_URL` when pointing at PostgreSQL):

```bash
pip install -e ".[dev]"
ruff check app tests
mypy app
pytest --cov=app --cov-report=term-missing
```

---

## Key Design Decisions

- **Path-Scoped Multi-Tenancy**: Tenant resources live under `/api/v1/orgs/{org_id}/...`, making tenant boundaries explicit in OpenAPI and ensuring `get_current_membership` and `require_role(...)` enforce access before hitting services.
- **O(1) Versioned Redis Cache**: Rather than scanning/deleting pattern keys (`KEYS *`), each organization maintains an integer version counter (`cache:ver:org:{org_id}`). Writes atomically `INCR` the counter, immediately invalidating stale listings.
- **Refresh Token Rotation with Reuse Detection**: Refresh tokens are stored as SHA-256 hashes (`refresh_tokens`) and rotated on every `/auth/refresh`. Reusing a previously revoked refresh token automatically revokes all active sessions for that user.
- **Portability & Production Parity**: Models use SQLAlchemy `Uuid` and `JSON().with_variant(JSONB(), "postgresql")`, plus `native_enum=False` `CHECK` constraints, ensuring strict PostgreSQL constraints in production while allowing fast isolated test runs.
