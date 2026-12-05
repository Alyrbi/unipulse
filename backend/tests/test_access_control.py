"""Audience and role rules, including requests edited by hand (curl/devtools).

The matrix test checks every audience against every kind of viewer on the
single-post endpoint, the feed and the comment endpoint, so the three cannot
disagree.
"""

import pytest

from app.models import Audience, JoinPolicy, Role


@pytest.fixture
def world(make):
    """Users in every relevant position relative to one community."""
    author = make.user(Role.FACULTY, "Author")
    member = make.user(Role.STUDENT, "Member")
    outsider = make.user(Role.STUDENT, "Outsider")
    faculty = make.user(Role.FACULTY, "Other Faculty")
    moderator = make.user(Role.MODERATOR, "Moderator")
    community = make.community(author, members=(member,))
    return {
        "author": author, "member": member, "outsider": outsider, "faculty": faculty,
        "moderator": moderator, "community": community,
    }  # fmt: skip


# viewer -> {audience: can see?}; None viewer = anonymous
MATRIX = {
    None: {"public": True, "campus": False, "community": False, "faculty_only": False},
    "outsider": {"public": True, "campus": True, "community": False, "faculty_only": False},
    "member": {"public": True, "campus": True, "community": True, "faculty_only": False},
    "faculty": {"public": True, "campus": True, "community": False, "faculty_only": True},
    "moderator": {"public": True, "campus": True, "community": False, "faculty_only": False},
    "author": {"public": True, "campus": True, "community": True, "faculty_only": True},
}


@pytest.mark.parametrize("viewer", list(MATRIX))
@pytest.mark.parametrize("audience", ["public", "campus", "community", "faculty_only"])
def test_visibility_matrix(client, make, auth, world, viewer, audience):
    post = make.post(world["author"], Audience(audience), world["community"])
    headers = auth(world[viewer]) if viewer else {}
    allowed = MATRIX[viewer][audience]

    single = client.get(f"/api/posts/{post['id']}", headers=headers)
    feed_ids = {p["id"] for p in client.get("/api/posts", headers=headers).json()["items"]}
    comments = client.get(f"/api/posts/{post['id']}/comments", headers=headers)

    assert single.status_code == (200 if allowed else 404)
    assert (post["id"] in feed_ids) is allowed
    assert comments.status_code == (200 if allowed else 404)


def test_hidden_post_looks_exactly_like_a_missing_one(client, auth, make, world):
    post = make.post(world["author"], Audience.FACULTY_ONLY)
    hidden = client.get(f"/api/posts/{post['id']}", headers=auth(world["outsider"]))
    missing = client.get("/api/posts/does-not-exist", headers=auth(world["outsider"]))
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()


def test_feed_filters_cannot_widen_access(client, auth, make, world):
    make.post(world["author"], Audience.FACULTY_ONLY)
    make.post(world["author"], Audience.COMMUNITY, world["community"])
    for params in (
        {"audience": "faculty_only"},
        {"community_id": world["community"].id},
        {"audience": "community", "community_id": world["community"].id},
    ):
        items = client.get("/api/posts", params=params, headers=auth(world["outsider"])).json()
        assert items["items"] == [], params


def test_author_is_taken_from_token_not_from_body(client, auth, world):
    response = client.post(
        "/api/posts",
        json={
            "title": "Spoof attempt",
            "body_html": "<p>Pretending to be someone else.</p>",
            "audience": "campus",
            "author_id": world["faculty"].id,  # hand-added field
            "author": {"id": world["faculty"].id},
        },
        headers=auth(world["outsider"]),
    )
    assert response.status_code == 201
    assert response.json()["author"]["id"] == world["outsider"].id


@pytest.mark.parametrize(
    ("audience", "with_community", "poster", "expected"),
    [
        ("faculty_only", False, "outsider", 403),
        ("faculty_only", False, "faculty", 201),
        ("public", False, "outsider", 403),  # public needs faculty or community admin
        ("public", True, "member", 403),  # member but not admin
        ("public", True, "author", 201),  # community admin
        ("community", False, "member", 422),  # community audience without community
        ("community", True, "outsider", 403),  # not a member
        ("community", True, "member", 201),
        ("campus", False, "outsider", 201),
    ],
)
def test_publishing_rules(client, auth, world, audience, with_community, poster, expected):
    response = client.post(
        "/api/posts",
        json={
            "title": "Rules check",
            "body_html": "<p>Checking who may publish where.</p>",
            "audience": audience,
            "community_id": world["community"].id if with_community else None,
        },
        headers=auth(world[poster]),
    )
    assert response.status_code == expected, response.text


def test_only_author_can_edit_and_others_cannot_change_audience(client, auth, make, world):
    post = make.post(world["outsider"], Audience.CAMPUS)
    other = client.patch(
        f"/api/posts/{post['id']}", json={"title": "Hijacked"}, headers=auth(world["member"])
    )
    assert other.status_code == 403
    widen = client.patch(
        f"/api/posts/{post['id']}", json={"audience": "public"}, headers=auth(world["outsider"])
    )
    assert widen.status_code == 403  # a student may not make it public
    own = client.patch(
        f"/api/posts/{post['id']}", json={"title": "Better title"}, headers=auth(world["outsider"])
    )
    assert own.status_code == 200
    assert own.json()["edited"] is True


def test_cannot_edit_or_delete_a_post_you_cannot_see(client, auth, make, world):
    post = make.post(world["author"], Audience.FACULTY_ONLY)
    headers = auth(world["outsider"])
    assert (
        client.patch(
            f"/api/posts/{post['id']}", json={"title": "x" * 5}, headers=headers
        ).status_code
        == 404
    )
    assert client.delete(f"/api/posts/{post['id']}", headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/posts/{post['id']}/comments", json={"body": "hi"}, headers=headers
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/posts/{post['id']}/rsvp", json={"status": "attending"}, headers=headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/posts/{post['id']}/flags", json={"reason": "spam"}, headers=headers
        ).status_code
        == 404
    )


def test_removed_member_loses_access_immediately(client, auth, make, world):
    post = make.post(world["author"], Audience.COMMUNITY, world["community"])
    url = f"/api/posts/{post['id']}"
    assert client.get(url, headers=auth(world["member"])).status_code == 200
    removed = client.delete(
        f"/api/communities/{world['community'].id}/members/{world['member'].id}",
        headers=auth(world["author"]),
    )
    assert removed.status_code == 204
    assert client.get(url, headers=auth(world["member"])).status_code == 404


def test_invite_only_community_cannot_be_joined_directly(client, auth, make, world):
    closed = make.community(world["faculty"], policy=JoinPolicy.INVITE_ONLY)
    response = client.post(f"/api/communities/{closed.id}/join", headers=auth(world["outsider"]))
    assert response.status_code == 403
    added = client.post(
        f"/api/communities/{closed.id}/members",
        json={"email": world["outsider"].email},
        headers=auth(world["faculty"]),
    )
    assert added.status_code == 201


def test_non_admin_cannot_manage_members_and_members_list_is_private(client, auth, world):
    community = world["community"]
    kick = client.delete(
        f"/api/communities/{community.id}/members/{world['author'].id}",
        headers=auth(world["member"]),
    )
    assert kick.status_code == 403
    outsider_view = client.get(f"/api/communities/{community.id}", headers=auth(world["outsider"]))
    assert outsider_view.json()["members"] is None
    member_view = client.get(f"/api/communities/{community.id}", headers=auth(world["member"]))
    assert len(member_view.json()["members"]) == 2


def test_students_cannot_create_communities(client, auth, world):
    body = {"name": "Secret Society", "type": "interest"}
    assert (
        client.post("/api/communities", json=body, headers=auth(world["outsider"])).status_code
        == 403
    )
    assert (
        client.post("/api/communities", json=body, headers=auth(world["faculty"])).status_code
        == 201
    )


def test_moderation_endpoints_require_moderator(client, auth, world):
    for method, url in (
        ("get", "/api/moderation/queue"),
        ("get", "/api/moderation/appeals"),
        ("get", "/api/moderation/audit-log"),
        ("post", f"/api/moderation/users/{world['member'].id}/unsuspend"),
    ):
        response = getattr(client, method)(url, headers=auth(world["faculty"]))
        assert response.status_code == 403, url


def test_comment_removal_rules(client, auth, make, world):
    post = make.post(world["author"], Audience.CAMPUS, world["community"])
    comment = client.post(
        f"/api/posts/{post['id']}/comments",
        json={"body": "First!"},
        headers=auth(world["outsider"]),
    ).json()
    url = f"/api/comments/{comment['id']}"
    assert client.delete(url, headers=auth(world["member"])).status_code == 403
    assert client.delete(url, headers=auth(world["author"])).status_code == 204  # community admin
    listed = client.get(f"/api/posts/{post['id']}/comments", headers=auth(world["member"])).json()
    assert listed[0]["body"] is None
    assert listed[0]["status"] == "removed"


def test_rsvp_counts_and_event_only(client, auth, make, world):
    plain = make.post(world["author"], Audience.CAMPUS)
    event = make.post(
        world["author"], Audience.CAMPUS, is_event=True, event_date="2099-01-01", event_venue="Hall"
    )
    no = client.put(
        f"/api/posts/{plain['id']}/rsvp",
        json={"status": "attending"},
        headers=auth(world["member"]),
    )
    assert no.status_code == 409
    yes = client.put(
        f"/api/posts/{event['id']}/rsvp",
        json={"status": "attending"},
        headers=auth(world["member"]),
    )
    assert yes.json() == {
        "my_rsvp": "attending",
        "rsvp_counts": {"attending": 1, "maybe": 0, "declined": 0},
    }
    changed = client.put(
        f"/api/posts/{event['id']}/rsvp", json={"status": "maybe"}, headers=auth(world["member"])
    )
    assert changed.json()["rsvp_counts"] == {"attending": 0, "maybe": 1, "declined": 0}
