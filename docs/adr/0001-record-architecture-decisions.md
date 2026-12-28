---
status: accepted
date: 2026-12-29
---

# Record architecture decisions

## Context and problem statement

Chairtime makes choices (data integrity in the database, server-rendered UI, time handling)
that a new contributor would otherwise have to reverse-engineer. How do we keep the reasons
next to the code?

## Considered options

- Architecture decision records in the repository (MADR)
- A wiki page
- Commit messages only

## Decision outcome

Chosen option: **MADR files in `docs/adr/`**, because they are versioned with the code, reviewed
in pull requests and readable on GitHub.

### Consequences

- Good: the "why" survives refactors and people changing.
- Bad: records must be kept short and written when the decision is made, or they go stale.
