# ADR-0009: Signed session tokens with a revocation counter

- **Status:** Accepted (new). Refines A1 FR-ID-01/02.
- **Area:** identity

## Context

A1 planned signed tokens carrying `user_id`, `role` and `department`, validated without
contacting the identity provider. With claims in the token, a role change or suspension
would not take effect until the token expired. The brief also requires that a user who
loses access while connected stops receiving messages.

## Options considered

1. Self-contained JWT with role claims (A1): fast, but cannot be revoked.
2. Server-side session table: revocable, but an extra lookup and a table to clean up.
3. **JWT with only the user id and a `token_version`**, with the user row reloaded on every
   request.

## Decision

Option 3 (`app/security.py`, `app/deps.py`).
- Tokens are HS256 JWTs signed with `JWT_SECRET`. They hold `sub` (user id), `ver`
  (token version) and an expiry of 8 h.
- Each request loads the user and checks that `ver` equals `users.token_version` and that
  the account is not suspended.
- Logout and suspension increment `token_version`, which invalidates every earlier token at
  once.
- Passwords are stored only as Argon2id hashes. Login runs a hash check even for unknown
  emails, so its timing doesn't reveal whether an account exists, and attempts are rate-limited.

## Consequences

- **+** Role changes, suspensions and logouts apply on the next request. The WebSocket
  channel re-checks the same fields on every update and before every broadcast.
- **+** No session table to maintain.
- **−** One primary-key lookup per request. This is negligible with SQLite at this scale.
- **−** Logout signs the user out on every device, because all tokens share one counter.
