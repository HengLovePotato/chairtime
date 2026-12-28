# Architecture

This document explains how Chairtime is put together and why. It follows the C4 model
(context → containers → components) and then covers flows, data, cross-cutting concerns,
deployment and known limitations. Decisions with alternatives are recorded as ADRs in
[adr/](adr/README.md).

## Goals and constraints

| Goal | What it means in practice |
| --- | --- |
| A chair is never promised twice | Availability is derived, not stored; bookings re-check under a row lock; PostgreSQL rejects overlaps with an exclusion constraint |
| Times are right in the salon's time zone | Everything is stored in UTC; rota blocks are wall-clock times converted per day with `zoneinfo`, so DST days have 23 or 25 hours and slots stay on the local grid |
| Front desk speed | Server-rendered pages with htmx partials: slot grids, client search, the side panel and live day refresh without a SPA |
| Rules live in one place | Views (htmx and REST) are thin; `salon.services` owns availability, booking, the state machine and reports |
| Small-team friendly ops | One Django process type, one database, optional nginx; no queue or cache server required |
| Honest history | Appointments are never deleted by the UI; every change writes an `AppointmentEvent` |

## C4 level 1: system context

```mermaid
C4Context
    title System context: Chairtime
    Person(client, "Client", "Books, moves or cancels online with a private link")
    Person(desk, "Owner and reception", "Runs the day, books clients, manages team, services and settings")
    Person(stylist, "Stylist", "Works from the day sheet: check-in, start, complete")
    System(chairtime, "Chairtime", "Appointment booking for a salon or barbershop: availability, bookings, lifecycle, clients and reports")
    Rel(client, chairtime, "Books online", "HTTPS")
    Rel(desk, chairtime, "Runs the salon", "HTTPS")
    Rel(stylist, chairtime, "Runs their chair", "HTTPS")
    UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

Rendered: [diagrams/c4-context.svg](diagrams/c4-context.svg). Chairtime sends no email or SMS
yet; reception phones clients from the due-back list.

## C4 level 2: containers

```mermaid
C4Container
    title Containers: Chairtime
    Person(user, "Team member or client", "Web browser")
    System_Boundary(sys, "Chairtime") {
        Container(web, "Web tier", "nginx", "Proxies requests, compresses, caches static files, security headers")
        Container(app, "Django app", "Python 3.13, Django 6.1, DRF, gunicorn", "Server-rendered htmx pages, REST API /api/v1, domain services")
        Container(assets, "Browser assets", "Tailwind 4, htmx 2, TypeScript (Vite)", "CSS and small enhancements served as static files")
        ContainerDb(db, "Database", "PostgreSQL 16", "Salon data; exclusion and CHECK constraints guard integrity")
    }
    Rel(user, web, "HTTPS")
    Rel(web, app, "HTTP", "proxy_pass")
    Rel(app, assets, "Serves via WhiteNoise")
    Rel(app, db, "SQL", "psycopg 3")
    UpdateLayoutConfig($c4ShapeInRow="2", $c4BoundaryInRow="1")
```

Rendered: [diagrams/c4-container.svg](diagrams/c4-container.svg).

- **Web tier (nginx)** terminates client connections, gzips, adds security headers and caches
  `/static/` responses. In local development it is skipped.
- **Django app** is a single deployable: htmx views for staff and clients, the DRF API for
  integrations, Django admin for emergencies.
- **Browser assets** are built by Vite into `frontend/dist` with stable file names and served by
  Django's static files (WhiteNoise in production). They are progressive enhancement: every
  page works as plain HTML forms and links; htmx makes the slot grid, search, panel and refresh
  partial.
- **PostgreSQL** is the only stateful component (data, sessions).

## C4 level 3: components of the Django app

```mermaid
flowchart TB
    subgraph http["HTTP layer (salon.web, salon.api)"]
        webviews["htmx views<br/>desk · office · public · auth"]
        apiviews["DRF views + serializers<br/>/api/v1"]
        perms["Permissions<br/>owner / front desk / stylist"]
    end
    subgraph services["Domain services (salon.services)"]
        avail["availability<br/>free slots, check_slot"]
        booking["booking<br/>book, reschedule, client standing"]
        lifecycle["lifecycle<br/>state machine"]
        insights["insights<br/>day sheet, due back, report"]
        staffing["staffing<br/>rota, skills"]
        clock["clock<br/>now()"]
    end
    models["Models (salon.models, accounts.models)"]
    db[("PostgreSQL")]

    webviews --> perms
    apiviews --> perms
    webviews --> avail & booking & lifecycle & insights & staffing
    apiviews --> avail & booking & lifecycle & insights & staffing
    booking --> avail
    lifecycle --> avail
    lifecycle --> booking
    avail & booking & lifecycle & insights & staffing --> models
    booking & lifecycle --> clock
    models --> db
```

Rendered: [diagrams/c4-component.svg](diagrams/c4-component.svg).

| Component | Responsibility |
| --- | --- |
| `services.availability` | Pure core (`Interval`, `working_intervals`, `free_starts`) plus DB-backed `find_slots` and `check_slot`, which returns specific refusal codes (`outside_hours`, `time_off`, `overlap`, `too_soon`, `too_far`, `in_past`, `service_not_offered`…) |
| `services.booking` | `book` (per-stylist row lock, fairest stylist for "anyone", constraint violations → `SlotUnavailable`), `reschedule` (front desk, or the client before the cut-off), `client_standing`, matching online clients by email |
| `services.lifecycle` | The action table (`confirm`, `check_in`, `start`, `complete`, `cancel`, `no_show`, `reinstate`), role rules, clock rules, late-cancellation flag, event log |
| `services.insights` | Day sheet geometry, due-back list, team report |
| `services.staffing` | Replace a person's rota or skills atomically |
| `services.clock` | The only place that reads the time, so tests freeze it |
| `api` | Serializers for validation, thin views, permissions, a uniform error envelope, OpenAPI via drf-spectacular |
| `web` | htmx views (`desk`, `office`, `public`, `auth`), Django forms, decorators for roles, `HX-Trigger` helpers for toasts and refreshes |

Domain errors are exceptions with a stable `code` (`DomainError`, `SlotUnavailable`,
`TransitionNotAllowed`, `NotPermitted`). The API turns them into `409`/`403`/`400` JSON; the
web views show them inline and as toasts.

## Frontend structure

There is no SPA. Templates live in `backend/templates` (layouts, login, errors) and
`backend/salon/templates/salon` (pages and `partials/`). Pages that update in place have a
partial that the same view returns when the request carries `HX-Request`:

| Page | Partial and trigger |
| --- | --- |
| Day sheet (`/`) | `day/_sheet.html` re-fetched on `day-changed` (sent by panel actions) and every 60 s |
| Side panel | `appointments/_panel.html` loaded into a `<dialog>`; actions post back and swap the panel |
| Booking, moving, online booking | `partials/slots.html` on each field change (`hx-sync="closest form:queue last"` so the newest choice wins) |
| Client search | `partials/client_pick.html`, `clients/_table.html` with `hx-push-url` |
| Client notes | `clients/_notes.html` |

`frontend/src` holds the TypeScript that htmx doesn't cover, each module installed once on page
load: `toasts` (HX-Trigger events and Django messages), `now-line`, `shortcuts`, `panel`,
`slot-picker` (enables the submit button and writes the summary), `autosubmit`. `htmx.config.allowEval`
is off, and there are no inline event handlers. Tailwind scans the Django templates for classes.

## Key flows

### Sign-in (session + CSRF)

```mermaid
sequenceDiagram
    autonumber
    actor U as Team member
    participant B as Browser
    participant D as Django (LoginView)
    participant C as Cache (attempt counter)
    participant P as PostgreSQL

    U->>B: Open /
    B->>D: GET /
    D-->>B: 302 /login/?next=/
    B->>D: GET /login/
    D-->>B: Form + csrftoken cookie
    U->>B: Email + password
    B->>D: POST /login/ (csrfmiddlewaretoken)
    D->>C: failures for this IP?
    alt 10 or more in 15 min
        D-->>B: 429 "Too many attempts"
    else allowed
        D->>P: SELECT user WHERE lower(email)=…
        alt password ok and active
            D->>C: reset counter
            D->>P: INSERT session
            D-->>B: 302 / + sessionid (HttpOnly, SameSite=Lax)
            B->>D: GET / (session cookie)
            D-->>B: Day sheet
            Note over B,D: htmx requests send X-CSRFToken from hx-headers,<br/>the API uses the same session + header
        else wrong
            D->>C: increment counter
            D-->>B: 200 form "Email or password is wrong."
        end
    end
```

Rendered: [diagrams/sequence-auth.svg](diagrams/sequence-auth.svg). The API offers the same
flow as JSON (`GET /api/v1/auth/csrf`, `POST /api/v1/auth/login`), throttled with DRF's scoped
throttle.

### Booking ("anyone")

```mermaid
sequenceDiagram
    autonumber
    actor R as Reception
    participant B as Browser (htmx)
    participant V as Django view
    participant A as availability
    participant K as booking
    participant P as PostgreSQL

    R->>B: Choose service, "Anyone", day
    B->>V: GET /book/slots/?service&date (hx-sync queue last)
    V->>A: find_slots(service, day, now)
    A->>P: rota, time off, blocking appointments
    A-->>V: slots with free stylists (least booked first)
    V-->>B: slot grid partial
    R->>B: Pick 11:00 + client, Book
    B->>V: POST /book/ slot=11:00|
    V->>K: book(service, start, client, staff=None)
    K->>A: find_slots again (fresh)
    loop each free stylist, fairest first
        K->>P: BEGIN, SELECT … FROM user WHERE id=… FOR UPDATE
        K->>A: check_slot (hours, time off, overlap)
        K->>P: INSERT appointment (exclusion constraint)
        alt ok
            K->>P: INSERT event 'booked', COMMIT
        else SlotUnavailable / 23P01
            K->>P: ROLLBACK, try next stylist
        end
    end
    alt booked
        V-->>B: 302 /?date=…&open=id
        B->>V: GET panel (hx-trigger=load)
    else nobody free
        V-->>B: 422 form "That time is no longer available."
    end
```

Rendered: [diagrams/sequence-booking.svg](diagrams/sequence-booking.svg). When nobody is free
because of a *rule* (too little notice, beyond the horizon, desk-only service) the error names
the rule instead of "taken".

### Appointment lifecycle

```mermaid
stateDiagram-v2
    [*] --> booked: book (desk or online)
    booked --> confirmed: confirm (desk, before start)
    booked --> checked_in: check_in (from 2 h before)
    confirmed --> checked_in: check_in
    checked_in --> in_service: start
    checked_in --> completed: complete (after start)
    in_service --> completed: complete
    booked --> cancelled: cancel (before start, late if within cut-off)
    confirmed --> cancelled: cancel
    booked --> no_show: no_show (after start)
    confirmed --> no_show: no_show
    cancelled --> booked: reinstate (future and still free)
    no_show --> booked: reinstate
    confirmed --> booked: client moves online
    completed --> [*]
```

Rendered: [diagrams/appointment-state.svg](diagrams/appointment-state.svg).

| Action | From | Who | Clock rule |
| --- | --- | --- | --- |
| confirm | booked | front desk | before the start |
| check_in | booked, confirmed | front desk, own stylist | from 2 hours before |
| start | checked_in | front desk, own stylist | – |
| complete | checked_in, in_service | front desk, own stylist | not before the start |
| cancel | booked, confirmed | front desk; client via link until the cut-off | before the start; `late_cancellation` if inside the cut-off |
| no_show | booked, confirmed | front desk | after the start |
| reinstate | cancelled, no_show | front desk | still in the future and the slot is free |

`available_actions()` uses the same rules, so the UI never offers a button that would fail.

## Data flow

Level 0 (the system as one process):

```mermaid
flowchart LR
    client(["Client"])
    desk(["Owner / reception"])
    stylist(["Stylist"])
    sys(("0<br/>Chairtime"))
    client -- "service, time, contact details,<br/>cancel / move requests" --> sys
    sys -- "free times, confirmation,<br/>private manage link" --> client
    desk -- "bookings, status changes, clients,<br/>rota, services, settings" --> sys
    sys -- "day sheet, due-back list,<br/>team report" --> desk
    stylist -- "check-in, start, complete" --> sys
    sys -- "own day, client file" --> stylist
```

Level 1 (dotted arrows are look-ups: the process reads the store):

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 160}}}%%
flowchart LR
    client(["Client"])
    desk(["Owner / reception"])
    stylist(["Stylist"])

    p1(("1 Find<br/>free times"))
    p2(("2 Book<br/>or move"))
    p3(("3 Run the<br/>appointment"))
    p4(("4 Manage team<br/>and services"))
    p5(("5 Insights"))

    d1[("D1 Rota, time off")]
    d2[("D2 Services, skills")]
    d5[("D5 Settings")]
    d3[("D3 Appointments, events")]
    d4[("D4 Clients")]

    client <-->|"day / slots"| p1
    desk <-->|"day / slots"| p1
    client <-->|"details / link"| p2
    desk -->|"slot, client"| p2
    client -->|"cancel"| p3
    stylist -->|"check in…"| p3
    desk -->|"status changes"| p3
    desk -->|"set-up"| p4
    p5 -->|"reports"| desk

    p1 -.-> d1 & d2 & d5 & d3
    p2 -->|"write"| d3
    p2 -->|"match"| d4
    p3 -->|"write"| d3
    p4 -->|"write"| d1 & d2 & d5
    p5 -.-> d3 & d4
```

| Flow | Data |
| --- | --- |
| 1 ← D1, D2, D5, D3 | weekly hours and time off; who does the service and how long it takes them; grid step, notice and horizon; busy intervals (start → end + buffer of blocking appointments) |
| 2 → D3 | new appointment (price snapshot, manage token) and a `booked` event; on move, new time/stylist and a `rescheduled` event |
| 2 → D4 | online clients matched by email, or created |
| 3 → D3 | status, `late_cancellation`, cancel reason and an event per action |
| 4 → D1, D2, D5 | rota blocks, time off, services and skills, salon policy |
| 5 ← D3, D4 | appointment history for the day sheet, report and the latest completed visit per client and service |

Rendered: [diagrams/dfd-level0.svg](diagrams/dfd-level0.svg),
[diagrams/dfd-level1.svg](diagrams/dfd-level1.svg).

## Cross-cutting concerns

**Time.** Storage and the server run in UTC. `SalonTimezoneMiddleware` activates the salon's
zone per request so templates render local times. `availability.local_datetime` converts rota
wall-clock times to UTC per day; non-existent times in a spring-forward gap resolve forwards.
Slot starts are aligned to the step on the local clock. `services.clock.now()` is the only time
source.

**Concurrency and integrity.** See [ADR 0002](adr/0002-exclusion-constraint-and-row-locks.md).
Bookings and moves lock the stylist row(s) in primary-key order (no deadlocks between two moves),
transitions lock the appointment row, and constraint violations (`23P01`) become
`SlotUnavailable`. CHECK constraints guard durations, prices, statuses, the late flag and the
singleton settings row.

**Security.** Session cookies are HttpOnly and SameSite=Lax (Secure by default outside debug);
CSRF on every unsafe request, including htmx (`hx-headers`) and the API; email login with
equal-time handling for unknown emails; per-IP failed-login limit on the web form and DRF scoped
throttles for API login and public booking; role checks in decorators and DRF permissions, and again
inside the lifecycle and reschedule services; the public booking endpoints ignore any staff session; the manage link is a
192-bit random token; flagged-client refusals are worded so they don't reveal history;
`X-Frame-Options: DENY`, `nosniff`, no inline scripts, `allowEval` off. See
[SECURITY.md](../SECURITY.md).

**Errors.** One JSON envelope for the API: `{"error": {"code", "message", "fields"?}}`. Web
views keep forms filled in and return `422` on validation errors; htmx actions show the panel
again with the error and an error toast.

**Observability.** Logs go to stdout with level from `LOG_LEVEL`; gunicorn writes access logs;
`/healthz` is the container health check.

**Accessibility.** Semantic landmarks, skip link, labels on every field, radio groups for slots
and clients (keyboard-navigable), focus rings, `aria-live` regions for slots and toasts, colour
plus text for every status, reduced-motion respected.

## Deployment

```mermaid
flowchart LR
    browser["Browser<br/>(desktop, tablet, phone)"]
    subgraph host["Docker host (docker compose)"]
        subgraph webc["web: nginx:1.29-alpine"]
            nginx["nginx :80<br/>published as :8080"]
        end
        subgraph apic["api: python:3.13-slim"]
            entry["entrypoint:<br/>migrate → seed (optional)"]
            gunicorn["gunicorn :8000<br/>3 workers · WhiteNoise static"]
        end
        subgraph dbc["db: postgres:16-alpine"]
            pg[("PostgreSQL :5432<br/>volume db-data")]
        end
    end
    browser -- "HTTP(S)" --> nginx
    nginx -- "proxy_pass" --> gunicorn
    entry --> gunicorn
    gunicorn -- "psycopg 3" --> pg
```

Rendered: [diagrams/deployment.svg](diagrams/deployment.svg).

- `backend/Dockerfile` builds assets in a Node stage (Tailwind needs the templates), installs
  Python dependencies in a slim image, runs `collectstatic`, and runs as a non-root user.
- The entrypoint applies migrations and, with `SEED_DEMO=1`, seeds an empty database.
- For production add TLS in front, set the security variables listed in the README, use a
  managed or backed-up PostgreSQL, and scale gunicorn workers to CPU count. The app is
  stateless apart from the database (sessions live there), so several API containers can run
  behind nginx.

## Known limitations

- One salon per deployment (ADR 0003). Multi-location chains need a tenant key on every table.
- One service per appointment; a cut + colour is two back-to-back bookings.
- No notifications (email/SMS) and no payments or deposits.
- Utilisation counts booked chair minutes against rostered minutes; buffers are not counted as
  booked time.
- The due-back list uses the latest completed visit per client and service and leaves out anyone
  with any upcoming appointment.
- The failed-login counter uses the local-memory cache, so with several processes each keeps its
  own count; use a shared cache (Redis, database cache) if that matters.
- Docker images were not built where 0.1.0 was prepared (no registry access); CI builds them.
