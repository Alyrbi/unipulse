# UniPulse — campus social network (first release)

UniPulse lets students, clubs and staff share announcements, discuss them, co-write
announcements live, and control who can see each post. Moderators handle reports and
appeals. **PulseDigest**, the AI feature, turns a long announcement into a two-sentence
summary plus the event's date, time and venue. The author always reviews and accepts it
before anything is saved.

All people, communities and posts in this repository are fictional.

| Part | Technology |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, SQLite, WebSockets, Pydantic AI |
| Frontend | React 19, TypeScript, Vite, Tiptap rich-text editor |
| AI | Any OpenAI-compatible model (default: Google Gemini via AI Studio) |

## Repository layout

```
.github/              CI workflow (lint, format, types, tests) and CODEOWNERS
assignment-1/         Assignment 1 proof of concept, report and diagrams (not used at run time)
backend/              FastAPI app (details: backend/README.md)
  app/api/            REST routers: auth, users, communities, posts, drafts, moderation, ai
  app/realtime/       WebSocket channel /ws/drafts/{id} and its connection manager
  app/services/       business rules shared by REST and WebSocket code
  app/ai/             PulseDigest: model call, output checks, timeout, circuit breaker
  app/policies.py     the single place that decides who may see or do what
  app/seed.py         demo data loader
  scripts/            export_openapi.py
  tests/              pytest suite
  .env.example        every backend setting, no secrets
frontend/             React app (details: frontend/README.md)
  src/pages/          one file per screen
  src/realtime/       useDraftChannel: live editing, conflicts, reconnection
  src/components/     editor, rich-text viewer, PulseDigest panel, shared UI
  .env.example        frontend settings (backend address)
docs/
  openapi.json        exported REST API specification
  websocket.md        WebSocket channel and error formats
  requirements-status.md   A1 requirements and stories: status, tests, limitations
  changes-from-a1.md  what changed since Assignment 1 and why
  access-rules.md     who can see and do what
  adr/                architecture decision records
  diagrams/           container, component and ER diagrams (.drawio sources + .png)
  summary.pdf         the 3-page summary: ownership, changes from A1, diagrams
  summary.docx        its editable source
```

The Assignment 1 proof of concept, report and diagrams are kept unchanged in
[`assignment-1/`](assignment-1/), so the Git history shows how the product grew from the
proof of concept. Nothing in `assignment-1/` is needed to run this release.

## Team

| Member | GitHub | Owns |
|---|---|---|
| Rawda Alkhoori | [@rawdajjkk](https://github.com/rawdajjkk) | Backend and REST API, access rules, OpenAPI |
| Ali Yaroobi | [@Alyrbi](https://github.com/Alyrbi) | React frontend and Tiptap editor |
| Ahmed Waqqas | [@awalawlaqi](https://github.com/awalawlaqi) | WebSocket co-editing, PulseDigest AI, ADRs, diagrams |
| Saidamirkhon Yusupov | [@Saidamirhon07](https://github.com/Saidamirhon07) | Demo data, tests, CI, requirements status, this README |

Full ownership, including documentation files and pull requests: [docs/summary.pdf](docs/summary.pdf).

## Prerequisites

- **Python 3.12 or newer** and **[uv](https://docs.astral.sh/uv/)** (`pip install uv` works too)
- **Node.js 20.19+ or 22.12+** with npm

## Run it locally

Use two terminals, one for each part.

### 1. Backend (terminal 1)

```bash
cd backend
uv sync                                   # creates .venv and installs dependencies
cp .env.example .env                      # PowerShell: Copy-Item .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
#   -> paste the printed value after JWT_SECRET= in backend/.env
uv run python -m app.seed                 # loads the fictional demo data
uv run python -m uvicorn app.main:app --reload --port 8000
```

The API runs at <http://127.0.0.1:8000>; interactive API docs are at
<http://127.0.0.1:8000/docs>. Data is stored in `backend/data/unipulse.db` and survives
restarts. `uv run python -m app.seed --reset` wipes it and reloads the demo data.

If `JWT_SECRET` is left empty the backend still starts, but it picks a random secret each
run, so everyone is signed out whenever the backend restarts.

### Configuration

All backend settings are environment variables, read from `backend/.env`.
[`backend/.env.example`](backend/.env.example) lists every one with its default and a
comment: the signing secret, token lifetime, sign-in rate limit, CORS origins, database URL,
moderation thresholds, and the LLM settings described below. It contains no real secrets.
The only frontend setting is the backend address, in
[`frontend/.env.example`](frontend/.env.example).

### 2. Frontend (terminal 2)

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The Vite dev server forwards `/api` and `/ws` to the backend
on port 8000. If your backend runs elsewhere, copy `frontend/.env.example` to
`frontend/.env` and change `UNIPULSE_BACKEND`.

### Demo accounts

Every account uses the password **`unipulse-demo`**. The sign-in page lists them as
one-click buttons.

| Email | Role | Notes |
|---|---|---|
| amira@unipulse.example | student | admin of Robotics Society; author of the shared draft |
| ben@unipulse.example | student | Robotics member; co-editor of the shared draft |
| chloe@unipulse.example | student | admin of Photography Circle |
| dan@unipulse.example | student | author of a quarantined spam post |
| eve@unipulse.example | student | author of a removed post with a pending appeal |
| farah@unipulse.example | faculty | admin of the invite-only CS Department |
| lee@unipulse.example | faculty | author of a faculty-only post |
| sam@unipulse.example | moderator | moderation queue, appeals, suspensions, audit log |
| zed@unipulse.example | student | **suspended**, so sign-in is refused |

### Try live co-editing

Sessions are stored per browser tab, so one browser can hold two users at once.

1. In tab 1 sign in as `amira@…`, open **Shared drafts → Robotics open day**.
2. In tab 2 sign in as `ben@…` and open the same draft.
3. Type in either tab: the other updates without reloading, and presence shows who is
   editing which field.
4. Simultaneous edits of the same field are never overwritten silently. The second editor
   sees a conflict banner and chooses **Keep mine** or **Use theirs**. See
   [docs/websocket.md](docs/websocket.md) for the protocol, reconnection and access rules.

## PulseDigest: connecting a model

The browser only ever talks to the backend; only the backend calls the model. The model
is configured entirely through three environment variables in `backend/.env`, so you can
switch models by changing settings alone:

| Variable | Meaning |
|---|---|
| `LLM_BASE_URL` | OpenAI-compatible API base URL |
| `LLM_MODEL` | model name |
| `LLM_API_KEY` | API key (local servers accept any value) |
| `LLM_TIMEOUT_SECONDS` | per-call timeout, default 10 |
| `LLM_OUTPUT_MODE` | `tool` (default), `native` or `prompted` (for small local models) |

**Google Gemini (what we used):** create a free key at
<https://aistudio.google.com/apikey>, then set

```
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-2.5-flash
LLM_API_KEY=<your key>
```

Any other current Gemini model listed in AI Studio also works. On the free tier Google may
use prompts to improve its products. That is acceptable here only because all the data is
fictional.

**LM Studio (offline):** start LM Studio's local server, then set
`LLM_BASE_URL=http://localhost:1234/v1`, `LLM_MODEL=<model id>` and
`LLM_OUTPUT_MODE=prompted`.

**No model:** leave `LLM_MODEL` empty. Everything else works normally; the PulseDigest
button is disabled with an explanation, and authors write summaries themselves. Timeouts,
provider errors, rate limits and unusable answers each produce a clear message, and
repeated failures pause the feature briefly (circuit breaker).

## Tests

```bash
cd backend
uv run pytest
```

The suite covers the access rules (every role against every audience, plus
hand-edited requests), rich-text sanitising, the WebSocket channel (live sync, stale
versions, reconnection, unauthorised joins, losing access while connected), moderation and
appeals, and PulseDigest with the model replaced by Pydantic AI's `FunctionModel` and
`TestModel`. No network access or API key is needed.

GitHub Actions runs the same checks on every pull request ([.github/workflows/ci.yml](.github/workflows/ci.yml)):
Ruff, the backend tests, oxlint, Prettier, the TypeScript check and a production build.

> On some locked-down Windows machines `uv run pytest` is blocked from starting
> `pytest.exe`; `uv run python -m pytest` runs the same suite.

## API documentation

- **REST:** [docs/openapi.json](docs/openapi.json) is generated from the code (docstrings,
  Pydantic examples, declared error responses), so it lists every endpoint's role, request,
  response and errors. Browse it live at <http://127.0.0.1:8000/docs>. After changing an
  endpoint, re-export it; a test fails if the file is out of date:

  ```bash
  cd backend
  uv run python scripts/export_openapi.py
  ```
- **WebSocket:** [docs/websocket.md](docs/websocket.md) covers connecting and
  authenticating, every message with an example, and the REST and WebSocket error formats.

## Diagrams

The as-built diagrams are in [docs/diagrams/](docs/diagrams/):

| Diagram | Editable source | Image |
|---|---|---|
| C4 container diagram | `container.drawio` | `container.png` |
| C4 component diagram (API application) | `components-api.drawio` | `components-api.png` |
| Entity relationship diagram | `erd.drawio` | `erd.png` |

Open a `.drawio` file in draw.io (desktop app or <https://app.diagrams.net>) to edit it, then
export it again as PNG (**File → Export as → PNG**) to update the image. Keep both files in
step with the code: the container diagram with `backend/app/main.py` and the run setup,
the component diagram with `backend/app/`, and the ERD with `backend/app/models.py`.

## Formatting and linting

| | Check | Fix / format |
|---|---|---|
| Python (Ruff) | `cd backend && uv run ruff check . && uv run ruff format --check .` | `uv run ruff format .` |
| TypeScript (oxlint + Prettier + tsc) | `cd frontend && npm run lint && npm run format:check && npm run typecheck` | `npm run format` |

## Security notes

- **Secrets** live only in `backend/.env`, which git ignores. `.env.example` holds
  placeholders. The browser bundle contains no keys: the frontend only holds the user's
  session token, in `sessionStorage`.
- **Passwords** are stored only as Argon2id hashes.
- **Every request is checked on the server** against the audience and role rules in
  [backend/app/policies.py](backend/app/policies.py). Hidden posts answer 404 exactly like
  missing ones. Rules are summarised in [docs/access-rules.md](docs/access-rules.md).
- **Rich text** is HTML cleaned on the backend with the `nh3` allow-list sanitiser (only
  http/https/mailto links) and cleaned again with DOMPurify before display.
- **WebSocket tokens** are sent in the first message, not in the URL, and live messages
  follow the same rules as the REST API.

## Further documentation

- [backend/README.md](backend/README.md) and [frontend/README.md](frontend/README.md):
  how each part is organised and where each feature lives
- [docs/requirements-status.md](docs/requirements-status.md): every A1 requirement and user
  story, its status, the test or demo step that shows it, and known limitations
- [docs/adr/](docs/adr/README.md): architecture decision records
- [docs/websocket.md](docs/websocket.md): collaboration protocol, simultaneous edits,
  reconnection, access control on the channel
- [docs/access-rules.md](docs/access-rules.md): who can see and do what
- [docs/changes-from-a1.md](docs/changes-from-a1.md): requirement and design changes since
  Assignment 1, and why
