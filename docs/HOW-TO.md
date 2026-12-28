# How-to guides

Short recipes for specific jobs. Each assumes a working setup from the
[README quick start](../README.md#quick-start).

## Set up your own salon (no demo data)

```bash
cd backend
python manage.py migrate
python manage.py createsuperuser --username you@salon.example --email you@salon.example
```

Use your email for both prompts; you sign in with the email. The superuser is an **owner**. Sign
in, then in this order (set your display name under **Team & hours** first):

1. **Settings**: name, phone, address, time zone (IANA name such as `Europe/London`), currency,
   booking grid, notice, horizon and cut-off.
2. **Services**: durations, buffers, prices and rebook intervals.
3. **Team & hours → Add team member** for each person; then their weekly hours (two blocks per
   day for a lunch break) and the services they do (with their own duration if different).
4. Share `/book-online/` with clients.

With Docker, start with `SEED_DEMO=0` and run
`docker compose exec api python manage.py createsuperuser --username you@salon.example --email you@salon.example`.

## Reset the demo

```bash
cd backend && DJANGO_DEBUG=1 python manage.py seed_demo --reset     # or: make seed
```

The generator is deterministic (`--seed`) but anchored to today, so the day sheet always has a
busy today. `--timezone Europe/London` seeds a different zone.

## Change the booking rules

All on **Settings** (or `PATCH /api/v1/settings`):

| To… | Change |
| --- | --- |
| Offer times every 10 minutes | Booking grid → 10 minutes |
| Stop same-day online bookings | Minimum notice → e.g. 1440 minutes |
| Open bookings further ahead | Online bookings open … days ahead |
| Let clients cancel online until the morning before | Cut-off → e.g. 18 hours |
| Be stricter with no-shows | Flag after → 1 |
| Pause online booking | Untick *Online booking enabled* |

A service can be desk-only (untick *Clients can book this online*), and retired rather than
deleted once it has appointments.

## Record time off

**Team & hours → person → Time off**. If bookings fall inside it, you get a warning; move them
from the day sheet (panel → **Move**), where the slot picker can switch them to another stylist.

## Use the API from a script

See [API.md](API.md#examples) for a `curl` session (CSRF token, login, book). Every endpoint is in
[openapi.yaml](openapi.yaml); a running server shows Swagger UI at `/api/docs`.

## Regenerate the OpenAPI spec after changing the API

```bash
make openapi
```

The test suite fails if `docs/openapi.yaml` and the code disagree.

## Run the browser tests

```bash
cd backend && DJANGO_DEBUG=1 python manage.py seed_demo --reset && DJANGO_DEBUG=1 python manage.py runserver
cd e2e && npm ci && npx playwright install chromium
BASE_URL=http://127.0.0.1:8000 npx playwright test --project=desktop --project=mobile
```

To use an installed Chrome instead of Playwright's: `CHROME_PATH=/usr/bin/google-chrome`.
Regenerate the README screenshots with `--project=screenshots`.

## Deploy behind HTTPS

1. Put a TLS-terminating proxy in front of the `web` service (or replace `docker/nginx.conf`
   with one that has your certificates).
2. In `.env`: a long random `DJANGO_SECRET_KEY`, `DJANGO_SECURE_COOKIES=1`,
   `DJANGO_SECURE_SSL_REDIRECT=1`, `DJANGO_SECURE_HSTS_SECONDS=31536000` (after testing),
   `SEED_DEMO=0`, and set `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` for your domain in
   `docker-compose.yml`.
3. `docker compose up -d --build`; back up the `db-data` volume (`pg_dump` on a schedule).

## Add a new appointment action

1. Add an `Action` to `ACTIONS` in `backend/salon/services/lifecycle.py` (sources, target, who).
2. Add any clock rule to `clock_problem`.
3. Add it to `TransitionSerializer` choices and run `make openapi`.
4. Cover it in `tests/unit/test_lifecycle_rules.py` and `tests/integration/test_lifecycle.py`.
   The panel shows the button automatically through `available_actions`.
