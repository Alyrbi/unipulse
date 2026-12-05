# Changes from Assignment 1

Implementation showed better options in several places. Each change names the Assignment 1
(A1) item it replaces, what the code does now, and why. The ADR column points to the
decision record. This list is the source of the "changes" section in `summary.pdf`.

## Architecture and technology

| # | A1 design | As built | Why | ADR |
|---|---|---|---|---|
| A1 | PostgreSQL container | SQLite file through SQLAlchemy, with database-level constraints and triggers | Runs from a fresh clone with no database server; the brief allows SQLite; SQLAlchemy keeps a later move small | [0005](adr/0005-sqlite-for-the-first-release.md) |
| A2 | Redis for caching and WebSocket fan-out across replicas | One process; rooms, rate limits and the AI breaker in memory | No extra service to install; one process is enough for the first release; Redis is a contained later change | [0001](adr/0001-modular-monolith-single-process.md) |
| A3 | Container diagram: SPA, API, PostgreSQL, Redis, SSO, SMTP | SPA, **Vite dev server** (proxies `/api` and `/ws`), API, SQLite, LLM provider | The dev server gives the browser one origin (no CORS, no hard-coded URLs); SSO and SMTP are deferred | [0001](adr/0001-modular-monolith-single-process.md) |
| A4 | Components: AudienceGuardMiddleware, PostRepository, ModerationRouter, … | Routers, WebSocket channel, room manager, identity, **one policy module**, domain services, PulseDigest, data layer | Access rules had to cover REST, WebSocket and AI identically, so they live in one module instead of a middleware | [0003](adr/0003-audience-rules-in-one-policy-module.md) |
| A5 | Markdown serialisation of rich text | Allow-listed HTML (`nh3`), cleaned again by DOMPurify in the browser | Tiptap produces HTML natively; two independent sanitisers; easy plain-text copy for the LLM | [0006](adr/0006-rich-text-as-sanitised-html.md) |
| A6 | LLM provider unspecified | Pydantic AI with any OpenAI-compatible API; Gemini by default | Model, URL and key come from environment variables alone; tests use fake models | [0008](adr/0008-llm-via-openai-compatible-api.md) |
| A7 | Token with user id, role and department | Token with user id and **token version**; user reloaded on every request | Role changes, logout and suspension take effect immediately | [0009](adr/0009-session-tokens-with-version.md) |

## Behaviour and interfaces

| # | A1 design | As built | Why | ADR |
|---|---|---|---|---|
| B1 | Hidden post → `403 FORBIDDEN_AUDIENCE` | `404 NOT_FOUND`, identical to a missing post | A 403 confirms that a confidential post exists; 403 stays for actions on visible content | [0003](adr/0003-audience-rules-in-one-policy-module.md) |
| B2 | PoC errors as FastAPI's `{"detail": …}` | `{error_code, message, details}` everywhere, including validation | Matches the documented contract; one format for clients | — |
| B3 | Global `club_exec` role | Community role `admin`; campus roles student, faculty, moderator | Executive power belongs to one club, not the whole campus | [0003](adr/0003-audience-rules-in-one-policy-module.md) |
| B4 | One version number per draft | One version per field group (title, body, details) | With one number, people editing different parts conflict constantly | [0002](adr/0002-optimistic-concurrency-per-field.md) |
| B5 | `VERSION_OUTDATED` error event | `conflict` message / `409 VERSION_CONFLICT` with the current value and version | The client can offer "keep mine / use theirs" without another request | [0002](adr/0002-optimistic-concurrency-per-field.md) |
| B6 | `/ws/collaborate/{id}?token=…` | `/ws/drafts/{id}`, token in the first message, close codes 4401/4403/4404 | Tokens stay out of logs; close codes tell the client whether to reconnect | [0007](adr/0007-websocket-auth-in-first-message.md) |
| B7 | AI preview at `POST /api/posts/ai/preview` with free text | `POST /api/ai/pulsedigest` with a draft or post id; access checked first; only title and plain text sent | Guarantees the model only sees what the user may see | [0004](adr/0004-ai-isolation-and-output-checks.md) |
| B8 | AI timeout 3.0 s | 10 s (configurable) | Real hosted calls take about 3–8 s | [0004](adr/0004-ai-isolation-and-output-checks.md) |
| B9 | Heuristic fallback summary, `is_fallback: true` | Distinct errors (`AI_TIMEOUT`, `AI_UNAVAILABLE`, `AI_BAD_OUTPUT`, `AI_NOT_CONFIGURED`); the author writes the summary | The PoC heuristic invented dates | [0004](adr/0004-ai-isolation-and-output-checks.md) |
| B10 | AI output checked by the author only | Server checks first: schema, two plain sentences, venue/date/time must be in the text, unknown links removed, **server chooses the year** when none is written | In live testing Gemini answered 2027 for "December 15" on 1 Dec 2026 | [0004](adr/0004-ai-isolation-and-output-checks.md) |
| B11 | Appeal outcome "upheld / rejected" | `approved` (reinstated) / `rejected` (stays removed); decision at `POST /api/moderation/appeals/{id}/decision` | "Upheld" was ambiguous | — |
| B12 | "Public" and "campus" overlapping | `public` = also visible to signed-out visitors; `campus` = signed-in users | Gives the two tiers distinct meanings | [0003](adr/0003-audience-rules-in-one-policy-module.md) |

## Data model

| # | A1 ERD | As built (`backend/app/models.py`) | Why |
|---|---|---|---|
| D1 | `post.status` included `draft`; `DRAFT` table versioned as one | Drafts are their own table with three versioned field groups, `published_post_id` and `draft_coeditors`; posts are `published / quarantined / removed` | Drafts have co-editors and versions that posts do not need |
| D2 | No post history table | `post_revisions` stores the previous title and body on every edit | FR-PUB-03 needs an auditable history |
| D3 | `FLAG` had no status | `flags.status`: open / dismissed / upheld | Restoring a post dismisses its flags, so a restored post is not instantly re-quarantined |
| D4 | `COMMENT` had no status | `comments.status` + `removed_reason` | Removal by moderators keeps a trace (FR-ENG-03) |
| D5 | `USER` had role and department only | `is_suspended`, `suspension_reason`, `token_version` | Suspension (FR-MOD-04) and token revocation |
| D6 | `COMMUNITY` had no join rule | `join_policy`: open / invite_only | Department spaces must not be joinable by anyone, or their audience would mean nothing |
| D7 | `POST` had `ai_summary` only | `summary` + `summary_source` (ai / author), event date, time and venue as separate columns | The feed labels AI-assisted summaries; event parts are validated separately |
| D8 | `AUDIT_LOG` append-only by convention | Append-only enforced by SQLite triggers; `actor_id` null means "system" (automatic quarantine) | The guarantee holds even if application code has a bug |

## Requirements

| # | A1 requirement | Change | Why |
|---|---|---|---|
| R1 | FR-NOTIF-01 email notifications | Deferred; moderation status shown in the app | Needs SMTP, which a fresh clone cannot provide |
| R2 | NFR-PRIV-01 zero retention at the LLM provider | Not met on the Gemini free tier | Free access; acceptable only with fictional data (ADR-0008) |
| R3 | US-05.2 fallback summary | Clear error instead (B9) | Safer than a plausible wrong answer |
| R4 | US-02.1 `403 FORBIDDEN_AUDIENCE` | `404 NOT_FOUND` (B1) | Privacy |
| R5 | Fictional email domain unspecified | `@unipulse.example` | Reserved for documentation (RFC 2606) and accepted by email validation |
