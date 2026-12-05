# UniPulse backend

FastAPI application: the REST API, the WebSocket channel for live co-editing, the
access-rule engine, the moderation workflow and PulseDigest (the AI feature). Install and
run it as described in the [root README](../README.md); this file explains how the code
is organised.

## Layout

```
app/
  main.py            builds the FastAPI app: routers, WebSocket, CORS, error handlers, OpenAPI text
  config.py          Settings: every option, read from environment variables / .env
  db.py              engine, sessions, init_db() (tables + audit-log triggers)
  models.py          SQLAlchemy models: the database schema (see docs/diagrams/erd.png)
  schemas.py         Pydantic request/response models, with OpenAPI examples
  errors.py          AppError, the {error_code, message, details} format, error_responses()
  security.py        Argon2id hashing, JWT creation and decoding
  deps.py            who is calling: bearer token -> user (reloaded on every request)
  policies.py        every audience and role rule, in one place
  api/               REST routers, one module per resource area
    auth.py users.py communities.py posts.py drafts.py moderation.py ai.py health.py
  services/          business rules used by the routers and the WebSocket channel
    posts.py         create, edit (with revisions), serialise posts
    drafts.py        versioned field updates (compare-and-swap), co-editors, publish
    moderation.py    flags, automatic quarantine, restore/remove, appeals, suspensions
    rich_text.py     nh3 allow-list sanitiser and plain-text projection
    audit.py         append-only audit records
    rate_limit.py    in-memory sliding-window limiter
  realtime/
    drafts_ws.py     /ws/drafts/{id}: auth message, update/focus/ping, replies, close codes
    manager.py       rooms, presence, kicks, access re-check before every broadcast
  ai/
    pulsedigest.py   Pydantic AI agent, timeout, circuit breaker, output checks
  seed.py            fictional demo data (python -m app.seed [--reset])
scripts/
  export_openapi.py  writes ../docs/openapi.json
tests/               pytest suite (see below)
```

Requests flow in one direction: **router → service → policies / models**. Routers never
query posts or drafts directly; they go through loaders such as
`services.posts.get_visible_post` and `services.drafts.get_accessible_draft`. Those loaders
apply `policies.py` and answer 404 for anything the caller may not see
([ADR-0003](../docs/adr/0003-audience-rules-in-one-policy-module.md)).

## Where each feature lives

| Feature | Endpoints / channel | Code |
|---|---|---|
| Sign in, register, sign out, current user | `/api/auth/*` | `api/auth.py`, `security.py`, `deps.py` |
| Communities and membership | `/api/communities/*` | `api/communities.py`, `policies.py` |
| Feed, posts, revisions | `/api/posts`, `/api/posts/{id}` | `api/posts.py`, `services/posts.py`, `services/rich_text.py` |
| Audience and role rules | every endpoint | `policies.py` (`can_view_post`, `visible_posts_clause`, `check_can_publish`, …) |
| Comments and RSVPs | `/api/posts/{id}/comments`, `/rsvp`, `/api/comments/{id}` | `api/posts.py` |
| Flags, quarantine, appeals | `/api/posts/{id}/flags`, `/appeals`, `/api/moderation/*` | `services/moderation.py`, `api/moderation.py` |
| Suspensions and audit log | `/api/moderation/users/*`, `/audit-log` | `services/moderation.py`, `services/audit.py`, `db.py` (triggers) |
| Shared drafts (REST side) | `/api/drafts/*` | `api/drafts.py`, `services/drafts.py` |
| Live co-editing | `/ws/drafts/{id}` | `realtime/drafts_ws.py`, `realtime/manager.py` ([docs/websocket.md](../docs/websocket.md)) |
| PulseDigest (AI) | `/api/ai/status`, `/api/ai/pulsedigest` | `api/ai.py`, `ai/pulsedigest.py` |
| Error format | all | `errors.py` |

## Configuration

Every setting is a field of `Settings` in `config.py`, with a default. Each can be set as an
environment variable or in `backend/.env`; see [.env.example](.env.example) for the full
list with explanations. Nothing secret has a default in code: `JWT_SECRET` is generated per
run if missing, and the LLM is off until `LLM_MODEL`, `LLM_BASE_URL` and (for hosted
providers) `LLM_API_KEY` are set.

## Tests

```bash
uv run pytest              # or: uv run python -m pytest
```

| File | Covers |
|---|---|
| `test_auth.py` | login, Argon2id, forged/expired tokens, logout, suspension, registration, rate limit, error format |
| `test_access_control.py` | visibility matrix (every audience × every viewer), hand-edited requests, publishing rules, communities, comments, RSVPs |
| `test_rich_text.py` | formatting survives save/reload; 11 XSS payloads removed; link rules |
| `test_moderation.py` | 3-flag quarantine, duplicate flags, restore/remove, appeals and window, audit immutability |
| `test_drafts_ws.py` | live sync between two clients, stale versions, reconnection, unauthorised joins, kicks, re-check before broadcast, publishing |
| `test_ai.py` | PulseDigest with `FunctionModel` / `TestModel`: data minimisation, grounding, year choice, timeout, bad output, breaker, not configured |
| `test_openapi.py` | `docs/openapi.json` is current; every endpoint documents role, security and errors; request bodies have examples |

Each test gets a fresh temporary SQLite database (`tests/conftest.py`). Tests never read
`backend/.env` LLM settings and never call a real model.

## Code quality

```bash
uv run ruff check .          # lint (pycodestyle, pyflakes, bugbear, bandit, docstrings, ...)
uv run ruff format .         # format
uv run python scripts/export_openapi.py   # after changing endpoints or schemas
```
