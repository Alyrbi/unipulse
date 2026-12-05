# ADR-0003: All access rules in one policy module; hidden content answers 404

- **Status:** Accepted. Updates A1 ADR-03.
- **Area:** audience and role control

## Context

Audience privacy was A1's top architectural driver. A1 chose application-layer scoping (a
repository and an "audience guard" middleware) over PostgreSQL row-level security. It
also answered a hidden post with `403 FORBIDDEN_AUDIENCE`. In the first release, the same
rules must hold on three paths: REST, the WebSocket channel and the AI feature. They must
also survive requests edited by hand.

## Options considered

1. Database row-level security: not available in SQLite (ADR-0005), and hard to test.
2. Rules spread across each router.
3. **One policy module** that every path calls, plus SQL filters derived from the same
   rules for list queries.

For the answer to a forbidden read: **403**, which reveals that the item exists, or **404**,
identical to a missing item.

## Decision

Option 3, with 404 for reads.
- `app/policies.py` holds every rule:
  - who can see a post (`can_view_post`, with `visible_posts_clause` as its SQL twin for feeds);
  - who can publish where (`check_can_publish`);
  - who can edit, interact, remove comments, and access or manage drafts.
- Loaders such as `get_visible_post` and `get_accessible_draft` raise **404** for anything
  the caller may not see. **403** is used only for actions on content the caller *can* see.
- Identity always comes from the token. Any `author_id` or role in a request body is ignored.

## Consequences

- **+** One place to read, review and test. `test_visibility_matrix` checks every audience
  against every kind of viewer on the single-post, feed and comment endpoints.
- **+** The WebSocket channel (`allowed_user_ids`) and PulseDigest use the same loaders, so
  they cannot leak more than REST does.
- **+** A 404 never confirms that a confidential post exists.
- **−** Any new query that bypasses the loaders could leak data. Mitigation: routers never
  query posts or drafts directly, and new endpoints are added to the access tests.
- **−** The frontend cannot tell "missing" from "hidden". The page says "does not exist
  or you do not have access".
