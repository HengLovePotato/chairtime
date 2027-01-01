# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | Yes |

## Reporting a vulnerability

Please **don't** open a public issue. Use GitHub's
[private vulnerability reporting](https://github.com/HengLovePotato/chairtime/security/advisories/new)
with steps to reproduce, the affected version or commit, and the impact you expect. You'll get
an acknowledgement within a few days and a fix or mitigation plan once the report is confirmed.
Please give us reasonable time to release a fix before disclosing it.

## How Chairtime protects data

- **Authentication:** Django sessions (HttpOnly, SameSite=Lax, Secure outside debug), email sign-in,
  PBKDF2 password hashing, Django's password validators on the team form (at least 10 characters
  through the API), a per-IP limit on failed
  web sign-ins and DRF scoped throttles for API sign-in and public booking.
- **CSRF:** enforced on every unsafe request, including htmx (`hx-headers`) and the REST API.
- **Authorisation:** owner / reception / stylist roles checked in views and API permissions, and
  again in the lifecycle and reschedule services; stylists can act only on their own appointments.
- **Public booking:** endpoints ignore staff sessions; the manage link is a 192-bit random token;
  refusals for flagged clients don't reveal their history; client emails are never shown publicly.
- **Integrity:** database constraints (exclusion, CHECK, case-insensitive unique) back up
  application checks; appointments are kept, not deleted.
- **Headers:** `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, referrer policy (nginx);
  HTTPS redirect and HSTS are opt-in via environment variables.
- **Front end:** no inline scripts, htmx `allowEval` disabled, assets self-hosted (no third-party
  CDNs or trackers).

## Operating it safely

- Set a long random `DJANGO_SECRET_KEY` and never commit `.env` files.
- Serve over HTTPS and set `DJANGO_SECURE_COOKIES=1`, `DJANGO_SECURE_SSL_REDIRECT=1` and HSTS.
- Set `SEED_DEMO=0` in production; the demo password is public.
- Client notes may contain health information (allergies): restrict database backups accordingly.
- Known limitation: the failed-login counter lives in a per-process memory cache; use a shared
  cache if you run several app processes and want one global limit.
