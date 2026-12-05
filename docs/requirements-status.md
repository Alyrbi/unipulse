# Requirements status and traceability

This file lists every Assignment 1 (A1) requirement and user story with its status in the
submitted release, and the evidence for it:

- a **test** in `backend/tests/` (run `uv run pytest` in `backend/`), written `file::test_name`;
- or a **demonstration step** (D1–D11, in [section 5](#5-demonstration-steps)).

| Status | Meaning |
|---|---|
| ✅ **Implemented** | as specified, or with a recorded change |
| 🟡 **Partly implemented** | the reason is given |
| ❌ **Dropped / deferred** | the reason is given |

Changes to the A1 design are explained in [changes-from-a1.md](changes-from-a1.md) and in
the [ADRs](adr/README.md).

## 1. Functional requirements

### Identity

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-ID-01 | Authenticate users and issue a signed token with user id, role and department | ✅ changed | Email + password (Argon2id), the stand-in for SSO that A1 deferred. The token carries the user id and token version; role and department are reloaded from the database on each request ([ADR-0009](adr/0009-session-tokens-with-version.md)). `test_auth.py::test_login_returns_token_and_profile`, `::test_passwords_are_stored_as_argon2id_hashes`; D1 |
| FR-ID-02 | Validate the token on every protected endpoint | ✅ | `test_openapi.py::test_every_endpoint_documents_role_and_errors` (every non-public endpoint requires the bearer scheme); `test_auth.py::test_requests_without_or_with_forged_token_are_rejected` |
| FR-ID-03 | Reject expired or forged tokens with 401 and an explicit code | ✅ | `test_auth.py::test_requests_without_or_with_forged_token_are_rejected`, `::test_logout_invalidates_existing_tokens`, `::test_suspended_user_cannot_sign_in_or_use_old_token` |

### Communities

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-COMM-01 | Authorised users create club / department / interest communities | ✅ changed | Faculty and moderators create communities; club executives are community **admins** rather than a global role. `test_access_control.py::test_students_cannot_create_communities`; D2 |
| FR-COMM-02 | Search, join and leave; membership updates access | ✅ | `test_access_control.py::test_invite_only_community_cannot_be_joined_directly`, `::test_removed_member_loses_access_immediately`, `::test_non_admin_cannot_manage_members_and_members_list_is_private`; D2 |

### Publishing

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-PUB-01 | Rich-text posts; title 3–120, body 5–5,000 characters | ✅ changed | Stored as sanitised HTML, not Markdown ([ADR-0006](adr/0006-rich-text-as-sanitised-html.md)). `test_rich_text.py::test_formatting_survives_save_and_reload`, `::test_body_that_is_empty_after_cleaning_is_rejected`; D3 |
| FR-PUB-02 | Category labels, event flag, event metadata | ✅ | Tags cover categories. `test_access_control.py::test_rsvp_counts_and_event_only`; D3 |
| FR-PUB-03 | Edit posts with an auditable version history | 🟡 | Edits store the previous version, available from `GET /api/posts/{id}/revisions`; `test_access_control.py::test_only_author_can_edit_and_others_cannot_change_audience` checks the `edited` flag. **No screen lists old versions yet**; the post shows "edited". |
| FR-FEED-02 | Filter the feed by category / topic | ✅ | Filters for audience, community, tag, events only and search. `test_access_control.py::test_feed_filters_cannot_widen_access`; D9 |

### Audience control

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-AUD-01 | Mandatory audience per post | ✅ | Who may publish to each audience is also enforced. `test_access_control.py::test_publishing_rules` (9 cases); D3 |
| FR-AUD-02 | Feeds filtered by role and membership; direct access refused | ✅ changed | Hidden content answers **404**, not 403 ([ADR-0003](adr/0003-audience-rules-in-one-policy-module.md)). `test_access_control.py::test_visibility_matrix` (24 cases), `::test_hidden_post_looks_exactly_like_a_missing_one`, `::test_cannot_edit_or_delete_a_post_you_cannot_see`; D10 |

### Real-time collaboration

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-COL-01 | Co-editors edit a draft live over WebSockets | ✅ | `test_drafts_ws.py::test_two_users_see_each_others_changes`; D4 |
| FR-COL-02 | Optimistic concurrency with integer versions | ✅ changed | One version per field group ([ADR-0002](adr/0002-optimistic-concurrency-per-field.md)). `test_drafts_ws.py::test_simultaneous_edits_stale_version_is_refused` |
| FR-COL-03 | Stale patch refused; client gets the current state | ✅ changed | `conflict` message / `409 VERSION_CONFLICT` with the current value ([websocket.md](websocket.md)). `test_drafts_ws.py::test_simultaneous_edits_stale_version_is_refused`, `::test_rest_fallback_uses_same_versions_and_reaches_live_editors`, `::test_reconnect_receives_latest_state_and_offline_edit_is_checked`; D5 |

### Interaction

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-ENG-01 | Comments of 1–1,000 characters | ✅ | Plain text only. `test_access_control.py::test_comment_removal_rules`; D3 |
| FR-ENG-02 | RSVPs with attendee counts | ✅ | `test_access_control.py::test_rsvp_counts_and_event_only`; D3 |
| FR-ENG-03 | Moderators remove comments; reason in the audit log; author notified | 🟡 | Removal by moderators and community admins is audited (`test_access_control.py::test_comment_removal_rules`). **The author is not notified**, because notifications are deferred (FR-NOTIF-01). |

### Moderation

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-MOD-01 | Flag with a mandatory reason | ✅ | `test_moderation.py::test_flag_requires_a_valid_reason`, `::test_same_user_cannot_flag_twice_and_author_cannot_flag`; D7 |
| FR-MOD-02 | 3 distinct flags → quarantined, hidden, queued | ✅ | `test_moderation.py::test_third_distinct_flag_quarantines_and_hides_post`; D7 |
| FR-MOD-03 | Appeal within 7 days; immutable audit record | ✅ | `test_moderation.py::test_appeal_flow_approve`, `::test_appeal_window_closes_after_seven_days`, `::test_only_the_author_can_appeal`, `::test_audit_log_is_append_only_in_the_database`; D7 |
| FR-MOD-04 | Remove, restore, dismiss flags, suspend accounts | ✅ | `test_moderation.py::test_moderator_restore_publishes_again_and_dismisses_flags`, `::test_moderation_actions_are_audited`; `test_auth.py::test_suspended_user_cannot_sign_in_or_use_old_token`; `test_drafts_ws.py::test_suspension_disconnects_live_editor`; D7 |

### Notifications

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-NOTIF-01 | Email on quarantine, appeal outcome and event changes | ❌ deferred | Needs an SMTP service, which a fresh clone cannot run without extra setup. Authors see moderation status and appeal outcomes on **My posts** and on the post page instead (D7). |

### AI (PulseDigest)

| ID | Requirement (A1) | Status | Evidence / reason |
|---|---|---|---|
| FR-AI-01 | Extract date, time and venue plus a two-sentence summary | ✅ | `test_ai.py::test_good_answer_becomes_a_checked_suggestion`; checked live against Gemini (D8) |
| FR-AI-02 | Editable suggestion, saved only after explicit confirmation | ✅ | `test_ai.py::test_accepted_suggestion_is_saved_only_through_normal_validation`; D8 |
| (brief) | Send only data the user may see; check output; clear failures; timeouts | ✅ | `test_ai.py::test_model_is_never_called_for_a_user_without_access`, `::test_only_title_and_plain_body_are_sent_to_the_model`, `::test_ungrounded_details_are_removed_and_reported`, `::test_year_is_decided_by_the_server_when_the_text_has_none`, `::test_slow_model_times_out_with_a_clear_message`, `::test_unusable_output_is_reported_not_shown`, `::test_breaker_opens_after_repeated_failures`, `::test_not_configured_server_still_works_and_explains` |

## 2. Non-functional requirements

| ID | Target (A1) | Status | Evidence / reason |
|---|---|---|---|
| NFR-PERF-01 / NFR-SCAL-01 | REST p95 < 200 ms at 200 req/s; 1,000 concurrent users | 🟡 not verified | No load test was run. Locally, pages and API calls respond well under the target, but SQLite allows one writer and one process holds all WebSockets ([ADR-0001](adr/0001-modular-monolith-single-process.md), [ADR-0005](adr/0005-sqlite-for-the-first-release.md)), so the 1,000-user target is not claimed. The AI limit changed from 3 s to 10 s ([ADR-0004](adr/0004-ai-isolation-and-output-checks.md)). |
| NFR-AVAIL-01 | 99.9 % uptime over the semester | ❌ not applicable | The release runs locally from the README; there is no hosted deployment to measure. |
| NFR-RESIL-01 | Restart within 15 s; no loss of committed data | 🟡 | Committed transactions survive a restart (SQLite with WAL); live clients reconnect automatically and resend offline edits (`test_drafts_ws.py::test_reconnect_receives_latest_state_and_offline_edit_is_checked`, D6). There is **no process supervisor**, so restarting is manual. |
| NFR-SEC-01 | TLS 1.3; no secrets in the repo; Argon2id | 🟡 | No secrets in the repo (`.env` is git-ignored; [`.env.example`](../backend/.env.example) has placeholders only); Argon2id (`test_auth.py::test_passwords_are_stored_as_argon2id_hashes`). **TLS is not set up** for the local HTTP setup; a deployment would put it at a reverse proxy. |
| NFR-PRIV-01 | Only sanitised title and body sent to the LLM; 0-day retention; deletion within 30 days | 🟡 | Data minimisation: `test_ai.py::test_only_title_and_plain_body_are_sent_to_the_model`. **Zero retention is not met** on the Gemini free tier ([ADR-0008](adr/0008-llm-via-openai-compatible-api.md)); acceptable only with fictional data. Drafts and posts are deleted immediately when their author deletes them. |
| NFR-USAB-01 | WCAG 2.1 AA, keyboard navigation, 4.5:1 contrast | 🟡 | Labelled inputs, a keyboard-usable editor toolbar (`aria-pressed`), a skip link, visible focus outlines, live regions for status, and colours chosen for AA contrast. **Not audited** with an automated tool or a screen reader. |
| NFR-USAB-02 | Write, scope and publish an announcement in < 60 s | ✅ | New post → title, body, audience → Publish (D3); takes under a minute in the demo. Not timed with real users. |
| NFR-AUDIT-01 | Immutable audit records for moderation, kept 365 days | 🟡 | Every moderation action writes an audit record in the same transaction; triggers refuse UPDATE and DELETE (`test_moderation.py::test_moderation_actions_are_audited`, `::test_audit_log_is_append_only_in_the_database`). Records are kept indefinitely; **no 365-day retention job**. |

## 3. User stories and acceptance criteria

| Story | Acceptance criterion (A1) | Status | Evidence / reason |
|---|---|---|---|
| **US-01** Club executive co-authors an announcement | 1.1 Co-editor's screen updates within 500 ms | ✅ | `test_drafts_ws.py::test_two_users_see_each_others_changes`; D4. The browser sends 300 ms after typing pauses and the server forwards at once. Measured on 2 Dec 2026 (local machine, five edits through the real editor): **301–331 ms** from the edit to the other client receiving it. |
| | 1.2 Stale patch refused with the latest state | ✅ changed | Named `conflict` instead of `VERSION_OUTDATED`. `test_drafts_ws.py::test_simultaneous_edits_stale_version_is_refused`; D5 |
| **US-02** Department chair publishes a faculty-only notice | 2.1 A student's direct GET is refused | ✅ changed | **404 `NOT_FOUND`** instead of 403 `FORBIDDEN_AUDIENCE`, so the notice's existence is not revealed. `test_access_control.py::test_visibility_matrix`, `::test_hidden_post_looks_exactly_like_a_missing_one`; D10 |
| **US-03** Moderator gets abusive posts quarantined automatically | 3.1 Third unique flag → quarantined, hidden, queued | ✅ | `test_moderation.py::test_third_distinct_flag_quarantines_and_hides_post`; D7 |
| **US-04** Reader sees a two-sentence summary and event badge | 4.1 Summary, date badge and venue shown in the feed | ✅ | Feed cards show the summary (labelled *AI-assisted*) and the 📅 date · time · venue badge; D8 |
| **US-05** Author reviews the AI output; resilience | 5.1 Editable summary and event details; stored only after "Accept" | ✅ changed | Answer within the 10 s timeout, not 3 s. `test_ai.py::test_good_answer_becomes_a_checked_suggestion`, `::test_accepted_suggestion_is_saved_only_through_normal_validation`; D8 |
| | 5.2 Slow or failing provider → breaker trips, fallback summary, `is_fallback: true` | ✅ changed | The breaker trips as specified, but there is **no heuristic fallback summary**: the author gets a clear `AI_TIMEOUT` / `AI_UNAVAILABLE` message and writes the summary. The A1 heuristic invented dates ([ADR-0004](adr/0004-ai-isolation-and-output-checks.md)). `test_ai.py::test_slow_model_times_out_with_a_clear_message`, `::test_breaker_opens_after_repeated_failures` |
| **US-06** Author appeals a quarantine | 6.1 Appeal within 7 days → pending, queued, audited | ✅ | `test_moderation.py::test_appeal_flow_approve`, `::test_appeal_window_closes_after_seven_days`, `::test_can_appeal_flag_follows_the_appeal_rules`; D7 |
| | 6.2 Moderator approves → post published again | ✅ | `test_moderation.py::test_appeal_flow_approve`; rejection: `::test_rejected_appeal_removes_post_and_cannot_be_repeated`; D7 |

## 4. Known defects and limitations

| # | Limitation | Impact | Planned fix |
|---|---|---|---|
| L1 | One backend process; WebSocket rooms, rate limits and the AI breaker live in memory | No horizontal scaling; rate-limit counters reset on restart | Redis pub/sub and counters (ADR-0001) |
| L2 | SQLite, and no migration tool | One writer at a time; a schema change needs `seed --reset` | PostgreSQL + Alembic (ADR-0005) |
| L3 | No email notifications | Authors must check **My posts** for moderation outcomes | SMTP integration (FR-NOTIF-01) |
| L4 | Same-field edits conflict instead of merging | Two people typing in the same field at once must pick a version | Character-level merging (e.g. Yjs) if users need it |
| L5 | No screen for post revision history | History is only visible through the API | Revisions page |
| L6 | Suspensions never expire; one appeal per moderation decision | Moderators lift suspensions by hand | Suspension end date |
| L7 | AI date check understands English month names and numeric dates only; relative dates ("next Friday") are removed | Author enters such dates by hand | Locale-aware date parsing |
| L8 | Gemini free tier may keep prompts | Real data must not be used with the free tier | Paid tier or local model (settings only) |
| L9 | No Content-Security-Policy header; the session token is in `sessionStorage` | An XSS bug could read the token; mitigated by two sanitisers | Add CSP; consider HttpOnly cookies |
| L10 | Local setup uses HTTP, not TLS | Only suitable on localhost | TLS at a reverse proxy |
| L11 | Search and tag filters use SQL `LIKE` | Slower on large data; case-insensitive for ASCII only | Full-text index |
| L12 | The feed UI shows the first 50 matching posts (the API supports `limit`/`offset`) | Older posts need a filter or search | "Load more" button |
| L13 | Event date and time have no time zone (campus local time is assumed) | Ambiguous for remote readers | Store a time zone |
| L14 | No automated frontend tests | UI regressions are caught by manual demo steps only | Component tests (Vitest) |
| L15 | Comments, RSVPs and new posts are not pushed live | Readers reload to see new comments | Feed WebSocket channel |

## 5. Demonstration steps

Set up as in the [README](../README.md) with the demo data loaded (`uv run python -m app.seed`).
All accounts use the password `unipulse-demo`. Two browser tabs can be signed in as different
users.

| Step | What to do | Expected result |
|---|---|---|
| D1 | Sign in as `chloe@`, `lee@` and `zed@unipulse.example` in turn | Chloe and Lee see different feeds; Zed is refused (suspended) |
| D2 | As Chloe join *Robotics Society*, then try *Computer Science Department*; as `farah@` add Chloe to CS by email | Robotics join works; CS says invite-only; after Farah adds her, Chloe sees CS posts |
| D3 | As `amira@` create a post with a heading, list, bold text, a link and event details; publish; reload; comment and RSVP as `ben@` | Formatting survives the reload; comment and RSVP counts update |
| D4 | Tab 1 `amira@`, tab 2 `ben@`: open **Shared drafts → Robotics open day**; type in tab 1 | Tab 2 shows the change in under half a second; presence shows who is editing |
| D5 | Both tabs change the title at the same moment | The second editor sees a *Keep mine / Use theirs* banner; nothing is lost |
| D6 | Stop the backend while both tabs are open, type in both, start the backend | Both reconnect; untouched fields update; a clashing offline edit becomes a conflict |
| D7 | Report a post as `ben@`, `chloe@`, `eve@`; open **Moderation** as `sam@`; as the author open **My posts** and appeal | The post disappears after the third report; Sam sees it queued, decides the appeal, and the audit log lists each step |
| D8 | With an LLM key in `backend/.env`, open a draft and press **Suggest summary**, edit, **Accept**, publish | Suggestion within a few seconds; corrected or removed details are listed; the feed card shows the summary with *AI-assisted* and the event badge |
| D9 | Use the feed filters (audience, community, events only, tag, search) | Results narrow; hidden posts never appear |
| D10 | With a student token, `curl` a faculty-only post id, or `PATCH` it, or `POST` with `"audience":"faculty_only"` | 404, 404, 403 respectively |
| D11 | Amira removes Ben from the draft while Ben is connected | Ben's tab closes the editor with "removed" at once; rejoining is refused (4403) |
