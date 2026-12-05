# ADR-0002: Optimistic concurrency with one version per field group

- **Status:** Accepted. Updates A1 ADR-02.
- **Area:** real-time collaboration

## Context

Co-editors change a shared draft at the same time over `/ws/drafts/{id}`. A1 chose
optimistic concurrency with **one** integer version per draft, refusing stale patches with
`VERSION_OUTDATED`. While building it we saw that with one version, two people typing in
*different* fields (one in the title, one in the body) conflict on almost every keystroke.
The brief requires a simple rule for simultaneous edits, not character-level merging.

## Options considered

1. Pessimistic locks: one editor holds the draft. Simple, but blocks collaboration.
2. CRDTs or operational transforms (e.g. Yjs): merge character by character. This is the
   best experience, but adds a large dependency and new failure modes for little gain at
   announcement size.
3. One version per draft (A1).
4. **One version per field group** (`title`, `body`, `details`), each saved with a
   compare-and-swap.

## Decision

Option 4. Each update names the field and the `base_version` it was based on. The service
runs a single statement:

`UPDATE drafts SET <field>=?, <field>_version=<field>_version+1 WHERE id=? AND status='open' AND <field>_version=?`

If no row matches, it answers `conflict` (WebSocket) or `409 VERSION_CONFLICT` (REST) with
the current value and version. The same function serves both transports
(`app/services/drafts.py: apply_update`).

## Consequences

- **+** Editing different parts never conflicts; editing the same part never silently
  loses work. The client offers "keep mine / use theirs".
- **+** The compare-and-swap is atomic in the database, so it is correct even when two
  requests run at the same instant on different threads.
- **+** Reconnection is simple: offline edits are re-sent with their original base version
  and are accepted or refused by the same rule.
- **−** Two people typing in the same field at the same moment must resolve a conflict;
  there is no merge.
- **−** The client debounces sends (about 300 ms), so others see changes after a short pause
  in typing, not per keystroke.
