---
status: accepted
date: 2026-12-29
---

# Prevent double-booking with a row lock plus an exclusion constraint

## Context and problem statement

Two receptionists, or a receptionist and a client booking online, can try to take the same
stylist at overlapping times within milliseconds. A check-then-insert in application code alone
races. A stylist's chair time is the service duration **plus** the clean-up buffer, and only
some statuses occupy it (cancelled and no-show appointments free it).

## Decision drivers

- Correctness under concurrency, provable in tests
- Clear, specific errors for the user ("already has an appointment", "isn't working then")
- Works for moves and reinstatements, not just new bookings

## Considered options

1. Application check only
2. `SERIALIZABLE` transactions with retries
3. A per-stylist row lock (`SELECT … FOR UPDATE`) and re-check, plus a PostgreSQL exclusion
   constraint as the backstop
4. Pre-generated slot rows with a unique constraint

## Decision outcome

Chosen option: **3**. Each booking or move locks the stylist's `accounts_user` row (two rows in
primary-key order for a move between stylists), re-runs `check_slot` and inserts. The table
carries:

```sql
EXCLUDE USING gist (staff_id WITH =, tstzrange(starts_at, blocked_until, '[)') WITH &&)
WHERE (status IN ('booked','confirmed','checked_in','in_service','completed'))
```

Constraint violations (SQLSTATE `23P01`) are translated into `SlotUnavailable("overlap")`.

### Consequences

- Good: impossible to store an overlap, whatever code path writes; the lock keeps the common
  case free of constraint errors and gives precise messages.
- Good: half-open ranges allow back-to-back bookings; status-filtered constraint lets cancelled
  time be rebooked; reinstating re-checks.
- Bad: needs `btree_gist` and PostgreSQL; the lock serialises bookings per stylist (fine at salon
  scale).
- Option 2 was rejected because retries complicate every write path and errors are generic;
  option 4 because durations differ per stylist and service and slot rows multiply with the grid.

### Confirmation

`tests/integration/test_booking.py` fires 8 threads at one slot (exactly one succeeds, seven get
`overlap`) and 4 "anyone" bookings at a time with two free stylists (two succeed, one each), and
checks the constraint directly with raw inserts.
