# Architecture decision records

Decisions are written in the [MADR](https://adr.github.io/madr/) format: context, options,
decision and consequences. A decision is changed by adding a new record that supersedes it.

| # | Decision | Status | Date |
| --- | --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted | 2026-12-29 |
| [0002](0002-exclusion-constraint-and-row-locks.md) | Prevent double-booking with a row lock plus an exclusion constraint | Accepted | 2026-12-29 |
| [0003](0003-django-htmx-single-salon.md) | Django with server-rendered htmx pages, one salon per deployment | Accepted | 2026-12-29 |
| [0004](0004-derived-availability-on-a-local-grid.md) | Derive availability on the salon's local grid instead of storing slots | Accepted | 2026-12-29 |
| [0005](0005-fair-anyone-and-client-standing.md) | Fair "anyone" assignment and a no-show standing that gates online booking | Accepted | 2026-12-29 |
