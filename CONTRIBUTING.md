# Contributing to Chairtime

Thanks for helping. This guide covers setup, the workflow and what CI checks.

## Ground rules

- Be kind; the [Code of Conduct](CODE_OF_CONDUCT.md) applies everywhere.
- Open an issue before large changes so we can agree on the approach.
- Security problems go through [SECURITY.md](SECURITY.md), not public issues.

## Setup

Python 3.13, Node 22 and PostgreSQL 16 (or Docker). See the
[README quick start](README.md#quick-start), then:

```bash
make setup       # backend + frontend dependencies
make assets      # build CSS/JS
make seed        # demo data
make dev         # http://127.0.0.1:8000
```

Tests need a PostgreSQL role that can create databases (pytest-django creates `test_chairtime`).

## Where things go

- Business rules: `backend/salon/services/` (never in views or templates). Add unit tests for
  pure logic and integration tests against PostgreSQL for anything touching the database.
- HTTP: `salon/web/` (htmx views) and `salon/api/` (DRF). Keep them thin.
- Templates: pages in `salon/templates/salon/…`, swappable fragments in `partials/` or files
  starting with `_`.
- Browser code: `frontend/src/`, one small module per behaviour, with a Vitest test.
- Schema changes: a migration in the same commit; database-level constraints for invariants.

## Before you push

```bash
make lint typecheck test
cd e2e && npx playwright test --project=desktop --project=mobile   # if you touched the UI
make openapi                                                        # if you touched the API
```

CI runs the same checks plus the Docker build ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## Commits and pull requests

- [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `feat:`, `fix:`,
  `docs:`, `test:`, `refactor:`, `build:`, `ci:`, `chore:`; optional scope (`feat(web): …`).
  Explain *why* in the body.
- One logical change per pull request; fill in the template.
- Add a line under **Unreleased** in [CHANGELOG.md](CHANGELOG.md) for user-visible changes.
- Record significant design decisions as an ADR in [docs/adr/](docs/adr/README.md).

## Style

- Python: ruff (lint + format, line length 100), type hints on all functions (mypy).
- TypeScript: strict tsc, typescript-eslint strict-type-checked, Prettier (width 100).
- Copy in the UI: plain, short, salon language ("chair", "client", "due back"), British spelling.
