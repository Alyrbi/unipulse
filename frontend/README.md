# UniPulse frontend

React 19 + TypeScript single-page app, built with Vite. Rich text is written with Tiptap.
Install and run it as described in the [root README](../README.md); this file explains how
the code is organised.

## Layout

```
src/
  main.tsx                   entry: router + AuthProvider
  App.tsx                    routes, header/navigation, route guards (signed in / moderator)
  index.css                  all styles (colours chosen for WCAG AA contrast)
  api/
    client.ts                fetch wrapper: adds the Bearer token, turns error bodies into ApiError
    types.ts                 TypeScript mirror of the backend's response models
  auth/
    AuthContext.tsx          signed-in user, login/logout; token kept in sessionStorage (per tab)
  realtime/
    useDraftChannel.ts       live co-editing over /ws/drafts/{id}
  components/
    RichTextEditor.tsx       Tiptap editor + toolbar (headings, lists, bold, links ...)
    RichTextView.tsx         displays stored HTML, sanitised again with DOMPurify
    PulseDigestPanel.tsx     AI suggestion: request, edit, show removed details, Accept
    PostCard.tsx             post in a list: summary, event badge, counts
    ui.tsx                   small shared pieces: banners, badges, tag input
  lib/
    format.ts, links.ts      date/event formatting, tag parsing, allowed-link check
  pages/                     one file per screen (see below)
vite.config.ts               dev server on :5173, proxies /api and /ws to the backend
```

## Where each feature lives

| Screen / feature                                                         | File                                                        |
| ------------------------------------------------------------------------ | ----------------------------------------------------------- |
| Sign in (with demo-account shortcuts)                                    | `pages/LoginPage.tsx`                                       |
| Feed with filters (audience, community, events, tag, search)             | `pages/FeedPage.tsx`                                        |
| Post page: rich text, RSVP, comments, report, delete, appeal             | `pages/PostPage.tsx`                                        |
| New / edit post (+ PulseDigest when editing)                             | `pages/PostEditorPage.tsx`                                  |
| Communities list, join/leave, create                                     | `pages/CommunitiesPage.tsx`                                 |
| Community page: posts, members, admin tools                              | `pages/CommunityPage.tsx`                                   |
| Shared drafts list                                                       | `pages/DraftsPage.tsx`                                      |
| Live draft editor: presence, field state, conflicts, co-editors, publish | `pages/DraftEditorPage.tsx` + `realtime/useDraftChannel.ts` |
| My posts (including quarantined/removed)                                 | `pages/MyPostsPage.tsx`                                     |
| Moderation: flagged posts, appeals, users, audit log                     | `pages/ModerationPage.tsx`                                  |

## How live editing works in the client

`useDraftChannel` (fully commented in the file; protocol in
[docs/websocket.md](../docs/websocket.md)):

1. It opens the socket and sends the token as the first message, then fills the form from
   the `snapshot`.
2. Edits are sent about 300 ms after typing pauses, one message in flight per field, with
   the version they were based on.
3. Another person's update to a field you are not editing replaces your copy. If you _are_
   editing it, or the server answers `conflict`, the field is paused and the page shows
   **Keep mine / Use theirs**.
4. On an unexpected close it reconnects with backoff (1–15 s) and re-sends offline edits
   with their original base version. Close codes 4401, 4403 and 4404 stop it for good.

The browser never sees an API key. It only holds the user's session token, and the AI is
called only through the backend.

## Configuration

The only setting is the backend address for the dev-server proxy, `UNIPULSE_BACKEND`
(default `http://127.0.0.1:8000`). Copy [.env.example](.env.example) to `.env` to change it.

## Code quality

```bash
npm run lint          # oxlint (React, TypeScript, accessibility rules), warnings fail
npm run typecheck     # tsc, strict mode
npm run format:check  # Prettier
npm run format        # apply Prettier
npm run build         # production build into dist/
```

There are no automated frontend tests yet (see "Known defects and limitations" in
[docs/requirements-status.md](../docs/requirements-status.md)). The behaviour is covered by
backend tests and the demonstration steps.
