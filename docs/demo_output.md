# TaskForge API — Reproducible Demo Transcript

Generated directly from live ASGI execution via `python docs/generate_demo.py`.

### 1. Health Check

```http
GET /api/v1/health HTTP/1.1

HTTP/1.1 200
Content-Type: application/json

{
  "status": "ok",
  "service": "TaskForge API",
  "version": "0.1.0",
  "environment": "development"
}
```

### 2. Register Account

```http
POST /api/v1/auth/register HTTP/1.1
Content-Type: application/json

{
  "email": "alice@acme.io",
  "password": "<redacted>",
  "full_name": "Alice Johnson"
}

HTTP/1.1 201
Content-Type: application/json

{
  "user": {
    "id": "ec666a13-92a0-4b57-ba07-3b77576ec232",
    "email": "alice@acme.io",
    "full_name": "Alice Johnson",
    "is_active": true,
    "is_verified": false,
    "created_at": "2026-12-16T14:52:32"
  },
  "message": "Account created. Please verify your email address."
}
```

### 3. Log In (JWT + Refresh Token)

```http
POST /api/v1/auth/login HTTP/1.1
Content-Type: application/json

{
  "email": "alice@acme.io",
  "password": "<redacted>"
}

HTTP/1.1 200
Content-Type: application/json

{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5...<jwt>",
  "refresh_token": "uogOm0ET3e2p...<opaque>",
  "token_type": "bearer",
  "expires_in": 900
}
```

### 4. Create Multi-Tenant Organization

```http
POST /api/v1/orgs HTTP/1.1
Content-Type: application/json

{
  "name": "Acme Engineering"
}

HTTP/1.1 201
Content-Type: application/json

{
  "id": "ba7d64bc-b209-4c3b-8904-a185763e156d",
  "name": "Acme Engineering",
  "slug": "acme-engineering",
  "created_by": "ec666a13-92a0-4b57-ba07-3b77576ec232",
  "created_at": "2026-12-16T14:52:32",
  "role": "owner"
}
```

### 5. Create Organization Project

```http
POST /api/v1/orgs/ba7d64bc-b209-4c3b-8904-a185763e156d/projects HTTP/1.1
Content-Type: application/json

{
  "name": "Core API Platform",
  "description": "FastAPI + PostgreSQL core."
}

HTTP/1.1 201
Content-Type: application/json

{
  "id": "4a8c3b36-844c-486d-8973-c5235a04d472",
  "organization_id": "ba7d64bc-b209-4c3b-8904-a185763e156d",
  "name": "Core API Platform",
  "description": "FastAPI + PostgreSQL core.",
  "is_archived": false,
  "archived_at": null,
  "created_by": "ec666a13-92a0-4b57-ba07-3b77576ec232",
  "created_at": "2026-12-16T14:52:32",
  "updated_at": "2026-12-16T14:52:32"
}
```

### 6. Create Task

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

### 7. Transition Task Status

```http
PATCH /api/v1/orgs/ba7d64bc-b209-4c3b-8904-a185763e156d/tasks/0b8cfa7f-c35f-47d6-a961-405e5f4a5120/status HTTP/1.1
Content-Type: application/json

{
  "status": "in_progress"
}

HTTP/1.1 200
Content-Type: application/json

{
  "id": "0b8cfa7f-c35f-47d6-a961-405e5f4a5120",
  "organization_id": "ba7d64bc-b209-4c3b-8904-a185763e156d",
  "project_id": "4a8c3b36-844c-486d-8973-c5235a04d472",
  "title": "Configure Redis caching",
  "description": null,
  "status": "in_progress",
  "priority": "high",
  "due_date": null,
  "assignee_id": null,
  "created_by": "ec666a13-92a0-4b57-ba07-3b77576ec232",
  "created_at": "2026-12-16T14:52:32",
  "updated_at": "2026-12-16T14:52:32"
}
```

### 8. Query Project Activity Feed

```http
GET /api/v1/orgs/ba7d64bc-b209-4c3b-8904-a185763e156d/projects/4a8c3b36-844c-486d-8973-c5235a04d472/activity HTTP/1.1

HTTP/1.1 200
Content-Type: application/json

{
  "items": [
    {
      "id": "fa6b02c5-b0f4-459a-910f-89bae4e35c76",
      "organization_id": "ba7d64bc-b209-4c3b-8904-a185763e156d",
      "project_id": "4a8c3b36-844c-486d-8973-c5235a04d472",
      "task_id": "0b8cfa7f-c35f-47d6-a961-405e5f4a5120",
      "actor_id": "ec666a13-92a0-4b57-ba07-3b77576ec232",
      "action": "task.status_changed",
      "details": {
        "from": "todo",
        "to": "in_progress",
        "title": "Configure Redis caching"
      },
      "created_at": "2026-12-16T14:52:32"
    },
    {
      "id": "d7ee2b55-e497-44d3-9569-7c9129783747",
      "organization_id": "ba7d64bc-b209-4c3b-8904-a185763e156d",
      "project_id": "4a8c3b36-844c-486d-8973-c5235a04d472",
      "task_id": "0b8cfa7f-c35f-47d6-a961-405e5f4a5120",
      "actor_id": "ec666a13-92a0-4b57-ba07-3b77576ec232",
      "action": "task.created",
      "details": {
        "title": "Configure Redis caching",
        "priority": "high"
      },
      "created_at": "2026-12-16T14:52:32"
    },
    {
      "id": "cb25f0ac-2937-4735-9459-1c3cb26a37c1",
      "organization_id": "ba7d64bc-b209-4c3b-8904-a185763e156d",
      "project_id": "4a8c3b36-844c-486d-8973-c5235a04d472",
      "task_id": null,
      "actor_id": "ec666a13-92a0-4b57-ba07-3b77576ec232",
      "action": "project.created",
      "details": {
        "name": "Core API Platform"
      },
      "created_at": "2026-12-16T14:52:32"
    }
  ],
  "total": 3,
  "page": 1,
  "page_size": 20,
  "pages": 1
}
```
