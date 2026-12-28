## What and why

<!-- What does this change, and what problem does it solve? Link issues with "Closes #123". -->

## How was it tested?

- [ ] `cd backend && ruff check . && ruff format --check . && mypy . && pytest`
- [ ] `cd frontend && npm run lint && npm run typecheck && npm test && npm run build`
- [ ] Playwright journeys (`cd e2e && npx playwright test`) if the UI changed
- [ ] `docs/openapi.yaml` regenerated if the API changed (`make openapi`)

## Checklist

- [ ] Conventional Commit title (`feat:`, `fix:`, `docs:` …)
- [ ] CHANGELOG.md updated under "Unreleased" for user-facing changes
- [ ] New migration included if models changed
