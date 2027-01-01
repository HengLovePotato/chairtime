# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and the project follows
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-29

### Added

- Day sheet with stylist columns on a time grid, closed hours, time off, status colours, now
  line, live refresh, day statistics and keyboard shortcuts.
- Appointment side panel with role- and clock-aware actions (confirm, check in, start, complete,
  cancel with reason and late flag, no-show, reinstate), moving and an event history.
- Availability engine: weekly rota with breaks, time off, per-stylist durations, clean-up
  buffers, the salon's step grid and time zone (DST-aware), minimum notice and booking horizon.
- Double-booking protection: per-stylist row locks plus a PostgreSQL exclusion constraint.
- "Anyone" bookings assigned to the least-booked free stylist.
- Clients with search, visits, spend, no-show and late-cancellation standing and private notes;
  flagged clients can't book online.
- Due-back call list from each service's rebooking interval.
- Team management: roles, weekly hours, skills with own durations, time off with clash warnings.
- Services with durations, buffers, prices, rebook intervals and desk-only option.
- Team report: utilisation, outcomes, no-show rate, cancellations and takings per stylist and
  service.
- Salon settings for identity, time zone, currency and booking policy.
- Public booking page and a private link for clients to move or cancel before the cut-off.
- REST API `/api/v1` with session + CSRF auth, uniform errors and an OpenAPI 3 spec.
- Demo seed with a realistic salon, regulars on their own rhythm and twelve weeks of history.
- Tests: unit, PostgreSQL integration (incl. concurrency and drift checks), template components,
  Vitest and Playwright journeys.
- Docker Compose stack (PostgreSQL, gunicorn, nginx), GitHub Actions CI and Dependabot.
- Documentation: architecture (C4), database, API, ADRs, tutorial, how-to guides and diagrams.

[Unreleased]: https://github.com/HengLovePotato/chairtime/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/HengLovePotato/chairtime/releases/tag/v0.1.0
