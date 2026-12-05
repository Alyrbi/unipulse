# ADR-0007: WebSocket token in the first message; custom close codes

- **Status:** Accepted (new). Replaces `?token=` from the A1 interface contract.
- **Area:** real-time collaboration, security

## Context

A browser cannot send an `Authorization` header when it opens a WebSocket. A1 put the token
in the query string (`/ws/collaborate/{draft_id}?token=…`). Query strings are written to
server and proxy access logs, so tokens would leak into logs. The channel must also say
*why* it refuses or ends a connection, so the client knows whether to reconnect.

## Options considered

1. Token in the query string (A1).
2. Cookie-based sessions: the browser sends cookies with the upgrade request, but this
   needs CSRF protection and differs from how the REST API authenticates.
3. **Token in the first message**, with a short deadline.

## Decision

Option 3 (`app/realtime/drafts_ws.py`).
- The client opens `/ws/drafts/{draft_id}` and must send `{"type":"auth","token":…}` within 5 s.
- The server checks the token and draft access with the same functions as REST, then
  replies with `snapshot`.
- Refusals and revocations send an `error` message and close with a specific code:
  - **4401**: not authenticated; the client signs in again.
  - **4403**: not allowed, or access revoked; the client stops.
  - **4404**: the draft was published or deleted; the client stops.
  - Any other close means the network dropped; the client reconnects with backoff.

## Consequences

- **+** Tokens never appear in URLs or logs.
- **+** "Not an editor", "suspended" and "no such draft" all close with 4403, so the channel
  does not reveal which drafts exist.
- **+** The client's reconnect logic is a simple switch on the close code.
- **−** The server accepts the TCP/WebSocket connection before it knows who the user is.
  The 5 s deadline and immediate close limit the cost of idle unauthenticated sockets.
