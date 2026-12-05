# WebSocket API

UniPulse has one WebSocket channel, used for live co-editing of shared drafts. Everything
else is REST, specified in [openapi.json](openapi.json) (also browsable at
`http://127.0.0.1:8000/docs` while the backend runs).

| Channel | Purpose | Who may join |
|---|---|---|
| `/ws/drafts/{draft_id}` | Live co-editing of one draft | the draft's author and invited co-editors |

Code: [backend/app/realtime/](../backend/app/realtime/) (server) and
[frontend/src/realtime/useDraftChannel.ts](../frontend/src/realtime/useDraftChannel.ts)
(client). Tests: [backend/tests/test_drafts_ws.py](../backend/tests/test_drafts_ws.py).

## 1. Connecting and authenticating

1. Open `ws://<host>/ws/drafts/{draft_id}`, or `wss://` over HTTPS. In development the Vite
   server proxies `ws://localhost:5173/ws/...` to the backend on port 8000.
2. Within **5 seconds**, send the session token from `POST /api/auth/login` as the
   **first message**:

   ```json
   {"type": "auth", "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."}
   ```

   A browser cannot set an `Authorization` header on a WebSocket. We send the token in
   the first message instead of a `?token=` query parameter, so it never appears in
   server or proxy access logs.
3. If the token is valid and the user may open the draft, the server replies with a
   `snapshot` (section 3) and tells everyone in the room about the new presence.
   Otherwise it sends an `error` and closes the connection (section 5).

```text
client                                   server
  | -- WebSocket upgrade ----------------> |
  | -- {"type":"auth","token":...} ------> |  check token, user and draft access
  | <------------- {"type":"snapshot",...} |
  | <------------- {"type":"presence",...} |  (sent to everyone in the room)
  | -- {"type":"update",...} ------------> |  compare-and-swap in the database
  | <------------------ {"type":"ack",...} |  to the sender
  |                                        |  {"type":"updated",...} to the others
```

Every message, in both directions, is one JSON object with a `type` field.

## 2. Client → server messages

### `auth`: must be first

```json
{"type": "auth", "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."}
```

### `update`: save one field group

A draft has three independently versioned field groups: `title` (string), `body`
(rich-text HTML) and `details` (an object). `base_version` is the version the client's
edit was based on, as last seen in a `snapshot`, `ack` or `updated`. `client_msg_id` is
any string; it is echoed back so the client can match replies.

```json
{"type": "update", "field": "title", "base_version": 3,
 "value": "Robotics open day 2026", "client_msg_id": "c1"}
```
```json
{"type": "update", "field": "body", "base_version": 5,
 "value": "<p>Tours at <strong>noon</strong>.</p>", "client_msg_id": "c2"}
```
```json
{"type": "update", "field": "details", "base_version": 2, "client_msg_id": "c3",
 "value": {"audience": "community", "community_id": "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d",
           "tags": ["open-day"], "is_event": true, "event_date": "2026-12-15",
           "event_time": "13:00", "event_venue": "Engineering Atrium",
           "summary": null, "summary_source": null}}
```

Validation is the same as for `PATCH /api/drafts/{id}`:
- `title` has at most 120 characters.
- `body` is cleaned by the HTML sanitiser and has at most 5,000 characters of text.
- `details` must match the `DraftDetails` schema in the OpenAPI document.

### `focus`: say which field you are editing

```json
{"type": "focus", "field": "body"}
```
```json
{"type": "focus", "field": null}
```

### `ping`: keep-alive

```json
{"type": "ping"}
```

## 3. Server → client messages

### `snapshot`: full state

Sent after a successful `auth`, which includes every reconnect. `draft` has the same shape
as `GET /api/drafts/{id}`.

```json
{"type": "snapshot",
 "draft": {
   "id": "e0c2d40a-aecb-4e1b-b6c4-2f7ebfaa596d",
   "author": {"id": "1c2d…", "name": "Amira Khan", "role": "student", "department": "Computer Science"},
   "status": "open",
   "title": "Robotics open day",
   "body_html": "<p>The Robotics Society open day returns!</p>",
   "details": {"audience": "campus", "community_id": "9a8b…", "tags": ["open-day"],
               "is_event": false, "event_date": null, "event_time": null,
               "event_venue": null, "summary": null, "summary_source": null},
   "versions": {"title": 3, "body": 5, "details": 2},
   "coeditors": [{"id": "5f6e…", "name": "Ben Ortiz", "role": "student", "department": "Mechanical Engineering"}],
   "published_post_id": null,
   "updated_at": "2026-12-02T10:15:00Z",
   "can_manage": true},
 "presence": [{"id": "1c2d…", "name": "Amira Khan", "editing": null}]}
```

### `ack`: your update was saved

Sent only to the sender. `value` is the stored value, which can differ from what was sent
because the HTML is cleaned.

```json
{"type": "ack", "client_msg_id": "c1", "field": "title", "version": 4,
 "value": "Robotics open day 2026"}
```

### `updated`: someone else's update was saved

Sent to everyone else in the room, including saves made through
`PATCH /api/drafts/{id}`.

```json
{"type": "updated", "field": "title", "version": 4, "value": "Robotics open day 2026",
 "by": {"id": "1c2d…", "name": "Amira Khan"}}
```

### `conflict`: your update was based on an old version

Sent only to the sender. Nothing was saved. The message carries the current value and
version, so the client can offer "keep mine" (re-send with `base_version = current_version`)
or "use theirs".

```json
{"type": "conflict", "client_msg_id": "c7", "field": "title",
 "current_version": 4, "current_value": "Robotics open day 2026"}
```

### `presence`: who is here

```json
{"type": "presence", "users": [
  {"id": "1c2d…", "name": "Amira Khan", "editing": "title"},
  {"id": "5f6e…", "name": "Ben Ortiz", "editing": null}]}
```

### `coeditors`: the co-editor list changed

```json
{"type": "coeditors", "coeditors": [
  {"id": "5f6e…", "name": "Ben Ortiz", "role": "student", "department": "Mechanical Engineering"}]}
```

### `published` / `deleted`: the draft is closed

The server sends one of these to everyone in the room, then closes each socket with code 4404.

```json
{"type": "published", "post_id": "3f2b8c1e-6d4a-4f7e-9a1b-2c3d4e5f6a7b",
 "message": "The draft was published."}
```
```json
{"type": "deleted", "message": "The author deleted this draft."}
```

### `pong`

```json
{"type": "pong"}
```

### `error`

See section 4.

## 4. Error formats

### REST

Every REST error, including validation errors, has this body:

```json
{"error_code": "NOT_FOUND", "message": "Post not found.", "details": {}}
```

| HTTP | `error_code` examples | Meaning |
|---|---|---|
| 401 | `UNAUTHORIZED`, `INVALID_CREDENTIALS` | No, invalid, expired or signed-out token; wrong password |
| 403 | `FORBIDDEN`, `ACCOUNT_SUSPENDED` | Role or ownership rule; suspended account |
| 404 | `NOT_FOUND` | Missing **or not visible to you** (same answer) |
| 409 | `VERSION_CONFLICT`, `DRAFT_CLOSED`, `ALREADY_FLAGGED`, `APPEAL_PENDING`, `LAST_ADMIN`, … | Conflicts with the current state |
| 422 | `VALIDATION_ERROR`, `TEXT_TOO_SHORT` | Invalid input; `details.fields` lists each problem |
| 429 | `RATE_LIMITED` | Too many sign-in or AI requests |
| 502 / 503 / 504 | `AI_BAD_OUTPUT` / `AI_NOT_CONFIGURED`, `AI_UNAVAILABLE` / `AI_TIMEOUT` | PulseDigest problems only |
| 500 | `INTERNAL_ERROR` | Unexpected failure (no internal details are leaked) |

Validation example:

```json
{"error_code": "VALIDATION_ERROR", "message": "The request is invalid.",
 "details": {"fields": [{"field": "title", "message": "String should have at least 3 characters"}]}}
```

Version-conflict example (`PATCH /api/drafts/{id}`):

```json
{"error_code": "VERSION_CONFLICT",
 "message": "Someone else changed the title first. Review their version and re-apply.",
 "details": {"field": "title", "current_version": 4, "current_value": "Robotics open day 2026"}}
```

### WebSocket

Errors that do not end the connection arrive as an `error` message. `client_msg_id` is
present when the error answers a specific `update`.

```json
{"type": "error", "code": "VALIDATION_ERROR", "client_msg_id": "c2",
 "message": "The title must be text of at most 120 characters.",
 "details": {"fields": [{"field": "title", "message": "The title must be text of at most 120 characters."}]}}
```

| `code` | When | Connection |
|---|---|---|
| `BAD_MESSAGE` | Not a JSON object, or unknown `type` | stays open |
| `VALIDATION_ERROR` | Invalid `update` (field name, value, version) | stays open |
| `DRAFT_CLOSED` | Update after the draft was published | stays open, then closes with 4404 |
| `SAVE_FAILED` | Database error; **the version did not change**, so retrying is safe | stays open |
| `UNAUTHORIZED` | First message missing, not `auth`, or an invalid token | closes with **4401** |
| `FORBIDDEN` | Not an editor, suspended, or no such draft (one answer for all three) | closes with **4403** |
| `ACCESS_REVOKED` | Removed as co-editor, suspended or signed out while connected | closes with **4403** (4401 for sign-out) |

### Close codes

| Code | Meaning | Should the client reconnect? |
|---|---|---|
| 1000 | Normal close (client left) | no |
| **4401** | Not authenticated or session ended | no: sign in again |
| **4403** | Not allowed to join, or access revoked | no |
| **4404** | Draft published or deleted | no |
| other (1006, …) | Network drop or server restart | **yes**, with backoff |

## 5. Behaviour

### Users acting at the same time

The rule is that **an update based on an old version is refused.**

- Each field group has its own version, so editing *different* groups never conflicts.
- The server saves with a single compare-and-swap statement:
  `UPDATE drafts SET title=?, title_version=title_version+1 WHERE id=? AND status='open' AND title_version=?`.
  If no row matches, someone else saved first, and the sender receives `conflict`. This
  holds even when two requests are handled at the same instant on different threads.
- The web client sends edits about 300 ms after typing stops, with one message in flight
  per field. If another person's change to the same field arrives while you have unsaved
  edits, the field pauses and shows **Use theirs / Keep mine**. Nothing is overwritten
  silently.

### A connection that drops and reconnects

- The client sends `ping` every 20 s. If nothing arrives for 45 s, it treats the socket as
  dead and reconnects. Uvicorn's protocol-level pings detect dead clients on the server
  side.
- After an unexpected close the client retries after 1, 2, 4 … up to 15 s, and immediately
  when the browser reports it is back online. Edits made meanwhile stay on screen, marked
  *Unsaved*.
- On reconnect the new `snapshot` replaces untouched fields. Offline edits are re-sent
  **with the version they were based on**: saved if nobody else changed that field,
  otherwise a `conflict`. Re-sends use the same base version, so they can never apply
  twice.

### A user who is not allowed to join

Their `auth` gets an `error` followed by close 4401 (bad or missing token) or 4403 (not an
editor, suspended, or no such draft). The 4403 answer is identical in all three cases, so
the channel cannot reveal which drafts exist.

### Losing access while connected

Live messages follow the same access rules as the REST API:

1. **Immediate kick:** removing a co-editor, suspending a user, or deleting or publishing
   the draft closes the affected sockets straight away.
2. **Re-check before every broadcast:** before sending to a room, the server asks the
   database who may still be there and closes any socket that is no longer allowed. Even
   a missed kick cannot leak content; `test_access_is_rechecked_before_every_broadcast`
   proves this by revoking access directly in the database.
3. **Re-check on every update:** each incoming `update` reloads the user, so a suspended
   or signed-out user cannot save, even for a moment.

## 6. Limits

- One backend process holds every connection. Running several processes would need a
  shared pub/sub service such as Redis (see ADR-0001).
- Edits are saved per field group, not per character: two people typing in the same
  field at the same moment get a conflict to resolve, rather than a merge.
