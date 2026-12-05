# Access rules

Implemented in [backend/app/policies.py](../backend/app/policies.py). The REST API, the
WebSocket channel and the AI feature all call these functions. The test
[test_access_control.py](../backend/tests/test_access_control.py) checks the matrix below
on the single-post, feed and comment endpoints.

## Roles

- **Campus role** (one per user): `student`, `faculty`, `moderator`.
- **Community role** (per community): `admin` or `member`. Club executives are community
  admins.

Identity always comes from the session token; any `author_id` or role in a request body is
ignored.

## Who can see a published post

| Audience | Anonymous | Signed-in student | Community member | Faculty | Moderator |
|---|---|---|---|---|---|
| `public` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `campus` | — | ✅ | ✅ | ✅ | ✅ |
| `community` | — | — | ✅ (that community) | only if a member | only if a member |
| `faculty_only` | — | — | — | ✅ | — |

- Authors always see their own posts.
- **Quarantined and removed** posts are visible only to their author and to moderators.
- Moderators can also open any post that is **under moderation** (open flags), because
  they cannot judge content they cannot read. Otherwise they follow the normal rules.
- Anything you may not see answers **404**, exactly like a post that does not exist.

## Who can publish where

| Action | Allowed for |
|---|---|
| Post to `campus` | any signed-in user |
| Attach a post to a community | members of that community |
| Post to `community` | members (a community is required) |
| Post to `public` (visible off campus) | faculty, or admins of the attached community |
| Post to `faculty_only` | faculty |

The same rules apply when an author changes a post's audience, and when a draft is
published.

## Other actions

| Action | Allowed for |
|---|---|
| Edit a post | its author (not after a moderator removed it) |
| Delete a post | its author or a moderator |
| Comment, RSVP, flag | users who can see the post, while it is published; you cannot flag your own post |
| Remove a comment | its author, a moderator, or an admin of the post's community |
| Create a community | faculty and moderators |
| Join | anyone, for open communities; invite-only communities need an admin to add you |
| Add, remove, promote members | community admins (the last admin cannot leave or be demoted) |
| See a community's member list | its members |
| Open a draft / join its live channel | its author and invited co-editors |
| Invite or remove co-editors, publish, delete a draft | the draft's author |
| PulseDigest | your own drafts (as author or co-editor) and your own posts |
| Moderation queue, decisions, appeals, suspensions, audit log | moderators (they cannot decide appeals about their own posts) |
| Appeal | the post's author, within 7 days of the moderation decision |
