# Convenience targets. Python commands use whatever python/pip is on PATH (activate a venv first).
.PHONY: setup assets dev seed test lint typecheck e2e openapi diagrams up down

setup:            ## Install backend and frontend dependencies
	cd backend && pip install -r requirements-dev.txt
	cd frontend && npm ci

assets:           ## Build CSS/JS into frontend/dist
	cd frontend && npm run build

dev: assets       ## Migrate and run the dev server on :8000
	cd backend && python manage.py migrate && DJANGO_DEBUG=1 python manage.py runserver

seed:             ## Replace all data with the demo salon
	cd backend && DJANGO_DEBUG=1 python manage.py seed_demo --reset

test:             ## Backend and frontend tests
	cd backend && pytest
	cd frontend && npm test

lint:             ## Linters and formatters (check only)
	cd backend && ruff check . && ruff format --check .
	cd frontend && npm run lint && npm run format:check

typecheck:        ## mypy + tsc
	cd backend && mypy .
	cd frontend && npm run typecheck

e2e:              ## Playwright journeys against a running, seeded server on :8000
	cd e2e && npx playwright test --project=desktop --project=mobile

openapi:          ## Regenerate docs/openapi.yaml from the code
	cd backend && DJANGO_SETTINGS_MODULE=config.test_settings python manage.py spectacular --validate --fail-on-warn --file ../docs/openapi.yaml

up:               ## Start the Docker stack on :8080
	docker compose up --build

down:
	docker compose down
