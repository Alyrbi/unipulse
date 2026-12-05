# ADR-0005: SQLite instead of PostgreSQL for the first release

- **Status:** Accepted (new). Replaces the PostgreSQL container of the A1 design.
- **Area:** data storage

## Context

A1 planned PostgreSQL. The first release must run from a fresh clone using only the README,
keep data across restarts, and enforce the append-only audit log and the uniqueness rules
(one flag per user per post, one RSVP per user per event). The brief allows SQLite.

## Options considered

1. PostgreSQL in Docker: closest to production, but needs Docker on every grader's machine.
2. **SQLite file** through SQLAlchemy 2.
3. In-memory storage, as in the proof of concept: data lost on restart, which fails the brief.

## Decision

Option 2. The SQLite file is `backend/data/unipulse.db` and the ORM models are in
`app/models.py`:
- Foreign keys are enforced with `PRAGMA foreign_keys=ON`, and WAL mode lets readers work
  during writes.
- Enum columns carry CHECK constraints.
- Unique constraints enforce the one-flag, one-RSVP, one-membership and one-co-editor rules.
- Triggers make `audit_log` refuse `UPDATE` and `DELETE`.
- A `UTCDateTime` column type stores UTC and always returns timezone-aware values.

Tables are created at startup (`init_db`); `python -m app.seed` loads the demo data.

## Consequences

- **+** Zero setup; tests use a throwaway database file.
- **+** Integrity rules live in the database, not only in Python.
- **−** One writer at a time. That is fine for a campus demo, but not for the A1 target of
  1,000 concurrent users.
- **−** No migration tool yet: schema changes need a reset. Moving to PostgreSQL means
  changing `DATABASE_URL`, rewriting the SQLite-specific triggers and pragmas, and adding
  Alembic migrations.
