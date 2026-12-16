## Summary
Explain what this PR changes and why.

## Type of Change
- [ ] `feat`: New feature
- [ ] `fix`: Bug fix
- [ ] `docs`: Documentation update
- [ ] `test`: Test additions or improvements
- [ ] `ci` / `chore`: Build, CI, or maintenance

## Verification Checklist
- [ ] `ruff check app tests` passes
- [ ] `mypy app` passes
- [ ] `pytest --cov=app --cov-report=term-missing` passes (>= 80% coverage)
- [ ] Multi-tenancy (`organization_id` scoping) and RBAC guards verified where applicable
