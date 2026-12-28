# Tutorial: your first day on the desk

In about fifteen minutes you'll run Chairtime with demo data, book a returning client, run the
appointment through its lifecycle, see the double-booking guard at work, book as a client
online and read the owner's report. You need either Docker, or Python 3.13, Node 22 and
PostgreSQL 16 (see the [README quick start](../README.md#quick-start)).

## 1. Start the app

```bash
docker compose up --build
```

Wait until the `api` container logs `Listening at: http://0.0.0.0:8000`, then open
<http://localhost:8080>. (Without Docker: `make dev` and open <http://127.0.0.1:8000>.)

## 2. Sign in as reception

Use `desk@chairtime.test` / `chairtime-demo`. You land on today's **day sheet**: one column per
stylist, striped areas when they aren't working, appointments coloured by status. Press → and ←
to move between days and **T** to come back to today.

## 3. Book a returning client

1. Press **N** (or *New booking*).
2. Service: **Men's cut**. Stylist: leave **Anyone**. Day: tomorrow.
3. The slot grid appears. "2 free" means two stylists could take that time; whoever has less
   booked that day will get it.
4. Pick a time. The summary says *now choose the client*.
5. Type `ben` in *Find a client* and pick **Ben Carter**. Add a desk note if you like.
6. **Book appointment**. You're back on the day sheet for that date with the appointment open in
   the side panel.

## 4. Run the appointment

In the side panel:

1. **Confirm** — the badge turns indigo and a toast confirms it.
2. Open *Cancel appointment…*, give a reason and confirm. Because it is less than 24 hours away
   (the cut-off), the history shows *late cancellation*.
3. **Reinstate** — it's back, because nobody has taken the time since.

Check-in, start and complete appear once the clock allows them (check-in opens two hours before
the start). Sign in as the stylist the next day to see their limited set of actions.

## 5. Watch the double-booking guard

Open *New booking* in two browser tabs, choose the same stylist, day and time in both, and book
in the first tab. Book in the second: you'll get "already has an appointment then" instead of a
second booking. The same rule is enforced by PostgreSQL itself
([ADR 0002](adr/0002-exclusion-constraint-and-row-locks.md)).

## 6. Book as a client

Open <http://localhost:8080/book-online/> in a private window. Pick **Blow-dry**, a day, a time
and enter your details. The confirmation page is your private link: use **Change time** and
**Cancel appointment** there. Online bookings need two hours' notice and close 24 hours before
the appointment; both are settings.

Try booking with the email `jason.ong9@example.com`: Jason has two recent no-shows, so the page
asks him to call instead.

## 7. Call clients who are due back

Back as reception, open **Due back**. Each row is a client whose usual interval for their last
service (for example 21 days for a skin fade) has passed, with nothing booked. **Book** opens
the booking form pre-filled with the client, service and stylist.

## 8. Read the report as the owner

Sign out and in as `owner@chairtime.test`. **Reports** shows utilisation (booked chair minutes ÷
rostered minutes after time off), completed appointments, no-shows and takings per stylist and
per service. Under **Team & hours** change someone's lunch break and watch their slots change on
the booking page.

## Where next

- [How-to guides](HOW-TO.md) to set up your own salon and deploy it
- [Architecture](ARCHITECTURE.md) to see how it works inside
