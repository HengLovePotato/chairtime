<div align="center">

<img src="frontend/public/favicon.svg" width="72" height="72" alt="Chairtime logo: a pair of scissors">

# Chairtime

**Appointment booking for salons and barbershops that can't double-book a chair, shares "anyone" bookings fairly and tells reception who is due back.**

[![CI](https://github.com/HengLovePotato/chairtime/actions/workflows/ci.yml/badge.svg)](https://github.com/HengLovePotato/chairtime/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-7b4aa6.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776ab.svg)
![Django 6.1](https://img.shields.io/badge/django-6.1-0c4b33.svg)
![htmx 2](https://img.shields.io/badge/htmx-2-3d72d7.svg)
![PostgreSQL 16](https://img.shields.io/badge/postgresql-16-336791.svg)

</div>

![Day sheet with stylist columns, appointments coloured by status and day statistics](docs/screenshots/day-sheet.png)

## Why

A small salon runs on a paper book or a shared calendar. Both let two people promise the same
chair at 11:00, neither knows that a colour takes 90 minutes plus 15 to clean up, and nobody
notices that a regular hasn't been back in eight weeks. Chairtime is the booking book a front
desk actually needs:

- **Availability that is right by construction.** Free times come from each stylist's weekly
  rota (split shifts, time off), the service's duration (with per-stylist overrides) and its
  clean-up buffer, on the salon's own time grid and time zone, DST included.
- **No double-booking, even under load.** Each booking locks the stylist's row and re-checks;
  a PostgreSQL exclusion constraint on `(staff, tstzrange(start, end + buffer))` is the last
  line of defence. The test suite fires 8 simultaneous bookings at one slot and expects exactly
  one winner.
- **Fair "anyone".** When the client doesn't mind who, the slot goes to the least-booked free
  stylist that day.
- **A real appointment lifecycle.** Booked → confirmed → checked in → in service → completed,
  or cancelled (flagged *late* inside the cut-off) and no-show, with reinstate when the slot is
  still free, role and clock rules, and an append-only history.
- **Clients come back.** A due-back call list from each service's rebooking interval, a no-show
  flag that stops repeat offenders booking online, and a private client file for colour
  formulas and allergies.

## Features

| Area | What you get |
| --- | --- |
| Day sheet | Stylist columns on a time grid, closed hours and time off shaded, status colours, now line, live refresh, stats (appointments, chair time, utilisation, expected takings, waiting) and keyboard shortcuts (← → T N /) |
| Side panel | Client, time, price, notes, no-show warning; only the actions your role and the clock allow; cancel with a reason; move; full event history |
| Booking | Service → stylist or anyone → day → live free slots ("2 free"), client search or inline new client, desk note; checked again on submit |
| Moving | Same slot picker, ignores the appointment's own time, can change stylist |
| Clients | Search, visits, last and next visit, spend, no-show and late-cancel standing, private notes |
| Due back | Clients past their service's rebooking interval (or due within 7 days) with nothing booked; lapsed clients (60+ days over) drop off; one-click "Book" pre-filled |
| Team & hours | Profiles and roles, two blocks per day for breaks, services each person does with optional own duration, time off with a warning about clashing bookings |
| Services | Duration, buffer, price, rebook interval, online or desk-only, retire instead of delete when used |
| Reports | Utilisation (booked ÷ rostered minutes net of time off), completed, no-show rate, cancellations and late cancellations, takings per stylist and per service |
| Settings | Name, contact, time zone, currency, grid step, minimum online notice, booking horizon, cancellation cut-off, no-show threshold, online booking on/off |
| Online booking | Public page: service cards, stylist or anyone, day, slots, details. A private link lets the client move or cancel until the cut-off |
| REST API | `/api/v1` for everything above, session + CSRF auth, OpenAPI 3 at `/api/schema` and Swagger UI at `/api/docs` |

## Screenshots

| Appointment side panel | New booking |
| --- | --- |
| ![Side panel with appointment details, actions and history](docs/screenshots/appointment-panel.png) | ![Booking form with slot grid and client search](docs/screenshots/new-booking.png) |
| **Due back** | **Team report** |
| ![Due-back call list with overdue badges](docs/screenshots/due-back.png) | ![Report with utilisation bars per stylist](docs/screenshots/reports.png) |
| **Clients** | **Online booking on a phone** |
| ![Client list with visits and no-show flags](docs/screenshots/clients.png) | <img src="docs/screenshots/mobile-booking.png" width="260" alt="Public booking page on a phone with a time selected"> |

Screenshots are captured by Playwright from the seeded demo (`cd e2e && npx playwright test --project=screenshots`).

## Tech stack

| Layer | Choice |
| --- | --- |
| Backend | Python 3.13, Django 6.1, Django REST Framework 3.18, drf-spectacular (OpenAPI 3), gunicorn, WhiteNoise |
| Frontend | Server-rendered Django templates + htmx 2, Tailwind CSS 4, a few small TypeScript modules bundled by Vite 8, self-hosted Inter + Fraunces |
| Database | PostgreSQL 16 (btree_gist exclusion constraint, CHECK constraints, functional unique indexes) |
| Tests | pytest + pytest-django against real PostgreSQL, BeautifulSoup for template components, Vitest + Testing Library, Playwright |
| Quality | ruff (lint + format), mypy with django-stubs, ESLint (typescript-eslint strict), Prettier, tsc |
| Ops | Docker Compose (db + api + nginx web), GitHub Actions, Dependabot |

## Architecture

One Django project serves both the htmx pages and the JSON API; both call the same domain
services, which own every business rule. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```mermaid
flowchart LR
    browser["Browser<br/>htmx pages · public booking"] --> nginx["nginx<br/>web tier"]
    client["API client"] --> nginx
    nginx --> django["Django app"]
    subgraph django["Django app (gunicorn)"]
        web["salon.web<br/>htmx views"]
        api["salon.api<br/>DRF /api/v1"]
        services["salon.services<br/>availability · booking · lifecycle · insights"]
        web --> services
        api --> services
    end
    services --> pg[("PostgreSQL 16<br/>exclusion + CHECK constraints")]
```

## Quick start

### Docker (one command)

```bash
cp .env.example .env          # optional: change the secret and passwords
docker compose up --build
```

Open <http://localhost:8080>. The first start migrates and loads the demo salon (`SEED_DEMO=1`).
The public booking page is at <http://localhost:8080/book-online/>.

### Local development

Requirements: Python 3.13, Node 22, PostgreSQL 16.

```bash
# Database (adjust to your setup)
createuser -P chairtime            # password: chairtime
createdb -O chairtime chairtime

# Backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env && set -a && source .env && set +a   # or export the variables yourself
python manage.py migrate
python manage.py seed_demo

# Frontend assets (in another terminal)
cd frontend
npm ci
npm run build          # or: npm run dev  (rebuilds on change)

# Run
cd backend && python manage.py runserver
```

Open <http://127.0.0.1:8000>. `make dev`, `make seed`, `make test` wrap the same commands.

## Demo accounts

All demo accounts use the password **`chairtime-demo`**.

| Email | Role | Can |
| --- | --- | --- |
| `owner@chairtime.test` | Owner (also takes bookings) | Everything, incl. reports, team, services, settings |
| `desk@chairtime.test` | Reception | Book, move, change status, manage clients, due-back list |
| `daniel@chairtime.test`, `priya@chairtime.test`, `hafiz@chairtime.test` | Stylists | See the day and clients; check in, start and complete their own appointments |

The demo salon is in `Asia/Kuala_Lumpur` and prices are in MYR; change both under Settings.
`Jason Ong` has two recent no-shows, so you can see the flag and the online-booking block.

## Configuration

Backend settings come from environment variables (see [backend/.env.example](backend/.env.example);
Docker Compose reads the root [.env.example](.env.example)).

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | none (required unless `DJANGO_DEBUG=1`) | Signing key for sessions and CSRF |
| `DJANGO_DEBUG` | `0` | Debug pages and an insecure dev key |
| `DATABASE_URL` | `postgres://chairtime:chairtime@localhost:5432/chairtime` | PostgreSQL connection |
| `DATABASE_CONN_MAX_AGE` | `60` | Persistent connection lifetime (seconds) |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Comma-separated host names |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | Origins allowed to POST, e.g. `https://book.example.com` |
| `DJANGO_SECURE_COOKIES` | `1` when not debugging | Send session and CSRF cookies over HTTPS only |
| `DJANGO_SECURE_SSL_REDIRECT` | `0` | Redirect HTTP to HTTPS |
| `DJANGO_SECURE_HSTS_SECONDS` | `0` | HSTS max-age once HTTPS-only |
| `DJANGO_STATIC_ROOT` | `backend/staticfiles` | Where `collectstatic` writes |
| `FRONTEND_DIST` | `frontend/dist` | Built assets that Django serves |
| `LOG_LEVEL` | `INFO` | Root log level |
| `SEED_DEMO` | `1` in Compose | Load the demo salon into an empty database on start |

Salon-level policy (time zone, currency, grid step, notice, horizon, cut-off, no-show threshold)
lives in the database and is edited on the Settings page or via `PATCH /api/v1/settings`.

## Scripts

| Where | Command | What it does |
| --- | --- | --- |
| backend | `python manage.py seed_demo [--reset]` | Load the demo salon around today's date |
| backend | `pytest` | Unit, integration (PostgreSQL) and component tests |
| backend | `ruff check . && ruff format --check .` | Lint and format check |
| backend | `mypy .` | Type check |
| backend | `python manage.py spectacular --file ../docs/openapi.yaml` | Export the OpenAPI spec (`make openapi`) |
| frontend | `npm run build` / `npm run dev` | Build assets once / on change |
| frontend | `npm test` | Vitest component tests |
| frontend | `npm run lint`, `npm run typecheck`, `npm run format:check` | ESLint, tsc, Prettier |
| e2e | `npx playwright test --project=desktop --project=mobile` | Browser journeys against a running seeded server (`BASE_URL`) |
| root | `make up` / `make down` | Docker Compose stack |

## Project structure

```text
chairtime/
├── backend/
│   ├── accounts/            # staff User model (email sign-in, roles) and auth backend
│   ├── config/              # settings (env-driven), test settings, urls, wsgi
│   ├── salon/
│   │   ├── models.py        # services, rota, time off, clients, appointments, events
│   │   ├── migrations/      # incl. btree_gist + exclusion constraint
│   │   ├── services/        # availability, booking, lifecycle, insights, staffing, clock
│   │   ├── api/             # DRF serializers, views, permissions, error envelope
│   │   ├── web/             # htmx views: desk, office, public, auth; forms
│   │   ├── templates/salon/ # pages and partials
│   │   └── management/commands/seed_demo.py
│   ├── templates/           # base layouts, login, error pages
│   ├── tests/               # unit/, integration/, components/
│   └── Dockerfile
├── frontend/                # Tailwind + htmx + TypeScript modules (Vite) and Vitest tests
├── e2e/                     # Playwright journeys and the screenshot script
├── docker/nginx.conf        # web tier
├── docs/                    # architecture, database, API, ADRs, diagrams, screenshots
└── docker-compose.yml
```

## Testing

- **Backend (177 tests):** 40 unit tests (free-slot maths incl. DST days, state-machine
  table, report maths), 116 integration tests against PostgreSQL (availability, booking with
  parallel threads, CHECK/EXCLUDE constraints, lifecycle, insights, every API area, the htmx
  views and the public flow, plus drift checks: migrations vs models, constraints present in
  `pg_catalog`, and `docs/openapi.yaml` equal to the generated schema), and 21 component tests
  that render templates and inspect the HTML. Line coverage of `salon` and `accounts` was 86%
  when this was written (`pytest --cov=salon --cov=accounts`).
- **Frontend (20 tests):** Vitest + Testing Library for toasts, the now line, shortcuts, the
  side panel, the slot picker and auto-submit.
- **End to end (7 tests):** Playwright journeys for reception, owner, stylist limits, a client
  booking online, and phone layouts; any browser console error fails the test.

```bash
cd backend && pytest                      # needs PostgreSQL (DATABASE_URL)
cd frontend && npm test
cd e2e && npm ci && BASE_URL=http://127.0.0.1:8000 npx playwright test --project=desktop --project=mobile
```

## Deployment

The Compose file is a production-shaped starting point: gunicorn behind nginx, migrations on
start, static files served by WhiteNoise and cached by nginx. For a real deployment put TLS in
front (a load balancer or nginx with certificates), set a long random `DJANGO_SECRET_KEY`,
`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SECURE_COOKIES=1`,
`DJANGO_SECURE_SSL_REDIRECT=1` and `DJANGO_SECURE_HSTS_SECONDS`, set `SEED_DEMO=0`, and back up
the PostgreSQL volume. Details in [docs/ARCHITECTURE.md#deployment](docs/ARCHITECTURE.md#deployment).

> The Docker images were not built in the environment where this release was prepared (no
> access to Docker Hub there). The same steps were run directly (migrate, seed, `collectstatic`,
> gunicorn with `DJANGO_DEBUG=0`), and the CI workflow builds the images on every push.

## Roadmap

- Email/SMS confirmations and reminders (the `AppointmentEvent` log is the hook)
- Multi-service visits (cut + colour in one booking) and shared resources such as basins
- Deposits or card-on-file for flagged clients instead of a hard online block
- Several salons per installation (today: one salon per deployment, see ADR 0003)
- Waitlist for full days and a "next free with anyone" search across days

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, the
commit convention and the checks CI runs, and follow the [Code of Conduct](CODE_OF_CONDUCT.md).
Security problems: see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
