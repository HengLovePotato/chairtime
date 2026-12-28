# Database

PostgreSQL 16, managed by Django migrations. All timestamps are `timestamptz` stored in UTC;
rota times (`time`) are wall-clock times in the salon's time zone. Rules that must hold even if
the application has a bug are database constraints.

## Entity relationship diagram

```mermaid
erDiagram
    accounts_user ||--o{ salon_staffservice : "performs"
    salon_service ||--o{ salon_staffservice : "performed by"
    accounts_user ||--o{ salon_workinghours : "works"
    accounts_user ||--o{ salon_timeoff : "is off"
    accounts_user ||--o{ salon_appointment : "serves (staff)"
    accounts_user |o--o{ salon_appointment : "created_by"
    salon_client ||--o{ salon_appointment : "books"
    salon_service ||--o{ salon_appointment : "for"
    salon_appointment ||--o{ salon_appointmentevent : "history"
    accounts_user |o--o{ salon_appointmentevent : "actor"

    accounts_user {
        bigint id PK
        varchar email UK "lower(email) unique"
        varchar display_name
        varchar role "owner | reception | stylist"
        bool takes_bookings
        varchar color "hex"
        bool is_active
    }
    salon_salonsettings {
        bigint id PK "always 1"
        varchar name
        varchar timezone "IANA"
        char currency "ISO 4217"
        smallint slot_step_minutes "5|10|15|20|30|60"
        int min_notice_minutes
        smallint booking_horizon_days
        smallint cancel_cutoff_hours
        smallint no_show_flag_threshold
        bool online_booking_enabled
    }
    salon_service {
        bigint id PK
        varchar name UK "lower(name) unique"
        smallint duration_minutes "5-480"
        smallint buffer_minutes "0-120"
        numeric price ">= 0"
        smallint rebook_after_days "null or 1-365"
        bool online_bookable
        bool is_active
    }
    salon_staffservice {
        bigint id PK
        bigint staff_id FK
        bigint service_id FK
        smallint duration_override "null or 5-480"
    }
    salon_workinghours {
        bigint id PK
        bigint staff_id FK
        smallint weekday "0-6"
        time start_time
        time end_time "> start_time"
    }
    salon_timeoff {
        bigint id PK
        bigint staff_id FK
        timestamptz starts_at
        timestamptz ends_at "> starts_at"
        varchar reason
    }
    salon_client {
        bigint id PK
        varchar first_name
        varchar last_name
        varchar email UK "nullable, lower() unique"
        varchar phone
        text notes
    }
    salon_appointment {
        bigint id PK
        bigint client_id FK
        bigint staff_id FK
        bigint service_id FK
        timestamptz starts_at
        timestamptz ends_at
        timestamptz blocked_until "ends_at + buffer"
        varchar status
        varchar source "desk | online"
        numeric price "snapshot"
        varchar manage_token UK
        bool late_cancellation
        bigint created_by_id FK
    }
    salon_appointmentevent {
        bigint id PK
        bigint appointment_id FK
        varchar kind
        varchar from_status
        varchar to_status
        bigint actor_id FK
        varchar actor_label
        timestamptz at
    }
```

Rendered: [diagrams/erd.svg](diagrams/erd.svg).

## Tables

### `accounts_user` — team members

Django's `AbstractUser` plus salon fields. Everyone who signs in is staff; `takes_bookings`
marks the people clients can book. `username` mirrors the lower-cased email.

| Column | Type | Notes |
| --- | --- | --- |
| `email` | varchar(254) | sign-in name; unique case-insensitively (`user_email_ci_unique`) |
| `display_name` | varchar(60) | shown everywhere |
| `role` | varchar(12) | `owner`, `reception` or `stylist` (`user_role_valid`) |
| `takes_bookings` | boolean | appears as a column on the day sheet and in slot search |
| `color` | varchar(7) | `#rrggbb` (`user_color_hex`) |
| `bio` | varchar(200) | shown on the public page |
| `is_active` | boolean | switched-off people can't sign in and get no new bookings |

### `salon_salonsettings` — the salon and its booking policy

Exactly one row (`salon_settings_singleton`: `id = 1`).

| Column | Notes |
| --- | --- |
| `name`, `tagline`, `phone`, `address` | public details |
| `timezone` | IANA name, validated against `zoneinfo` |
| `currency` | three upper-case letters (`salon_settings_currency_iso`) |
| `slot_step_minutes` | 5, 10, 15, 20, 30 or 60 (`salon_settings_step_valid`) |
| `min_notice_minutes` | online bookings must start at least this far ahead (≤ 10 080) |
| `booking_horizon_days` | online bookings open this many days ahead (1–365) |
| `cancel_cutoff_hours` | clients can cancel/move online until this many hours before (≤ 168); desk cancellations inside it are flagged late |
| `no_show_flag_threshold` | no-shows in 365 days that flag a client (≥ 1) |
| `online_booking_enabled` | switch the public page off |

### `salon_service`

| Column | Notes |
| --- | --- |
| `name` | unique case-insensitively (`service_name_ci_unique`) |
| `duration_minutes` | 5–480 (`service_duration_range`) |
| `buffer_minutes` | clean-up/processing time that blocks the chair after the service, 0–120 |
| `price` | numeric(8,2) ≥ 0; copied onto each appointment |
| `rebook_after_days` | null or 1–365; drives the due-back list |
| `online_bookable`, `is_active`, `sort_order` | – |

### `salon_staffservice` — who does what

Unique `(staff_id, service_id)` (`staff_service_unique`); `duration_override` null or 5–480.

### `salon_workinghours` — weekly rota

One row per block; several blocks a day model breaks. `weekday` 0 (Monday)–6
(`working_hours_weekday`), `end_time > start_time` (`working_hours_order`), unique
`(staff_id, weekday, start_time)`. Overlapping blocks on the same day are refused by the forms
and the API serializer; touching blocks are merged when computing availability.

### `salon_timeoff`

`starts_at`/`ends_at` (`time_off_order`: end after start) and a free-text reason. Index
`(staff_id, starts_at)`.

### `salon_client`

`email` is nullable (walk-ins may only leave a phone number), unique case-insensitively when
present (`client_email_ci_unique`, a partial functional index), and never an empty string
(`client_email_null_not_blank`). `notes` is the private client file. Index on
`(lower(last_name), lower(first_name))` for search ordering.

### `salon_appointment`

| Column | Notes |
| --- | --- |
| `client_id`, `staff_id`, `service_id` | `ON DELETE PROTECT`: history can't be orphaned |
| `starts_at`, `ends_at` | `ends_at > starts_at` (`appointment_order`) |
| `blocked_until` | `ends_at + service buffer`, ≥ `ends_at` (`appointment_buffer_after_end`) |
| `status` | `booked`, `confirmed`, `checked_in`, `in_service`, `completed`, `cancelled`, `no_show` (`appointment_status_valid`) |
| `source` | `desk` or `online` |
| `price` | snapshot at booking time, ≥ 0 |
| `notes` / `client_note` | desk note / what the client wrote online |
| `manage_token` | unique random token for the client's private link |
| `late_cancellation` | can only be true when `status = 'cancelled'` (`appointment_late_flag_only_when_cancelled`) |
| `cancel_reason`, `status_changed_at`, `created_by_id`, `created_at`, `updated_at` | – |

**`appointment_no_double_booking`** — the key integrity rule:

```sql
ALTER TABLE salon_appointment ADD CONSTRAINT appointment_no_double_booking
  EXCLUDE USING gist (
    staff_id WITH =,
    tstzrange(starts_at, blocked_until, '[)') WITH &&
  )
  WHERE (status IN ('booked','checked_in','completed','confirmed','in_service'));
```

Half-open ranges let appointments sit back to back; cancelled and no-show rows don't block, so
their time can be rebooked (and reinstating them re-checks). It needs the `btree_gist`
extension, created by the first migration. See
[ADR 0002](adr/0002-exclusion-constraint-and-row-locks.md).

Indexes: `(staff_id, starts_at)` for the day sheet and availability, `(client_id, starts_at)`
for client history, `(status, starts_at)` for reports and due back, plus the GiST index behind
the exclusion constraint.

### `salon_appointmentevent` — history

Append-only: `kind` (`booked`, `rescheduled`, or the action name), `from_status`,
`to_status`, `actor_id` (null for clients and the system) and `actor_label` (kept even if the
user is later removed), `detail`, `at`. Index `(appointment_id, at)`.

## Migrations

| Migration | Contents |
| --- | --- |
| `accounts/0001_initial` | user table with the case-insensitive email index and CHECK constraints |
| `salon/0001_initial` | `CREATE EXTENSION btree_gist`, all salon tables, CHECK/UNIQUE constraints, indexes and the exclusion constraint |

```bash
cd backend
python manage.py migrate                         # apply
python manage.py makemigrations --check --dry-run  # CI: models and migrations agree
python manage.py showmigrations salon
```

`tests/integration/test_schema.py` also asserts that the exclusion and CHECK constraints exist
in `pg_catalog` and that `btree_gist` is installed. Creating `btree_gist` needs a role that may
create extensions (it is a trusted extension since PostgreSQL 13, so a database owner can).

## Data lifecycle

- Appointments are never deleted by the UI; cancellations and no-shows stay for reports and
  the client's standing.
- Services with appointments can't be deleted (they are retired with `is_active = false`).
- Team members are switched off (`is_active = false`), not deleted.
- `seed_demo --reset` deletes everything and is meant for demos only.
