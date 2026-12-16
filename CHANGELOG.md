# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-16

### Added
- Multi-tenant PostgreSQL schema with Alembic initial migration (`0001_initial_schema`) across users, tokens, organizations, memberships, invitations, projects, tasks, comments, activity logs, and notifications.
- Accounts & authentication (`/api/v1/auth`): Argon2id password hashing, JWT access tokens, SHA-256 refresh token rotation with reuse detection, email verification, and password reset.
- Multi-tenant organizations & RBAC (`/api/v1/orgs`): organization CRUD, email invitations, role management (`Owner > Admin > Member > Viewer`) via `require_role(...)`, and last-owner protection.
- Projects, tasks & comments: project archive/restore, soft deletes, validated task workflow (`todo -> in_progress -> review -> done`), filtering, sorting, pagination, search, and comments.
- Celery + Redis + MailHog background jobs: transactional emails, exponential backoff retries with failure logging, and scheduled 24-hour due-date reminder task.
- Activity feed (`/api/v1/orgs/{org_id}/activity`) and in-app notifications (`/api/v1/notifications`).
- Redis O(1) versioned read-through cache, Redis fixed-window auth rate limiting (`429` + `Retry-After`), `structlog` JSON request logging with `X-Request-ID`, and `/health` + `/ready` probes.
- Idempotent demo seed script (`app/db/seed.py`), reproducible demo generator (`docs/generate_demo.py`), multi-stage Dockerfile, Docker Compose stack, and GitHub Actions CI/release workflows.
