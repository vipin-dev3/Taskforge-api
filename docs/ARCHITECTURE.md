# System Architecture — TaskForge API

## 1. Request Lifecycle

Every HTTP request flows through a deterministic, strictly layered pipeline:

1. **Correlation & Logging Middleware (`app/main.py`)**:
   - Extracts or generates `X-Request-ID`, binds it to `contextvars` (`request_id_ctx` and `structlog.contextvars`), measures execution duration, and emits a structured JSON log (`http_request_completed`).
2. **Rate Limiting (`app/core/rate_limit.py`)**:
   - Auth endpoints (`/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/forgot-password`, `/auth/reset-password`) enforce a Redis fixed-window quota per `(endpoint, client_ip)` and respond with `429 Too Many Requests` + `Retry-After`.
3. **Authentication & RBAC Dependencies (`app/api/deps.py`)**:
   - `get_current_user` validates the `Authorization: Bearer <jwt>` signature, expiry, and `is_active` user state.
   - `get_current_membership` verifies the target organization exists and that the authenticated user holds a `Membership` in it.
   - `require_role(min_role)` compares `ROLE_HIERARCHY[membership.role] >= ROLE_HIERARCHY[min_role]`.
4. **Routers (`app/api/v1/`)**:
   - Handle HTTP parsing, OpenAPI schemas, and status codes; contain zero business logic or SQL queries.
5. **Services (`app/services/`)**:
   - Own domain invariants (task status transitions, cross-tenant assignee validation, last-owner protection), transaction commits, cache invalidation, audit log writes, and background job dispatch.
6. **Repositories (`app/repositories/`)**:
   - Execute typed SQLAlchemy 2.0 queries scoped by `organization_id` and `deleted_at IS NULL`.
7. **Centralized Exception Handling (`app/core/exceptions.py`)**:
   - Converts `AppError` subclasses and Pydantic `RequestValidationError` into a consistent envelope:
     ```json
     {
       "error": {
         "code": "insufficient_permissions",
         "message": "Requires at least 'admin' role",
         "details": null,
         "request_id": "..."
       }
     }
     ```

---

## 2. Multi-Tenancy Strategy

- **Shared Database, Shared Schema**: All tenant-owned entities (`memberships`, `invitations`, `projects`, `tasks`, `comments`, `activity_logs`, `notifications`) carry a non-nullable `organization_id` foreign key and composite indexes leading with `organization_id`.
- **Mandatory Tenant Scoping**: Repository lookup and listing methods accept `org_id: uuid.UUID` explicitly as their first parameter and filter every query with `Model.organization_id == org_id`.
- **Cross-Tenant Guards**:
  - Calling `/orgs/{org_a}/...` as a non-member returns `403 Forbidden`.
  - Calling `/orgs/{org_b}/projects/{proj_from_org_a}` returns `404 Not Found` because queries require both `id` and `organization_id` to match.
  - Assigning a task validates that `assignee_id` holds an active `Membership` in the same `organization_id`.

---

## 3. RBAC Model

| Role | Scope & Permissions |
| :--- | :--- |
| **Owner** | Full control; can promote/demote other Owners, remove Owners, update org, manage projects/tasks/members. Protected against leaving or demoting if sole Owner. |
| **Admin** | Manage organization settings, invite/remove Members & Viewers, update non-Owner roles, CRUD/archive/restore/delete Projects, delete any task or comment. |
| **Member** | Create and update Tasks, transition task workflow (`todo -> in_progress -> review -> done`), add comments, delete own comments. |
| **Viewer** | Read-only access to organization details, members, projects, tasks, comments, and activity feed. |

---

## 4. Background Jobs, Caching & Resilience

- **Celery Workers & Beat (`app/workers/`)**:
  - Transactional emails (verification, password reset, org invitations, task assignments) are dispatched via `CeleryEmailDispatcher` after database commits succeed.
  - Tasks inherit from `LoggedRetryTask` with exponential backoff (`retry_backoff=True`, `max_retries=5`) and structured permanent-failure logging.
  - Celery Beat schedules `send_due_date_reminders_task` every 15 minutes to notify assignees of tasks due within 24 hours, stamping `reminder_sent_at` to guarantee idempotency.
- **Fail-Open Cache**: `CacheService` catches Redis transport errors on read/invalidation and falls back to PostgreSQL so a cache outage never blocks reads.
