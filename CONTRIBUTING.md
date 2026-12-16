# Contributing to TaskForge API

Thank you for helping improve **TaskForge API**!

## Development Setup

1. Clone the repository and create a Python 3.12+ virtual environment:
   ```bash
   git clone https://github.com/vipin-dev3/Taskforge-api.git
   cd Taskforge-api
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .\.venv\Scripts\activate
   pip install -e ".[dev]"
   ```
2. Install pre-commit hooks:
   ```bash
   pre-commit install
   ```

## Quality Gates

Before opening a pull request, ensure all checks pass locally:

```bash
ruff check app tests
mypy app
pytest --cov=app --cov-report=term-missing
```

## Coding & Commit Conventions

- Follow strict layering: `app/api` (HTTP/DI) -> `app/services` (business rules) -> `app/repositories` (DB queries).
- Keep all repository queries scoped by `organization_id` for tenant-owned tables.
- Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `test:`, `ci:`, `chore:`, `build:`).
- Update [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]` for user-visible changes.
