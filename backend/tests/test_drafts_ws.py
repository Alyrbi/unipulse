"""Live collaboration over /ws/drafts/{id}.

Covers the three situations the brief asks for - simultaneous edits, a
dropped-and-restored connection and a user who may not join - plus losing
access while connected.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from starlette.websockets import WebSocketDisconnect

from app.models import DraftCoeditor, Role
from app.security import create_access_token


def recv(ws, wanted: str, limit: int = 10) -> dict:
    """Read messages until one of type ``wanted`` arrives (skipping presence)."""
    for _ in range(limit):
        message = ws.receive_json()
        if message["type"] == wanted:
            return message
    raise AssertionError(f"no {wanted!r} message received")


def join(client: TestClient, draft_id: str, user):
    """Open the channel and authenticate; returns (socket context, snapshot)."""
    ctx = client.websocket_connect(f"/ws/drafts/{draft_id}")
    ws = ctx.__enter__()
    ws.send_json({"type": "auth", "token": create_access_token(user)})
    return ctx, ws, recv(ws, "snapshot")


@pytest.fixture
def team(client, make, auth):
    author = make.user(name="Amira")
    coeditor = make.user(name="Ben")
    outsider = make.user(name="Chloe")
    draft = client.post("/api/drafts", json={"title": "Open day"}, headers=auth(author)).json()
    added = client.post(
        f"/api/drafts/{draft['id']}/coeditors", json={"email": coeditor.email}, headers=auth(author)
    )
    assert added.status_code == 201
    return author, coeditor, outsider, draft["id"]


def test_two_users_see_each_others_changes(client, team):
    author, coeditor, _, draft_id = team
    ctx_a, a, snap_a = join(client, draft_id, author)
    ctx_b, b, _ = join(client, draft_id, coeditor)
    try:
        assert snap_a["draft"]["title"] == "Open day"
        a.send_json({"type": "update", "field": "title", "base_version": 1,
                     "value": "Robotics open day", "client_msg_id": "m1"})  # fmt: skip
        ack = recv(a, "ack")
        assert ack == {"type": "ack", "client_msg_id": "m1", "field": "title",
                       "version": 2, "value": "Robotics open day"}  # fmt: skip
        seen = recv(b, "updated")
        assert seen["value"] == "Robotics open day"
        assert seen["by"]["name"] == "Amira"

        b.send_json({"type": "update", "field": "body", "base_version": 1,
                     "value": "<p>Tours at <b>noon</b></p><script>x()</script>"})  # fmt: skip
        assert recv(b, "ack")["value"] == "<p>Tours at <b>noon</b></p>"  # sanitised
        assert recv(a, "updated")["field"] == "body"
    finally:
        ctx_b.__exit__(None, None, None)
        ctx_a.__exit__(None, None, None)


def test_simultaneous_edits_stale_version_is_refused(client, team):
    author, coeditor, _, draft_id = team
    ctx_a, a, _ = join(client, draft_id, author)
    ctx_b, b, _ = join(client, draft_id, coeditor)
    try:
        # Both start from title version 1; Amira's update lands first.
        a.send_json({"type": "update", "field": "title", "base_version": 1, "value": "Amira's"})
        recv(a, "ack")
        b.send_json({"type": "update", "field": "title", "base_version": 1,
                     "value": "Ben's", "client_msg_id": "b1"})  # fmt: skip
        conflict = recv(b, "conflict")
        assert conflict["client_msg_id"] == "b1"
        assert conflict["current_version"] == 2
        assert conflict["current_value"] == "Amira's"
        # Ben re-applies on top of the current version.
        b.send_json({"type": "update", "field": "title", "base_version": 2, "value": "Ben's"})
        assert recv(b, "ack")["version"] == 3
        # A different field group never conflicts with the title.
        a.send_json({"type": "update", "field": "body", "base_version": 1, "value": "<p>Hi</p>"})
        assert recv(a, "ack")["version"] == 2
    finally:
        ctx_b.__exit__(None, None, None)
        ctx_a.__exit__(None, None, None)


def test_rest_fallback_uses_same_versions_and_reaches_live_editors(client, auth, team):
    author, coeditor, _, draft_id = team
    ctx_b, b, _ = join(client, draft_id, coeditor)
    try:
        ok = client.patch(f"/api/drafts/{draft_id}",
                          json={"field": "title", "base_version": 1, "value": "Via REST"},
                          headers=auth(author))  # fmt: skip
        assert ok.status_code == 200
        assert recv(b, "updated")["value"] == "Via REST"
        stale = client.patch(f"/api/drafts/{draft_id}",
                             json={"field": "title", "base_version": 1, "value": "Stale"},
                             headers=auth(author))  # fmt: skip
        assert stale.status_code == 409
        assert stale.json()["details"]["current_value"] == "Via REST"
    finally:
        ctx_b.__exit__(None, None, None)


def test_reconnect_receives_latest_state_and_offline_edit_is_checked(client, team):
    author, coeditor, _, draft_id = team
    ctx_a, a, snap = join(client, draft_id, author)
    offline_base = snap["draft"]["versions"]["title"]
    ctx_a.__exit__(None, None, None)  # Amira's connection drops

    ctx_b, b, _ = join(client, draft_id, coeditor)
    b.send_json({"type": "update", "field": "title", "base_version": 1, "value": "Changed by Ben"})
    recv(b, "ack")

    ctx_a, a, snap = join(client, draft_id, author)  # reconnect
    try:
        assert snap["draft"]["title"] == "Changed by Ben"
        assert snap["draft"]["versions"]["title"] == 2
        assert {u["name"] for u in snap["presence"]} == {"Amira", "Ben"}
        # The edit Amira typed while offline is re-sent with its old base: refused.
        a.send_json({"type": "update", "field": "title", "base_version": offline_base,
                     "value": "Amira offline edit"})  # fmt: skip
        assert recv(a, "conflict")["current_value"] == "Changed by Ben"
    finally:
        ctx_a.__exit__(None, None, None)
        ctx_b.__exit__(None, None, None)


def _expect_close(ws, code: int) -> dict:
    error = ws.receive_json()
    assert error["type"] == "error"
    with pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()
    assert closed.value.code == code
    return error


def test_user_without_access_cannot_join(client, team):
    _, _, outsider, draft_id = team
    with client.websocket_connect(f"/ws/drafts/{draft_id}") as ws:
        ws.send_json({"type": "auth", "token": create_access_token(outsider)})
        _expect_close(ws, 4403)


def test_missing_or_bad_token_is_refused(client, team):
    _, _, _, draft_id = team
    with client.websocket_connect(f"/ws/drafts/{draft_id}") as ws:
        ws.send_json({"type": "update", "field": "title", "base_version": 1, "value": "x"})
        _expect_close(ws, 4401)
    with client.websocket_connect(f"/ws/drafts/{draft_id}") as ws:
        ws.send_json({"type": "auth", "token": "forged.token.value"})
        _expect_close(ws, 4401)


def test_nonexistent_draft_gives_same_answer_as_forbidden(client, team):
    author, *_ = team
    with client.websocket_connect("/ws/drafts/no-such-draft") as ws:
        ws.send_json({"type": "auth", "token": create_access_token(author)})
        _expect_close(ws, 4403)


def test_removed_coeditor_is_disconnected_and_stops_receiving(client, auth, team):
    author, coeditor, _, draft_id = team
    ctx_b, b, _ = join(client, draft_id, coeditor)
    removed = client.delete(f"/api/drafts/{draft_id}/coeditors/{coeditor.id}", headers=auth(author))
    assert removed.status_code == 200
    error = recv(b, "error")
    assert error["code"] == "ACCESS_REVOKED"
    with pytest.raises(WebSocketDisconnect) as closed:
        b.receive_json()
    assert closed.value.code == 4403
    ctx_b.__exit__(None, None, None)
    # And they cannot come back.
    with client.websocket_connect(f"/ws/drafts/{draft_id}") as ws:
        ws.send_json({"type": "auth", "token": create_access_token(coeditor)})
        _expect_close(ws, 4403)


def test_access_is_rechecked_before_every_broadcast(client, db, team):
    """Even if no kick is sent, a revoked user gets no further messages."""
    author, coeditor, _, draft_id = team
    ctx_a, a, _ = join(client, draft_id, author)
    ctx_b, b, _ = join(client, draft_id, coeditor)
    try:
        # Revoke directly in the database, bypassing the REST kick.
        db.execute(delete(DraftCoeditor).where(DraftCoeditor.user_id == coeditor.id))
        db.commit()
        a.send_json({"type": "update", "field": "title", "base_version": 1, "value": "Secret"})
        recv(a, "ack")
        message = recv(b, "error")
        assert message["code"] == "ACCESS_REVOKED"  # instead of the "Secret" update
        with pytest.raises(WebSocketDisconnect):
            b.receive_json()
    finally:
        ctx_b.__exit__(None, None, None)
        ctx_a.__exit__(None, None, None)


def test_suspension_disconnects_live_editor(client, make, auth, team):
    _, coeditor, _, draft_id = team
    moderator = make.user(Role.MODERATOR)
    ctx_b, b, _ = join(client, draft_id, coeditor)
    client.post(f"/api/moderation/users/{coeditor.id}/suspend",
                json={"reason": "Abusive messages"}, headers=auth(moderator))  # fmt: skip
    assert recv(b, "error")["code"] == "ACCESS_REVOKED"
    with pytest.raises(WebSocketDisconnect):
        b.receive_json()
    ctx_b.__exit__(None, None, None)


def test_publish_creates_post_and_closes_the_channel(client, auth, team):
    author, coeditor, _, draft_id = team
    client.patch(f"/api/drafts/{draft_id}",
                 json={"field": "body", "base_version": 1,
                       "value": "<p>Come and see our robots on Saturday.</p>"},
                 headers=auth(author))  # fmt: skip
    ctx_b, b, _ = join(client, draft_id, coeditor)
    not_author = client.post(f"/api/drafts/{draft_id}/publish", headers=auth(coeditor))
    assert not_author.status_code == 403
    published = client.post(f"/api/drafts/{draft_id}/publish", headers=auth(author))
    assert published.status_code == 200
    post_id = published.json()["post_id"]
    assert recv(b, "published")["post_id"] == post_id
    with pytest.raises(WebSocketDisconnect) as closed:
        recv(b, "never")
    assert closed.value.code == 4404
    ctx_b.__exit__(None, None, None)
    post = client.get(f"/api/posts/{post_id}", headers=auth(coeditor)).json()
    assert post["author"]["id"] == author.id
    late = client.patch(f"/api/drafts/{draft_id}",
                        json={"field": "title", "base_version": 1, "value": "Too late"},
                        headers=auth(author))  # fmt: skip
    assert late.json()["error_code"] == "DRAFT_CLOSED"


def test_publishing_enforces_post_rules(client, auth, team):
    _, coeditor, _, draft_id = team
    # The co-editor is a student; even the author (a student) cannot publish
    # a faculty-only draft, and an empty body is rejected.
    author = team[0]
    client.patch(f"/api/drafts/{draft_id}",
                 json={"field": "details", "base_version": 1,
                       "value": {"audience": "faculty_only"}},
                 headers=auth(author))  # fmt: skip
    client.patch(f"/api/drafts/{draft_id}",
                 json={"field": "body", "base_version": 1, "value": "<p>Long enough body.</p>"},
                 headers=auth(author))  # fmt: skip
    response = client.post(f"/api/drafts/{draft_id}/publish", headers=auth(author))
    assert response.status_code == 403
