---
status: accepted
date: 2026-12-29
---

# Derive availability on the salon's local grid instead of storing slots

## Context and problem statement

Free times depend on the weekly rota (with breaks), time off, existing bookings and their
buffers, the service duration (which can differ per stylist), notice and horizon rules, and the
salon's time zone including daylight-saving changes. Where do slots come from?

## Considered options

- Store generated slot rows and mark them taken
- Compute free start times on request from the rota and bookings

## Decision outcome

Chosen option: **compute on request**. `availability.free_starts` is a pure function over UTC
intervals: for each working block it walks the salon's step grid (aligned to the local wall
clock), requires the service to finish inside the block, lets the buffer run past closing but
never into another booking, and jumps past clashes. `working_intervals` converts rota wall-clock
times to UTC per date with `zoneinfo`, so a spring-forward day has 23 hours and slots still read
09:00, 09:30… locally.

### Consequences

- Good: rota or duration changes apply immediately; no slot table to keep in sync.
- Good: the core is unit-tested without a database, including DST days.
- Good: `check_slot` reuses the same data to explain refusals with specific codes.
- Bad: each search reads a day of appointments per stylist; fine for salons (a handful of
  stylists, tens of appointments a day), would need caching for large clinics.
