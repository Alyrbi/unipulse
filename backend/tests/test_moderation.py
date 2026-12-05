"""Flags, automatic quarantine, moderator decisions, appeals and the audit log."""

from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from app.models import AuditLog, Post, Role, utcnow


@pytest.fixture
def setup(make):
    author = make.user(name="Author")
    reporters = [make.user(name=f"Reporter {i}") for i in range(3)]
    moderator = make.user(Role.MODERATOR, "Mod")
    post = make.post(author)
    return author, reporters, moderator, post


def _flag(client, auth, user, post_id, reason="spam"):
    return client.post(f"/api/posts/{post_id}/flags", json={"reason": reason}, headers=auth(user))


def test_third_distinct_flag_quarantines_and_hides_post(client, auth, setup):
    author, reporters, moderator, post = setup
    assert _flag(client, auth, reporters[0], post["id"]).json()["post_status"] == "published"
    assert _flag(client, auth, reporters[1], post["id"]).json()["post_status"] == "published"
    third = _flag(client, auth, reporters[2], post["id"])
    assert third.status_code == 201
    assert third.json()["post_status"] == "quarantined"

    feed = client.get("/api/posts", headers=auth(reporters[0])).json()["items"]
    assert post["id"] not in {p["id"] for p in feed}
    assert client.get(f"/api/posts/{post['id']}", headers=auth(reporters[0])).status_code == 404
    # The author and moderators still see it.
    assert (
        client.get(f"/api/posts/{post['id']}", headers=auth(author)).json()["status"]
        == "quarantined"
    )
    queue = client.get("/api/moderation/queue", headers=auth(moderator)).json()
    assert queue[0]["post"]["id"] == post["id"]
    assert queue[0]["open_flag_count"] == 3


def test_same_user_cannot_flag_twice_and_author_cannot_flag(client, auth, setup):
    author, reporters, _, post = setup
    assert _flag(client, auth, reporters[0], post["id"]).status_code == 201
    again = _flag(client, auth, reporters[0], post["id"])
    assert again.status_code == 409
    assert again.json()["error_code"] == "ALREADY_FLAGGED"
    assert _flag(client, auth, author, post["id"]).status_code == 403


def test_flag_requires_a_valid_reason(client, auth, setup):
    _, reporters, _, post = setup
    response = _flag(client, auth, reporters[0], post["id"], reason="i-just-dislike-it")
    assert response.status_code == 422


def _quarantine(client, auth, reporters, post_id):
    for reporter in reporters:
        _flag(client, auth, reporter, post_id)


def test_moderator_restore_publishes_again_and_dismisses_flags(client, auth, setup):
    _, reporters, moderator, post = setup
    _quarantine(client, auth, reporters, post["id"])
    restored = client.post(
        f"/api/moderation/posts/{post['id']}/restore",
        json={"note": "Not spam on review"},
        headers=auth(moderator),
    )
    assert restored.json()["status"] == "published"
    assert client.get("/api/moderation/queue", headers=auth(moderator)).json() == []


def test_appeal_flow_approve(client, auth, setup):
    author, reporters, moderator, post = setup
    _quarantine(client, auth, reporters, post["id"])
    appeal = client.post(
        f"/api/posts/{post['id']}/appeals",
        json={"justification": "This was a genuine club announcement, not spam."},
        headers=auth(author),
    )
    assert appeal.status_code == 201
    assert appeal.json()["status"] == "pending"
    duplicate = client.post(
        f"/api/posts/{post['id']}/appeals",
        json={"justification": "Please look again, it really was genuine."},
        headers=auth(author),
    )
    assert duplicate.json()["error_code"] == "APPEAL_PENDING"

    pending = client.get("/api/moderation/appeals", headers=auth(moderator)).json()
    assert [a["id"] for a in pending] == [appeal.json()["id"]]
    decided = client.post(
        f"/api/moderation/appeals/{appeal.json()['id']}/decision",
        json={"decision": "approve", "note": "Flags were mistaken."},
        headers=auth(moderator),
    )
    assert decided.json()["status"] == "approved"
    reader = client.get(f"/api/posts/{post['id']}", headers=auth(reporters[0]))
    assert reader.status_code == 200
    assert reader.json()["status"] == "published"


def test_rejected_appeal_removes_post_and_cannot_be_repeated(client, auth, setup):
    author, reporters, moderator, post = setup
    _quarantine(client, auth, reporters, post["id"])
    appeal = client.post(
        f"/api/posts/{post['id']}/appeals",
        json={"justification": "I think this was flagged by mistake."},
        headers=auth(author),
    ).json()
    client.post(
        f"/api/moderation/appeals/{appeal['id']}/decision",
        json={"decision": "reject", "note": "Clear spam."},
        headers=auth(moderator),
    )
    mine = client.get(f"/api/posts/{post['id']}", headers=auth(author)).json()
    assert mine["status"] == "removed"
    again = client.post(
        f"/api/posts/{post['id']}/appeals",
        json={"justification": "Second attempt at an appeal here."},
        headers=auth(author),
    )
    assert again.json()["error_code"] == "APPEAL_ALREADY_DECIDED"


def test_appeal_window_closes_after_seven_days(client, auth, setup, db):
    author, reporters, _, post = setup
    _quarantine(client, auth, reporters, post["id"])
    row = db.get(Post, post["id"])
    row.moderated_at = utcnow() - timedelta(days=8)
    db.commit()
    late = client.post(
        f"/api/posts/{post['id']}/appeals",
        json={"justification": "Sorry I am late with this appeal."},
        headers=auth(author),
    )
    assert late.status_code == 409
    assert late.json()["error_code"] == "APPEAL_WINDOW_CLOSED"


def test_only_the_author_can_appeal(client, auth, setup):
    _, reporters, moderator, post = setup
    _quarantine(client, auth, reporters, post["id"])
    response = client.post(
        f"/api/posts/{post['id']}/appeals",
        json={"justification": "Appealing someone else's post."},
        headers=auth(moderator),
    )
    assert response.status_code == 404


def test_moderation_actions_are_audited(client, auth, setup, db):
    _, reporters, moderator, post = setup
    _quarantine(client, auth, reporters, post["id"])
    client.post(
        f"/api/moderation/posts/{post['id']}/remove", json={"note": "Spam"}, headers=auth(moderator)
    )
    actions = [
        e["action"] for e in client.get("/api/moderation/audit-log", headers=auth(moderator)).json()
    ]
    assert {"flag.created", "post.auto_quarantined", "post.removed"} <= set(actions)


def test_audit_log_is_append_only_in_the_database(client, auth, setup, db):
    _, reporters, _, post = setup
    _flag(client, auth, reporters[0], post["id"])
    assert db.query(AuditLog).count() == 1
    with pytest.raises(DatabaseError, match="append-only"):
        db.execute(text("UPDATE audit_log SET action = 'tampered'"))
    db.rollback()
    with pytest.raises(DatabaseError, match="append-only"):
        db.execute(text("DELETE FROM audit_log"))
    db.rollback()


def test_can_appeal_flag_follows_the_appeal_rules(client, auth, setup):
    author, reporters, moderator, post = setup
    url = f"/api/posts/{post['id']}"
    assert client.get(url, headers=auth(author)).json()["can_appeal"] is False  # published
    _quarantine(client, auth, reporters, post["id"])
    assert client.get(url, headers=auth(author)).json()["can_appeal"] is True
    assert client.get(url, headers=auth(moderator)).json()["can_appeal"] is False  # not the author
    client.post(
        f"/api/posts/{post['id']}/appeals",
        json={"justification": "This was a genuine announcement."},
        headers=auth(author),
    )
    assert client.get(url, headers=auth(author)).json()["can_appeal"] is False  # pending
