# REST API reference

Base path: `/api/v1`. The machine-readable spec is [openapi.yaml](openapi.yaml) (OpenAPI 3,
generated from the code by drf-spectacular and checked in CI); a running server also serves it
at `/api/schema` with Swagger UI at `/api/docs`.

## Conventions

- **JSON** in and out; times are ISO 8601 with an offset (stored and returned in UTC, e.g.
  `2027-01-11T10:00:00Z`). Dates (`date=`, `from=`, `to=`) are the salon's local dates.
- **Authentication** for staff endpoints is the Django session cookie. Unsafe methods also need
  the `X-CSRFToken` header: call `GET /auth/csrf` first and send the returned token.
  `/public/*` endpoints need no account and ignore any session.
- **Roles:** *any* = any signed-in team member, *desk* = owner or reception, *owner* = owner.
- **Pagination:** `GET /clients` uses limit/offset (`?limit=50&offset=0`) and returns
  `{count, next, previous, results}`; other lists are unpaginated.
- **Errors** share one envelope:

```json
{"error": {"code": "overlap", "message": "Ana Stylist already has an appointment then."}}
{"error": {"code": "validation_error", "message": "Some fields are invalid.",
           "fields": {"email": ["Enter a valid email address."]}}}
```

| Status | Typical codes |
| --- | --- |
| 400 | `validation_error`, `invalid_credentials`, `unknown_action` |
| 403 | `not_authenticated`, `permission_denied`, `forbidden` (domain role rule) |
| 404 | `not_found` |
| 409 | `overlap`, `outside_hours`, `time_off`, `too_soon`, `too_far`, `in_past`, `service_not_offered`, `service_not_online`, `staff_unavailable`, `invalid_transition`, `too_early_or_late`, `past_cutoff`, `call_to_book`, `online_booking_closed`, `in_use` |
| 429 | `throttled` (login 20/hour, public booking 30/hour per client IP) |

## Endpoints

### Auth

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| GET | `/auth/csrf` | anyone | Sets the `csrftoken` cookie and returns `{csrf_token}` |
| POST | `/auth/login` | anyone | `{email, password}` → the user; starts a session |
| POST | `/auth/logout` | any | Ends the session (204) |
| GET | `/auth/me` | any | Current user |

### Salon set-up

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| GET, PATCH | `/settings` | any / owner | Salon details and booking policy |
| GET, POST | `/services` | any / owner | List or create services |
| GET, PUT, PATCH, DELETE | `/services/{id}` | any / owner | DELETE returns 409 `in_use` once a service has appointments |
| GET, POST | `/staff` | any / owner | Team (`?bookable=1` for people clients can book); POST needs `password` (min 10) |
| GET, PUT, PATCH | `/staff/{id}` | any / owner | The last active owner can't be demoted or switched off |
| GET, PUT | `/staff/{id}/hours` | any / owner | Weekly rota; PUT `{blocks: [{weekday, start_time, end_time}]}` replaces it |
| PUT | `/staff/{id}/services` | owner | `{service_ids: [...]}` replaces what this person does |
| GET, POST | `/time-off` | any / owner | Stylists only see their own; `?staff=` filters |
| GET, PUT, PATCH, DELETE | `/time-off/{id}` | any / owner | – |

### Clients

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| GET | `/clients?q=` | any | Search name, email or phone (all words must match) |
| POST | `/clients` | desk | Needs a phone or an email; emails are unique case-insensitively |
| GET | `/clients/{id}` | any | Includes `standing`: completed visits, no-shows and late cancellations in 365 days, `flagged` |
| PUT, PATCH | `/clients/{id}` | desk | – |
| GET | `/clients/{id}/appointments` | any | Newest first |

### Appointments and availability

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| GET | `/availability?service=&date=&staff=` | any | Free start times under front-desk rules; each slot lists free `staff_ids`, least booked first |
| GET | `/appointments?date=&days=&staff=&status=` | any | By local date (default today), up to 31 days, optional filters (`status=booked,confirmed`) |
| POST | `/appointments` | desk | `{service, client, starts_at, staff?, notes?}`; omit `staff` for the fairest free stylist |
| GET | `/appointments/{id}` | any | With `events` and the `actions` this user may take now |
| POST | `/appointments/{id}/transition` | role rules | `{action, reason?}` with `confirm`, `check_in`, `start`, `complete`, `cancel`, `no_show`, `reinstate` |
| POST | `/appointments/{id}/reschedule` | desk | `{starts_at, staff?}` |

### Insights

| Method | Path | Who | Description |
| --- | --- | --- | --- |
| GET | `/due-back?window=7` | desk | Clients due back within `window` days (0–30) or up to 60 days overdue, with nothing booked |
| GET | `/reports/team?from=&to=` | owner | Per-stylist utilisation, outcomes and takings plus per-service totals (default: last 28 days) |

### Public (no account)

| Method | Path | Description |
| --- | --- | --- |
| GET | `/public/salon` | Name, contact, policy, online-bookable services and bookable staff (no emails) |
| GET | `/public/availability?service=&date=&staff=` | Free times under the online rules (notice, horizon, online services only) |
| POST | `/public/bookings` | `{service, starts_at, first_name, last_name?, email, phone, staff?, note?}` → appointment with `manage_token` (201) |
| GET | `/public/bookings/{token}` | The appointment and `can_change` (true until the cut-off) |
| POST | `/public/bookings/{token}/cancel` | Cancel before the cut-off (409 `past_cutoff` after) |
| POST | `/public/bookings/{token}/reschedule` | `{starts_at, staff?}`; a confirmed appointment goes back to booked |

## Examples

Sign in and book with `curl` (cookie jar in `jar.txt`):

```bash
B=http://localhost:8000/api/v1
curl -s -c jar.txt $B/auth/csrf
TOKEN=$(grep csrftoken jar.txt | awk '{print $7}')
curl -s -b jar.txt -c jar.txt -H "X-CSRFToken: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"email":"desk@chairtime.test","password":"chairtime-demo"}' $B/auth/login
TOKEN=$(grep csrftoken jar.txt | awk '{print $7}')   # rotated on login

curl -s -b jar.txt "$B/availability?service=2&date=2027-01-14"
# [{"start":"2027-01-14T01:00:00Z","end":"2027-01-14T01:30:00Z","staff_ids":[5,3]}, ...]

curl -s -b jar.txt -H "X-CSRFToken: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"service":2,"client":12,"starts_at":"2027-01-14T01:00:00Z"}' $B/appointments
# 201 {"id":901,"staff_name":"Hafiz Rahman","status":"booked",...}

curl -s -b jar.txt -H "X-CSRFToken: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"action":"confirm"}' $B/appointments/901/transition
```

A public booking:

```bash
curl -s -H 'Content-Type: application/json' -d '{
  "service": 6, "starts_at": "2027-01-14T03:00:00Z",
  "first_name": "Robin", "email": "robin@example.com", "phone": "+60 12-345 6789"
}' http://localhost:8000/api/v1/public/bookings
# 201 {"manage_token":"…","status":"booked","can_change":true,...}
```

IDs in these examples depend on your data; use `GET /services` and `GET /clients?q=` first.

## Regenerating the spec

```bash
cd backend
DJANGO_SETTINGS_MODULE=config.test_settings \
  python manage.py spectacular --validate --fail-on-warn --file ../docs/openapi.yaml   # or: make openapi
```

`tests/integration/test_schema.py::test_published_openapi_matches_the_code` fails when the
checked-in file is out of date.
