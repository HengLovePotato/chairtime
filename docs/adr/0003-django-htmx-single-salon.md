---
status: accepted
date: 2026-12-29
---

# Django with server-rendered htmx pages, one salon per deployment

## Context and problem statement

The product is a front-desk tool used all day on a shared computer or tablet, plus a public
booking page. We need fast, robust screens, a JSON API for integrations, and something a small
team can run. Which stack and UI architecture, and do we build multi-tenancy now?

## Considered options

- Django + DRF API with a React SPA
- Django + server-rendered templates enhanced with htmx, plus a DRF API that shares the domain
  services
- FastAPI + React

## Decision outcome

Chosen option: **Django templates + htmx, DRF for the API, one salon per deployment.**

- The screens are forms, lists and a schedule; server rendering with htmx partials gives
  instant-feeling updates (slot grid, client search, side panel, live day refresh) without a
  client-side state layer, duplicated validation or a second build to deploy.
- Django brings sessions, CSRF, forms, admin, migrations and PostgreSQL features
  (`ExclusionConstraint`) out of the box.
- The REST API exists from day one for a future mobile app or integrations, and both the web
  views and the API call `salon.services`, so rules can't drift.
- A single `SalonSettings` row (CHECK `id = 1`) keeps every query and the UI simple; a chain can
  run one deployment per location.

### Consequences

- Good: one process type, little JavaScript (a few small TypeScript modules), pages work without
  JS for the core forms.
- Good: component-level testing of templates with Django's test client and BeautifulSoup.
- Bad: rich offline or drag-and-drop interactions would need more client code.
- Bad: multi-location support later means adding a tenant key to every table and query;
  ADR to supersede this one if that happens.
