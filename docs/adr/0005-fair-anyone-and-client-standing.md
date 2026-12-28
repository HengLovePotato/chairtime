---
status: accepted
date: 2026-12-29
---

# Fair "anyone" assignment and a no-show standing that gates online booking

## Context and problem statement

Many clients don't mind who cuts their hair, and stylists care that walk-ins and "anyone"
bookings are shared fairly. Separately, repeat no-shows cost a salon money, but blocking clients
outright at the desk would be heavy-handed.

## Considered options for "anyone"

- First stylist alphabetically
- Round-robin across the team
- Least booked that day among those free at the chosen time

## Considered options for no-shows

- Do nothing
- Require a deposit (needs payments)
- Count no-shows over a year and block **online** booking above a threshold

## Decision outcome

- **Least booked that day.** Each slot lists free stylists ordered by booked minutes that day,
  then name; booking tries them in that order (so a race on the first falls through to the next).
  It balances the day without long-term bookkeeping and is explainable at the desk.
- **No-show standing.** `client_standing` counts no-shows and late cancellations in the last 365
  days; at or above `no_show_flag_threshold` the client is flagged: the desk sees a warning and
  online booking returns a neutral "please call the salon" message that doesn't reveal the
  history. The front desk can still book them.

### Consequences

- Good: fairness and the flag are visible (slot "2 free", badges on clients and in the panel).
- Bad: "least booked today" ignores the rest of the week; a weekly balance would need more state.
- Bad: a client using a different email online isn't matched to their history.
