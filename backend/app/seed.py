"""Load fictional demonstration data.

Usage (from ``backend/``)::

    uv run python -m app.seed           # create data if the database is empty
    uv run python -m app.seed --reset   # delete the database file and start over

Every person, community and post here is invented. All demo accounts share
the password in ``DEMO_PASSWORD`` (also listed in the README).
"""

import argparse
import contextlib
import os
import sys
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DEFAULT_DB_PATH, get_settings
from app.db import SessionLocal, engine, init_db
from app.models import (
    Appeal,
    Audience,
    AuditLog,
    Comment,
    Community,
    CommunityType,
    Draft,
    DraftCoeditor,
    Flag,
    FlagReason,
    JoinPolicy,
    MemberRole,
    Membership,
    Post,
    PostStatus,
    Role,
    Rsvp,
    RsvpStatus,
    User,
)
from app.security import hash_password
from app.services.rich_text import html_to_text, sanitize_html

DEMO_PASSWORD = "unipulse-demo"

USERS = [
    # key, name, email, role, department
    ("amira", "Amira Khan", "amira@unipulse.example", Role.STUDENT, "Computer Science"),
    ("ben", "Ben Ortiz", "ben@unipulse.example", Role.STUDENT, "Mechanical Engineering"),
    ("chloe", "Chloe Ng", "chloe@unipulse.example", Role.STUDENT, "Biology"),
    ("dan", "Dan Weber", "dan@unipulse.example", Role.STUDENT, "Economics"),
    ("eve", "Eve Mensah", "eve@unipulse.example", Role.STUDENT, "History"),
    ("farah", "Dr. Farah Haddad", "farah@unipulse.example", Role.FACULTY, "Computer Science"),
    ("lee", "Prof. Jun Lee", "lee@unipulse.example", Role.FACULTY, "Mathematics"),
    ("sam", "Sam Rivera", "sam@unipulse.example", Role.MODERATOR, "Student Services"),
    ("zed", "Zed Quill", "zed@unipulse.example", Role.STUDENT, "Physics"),
]

COMMUNITIES = [
    # key, name, type, policy, description, admins, members
    ("robotics", "Robotics Society", CommunityType.CLUB, JoinPolicy.OPEN,
     "Build robots, enter competitions, eat pizza.", ["amira"], ["ben", "dan"]),
    ("cs", "Computer Science Department", CommunityType.DEPARTMENT, JoinPolicy.INVITE_ONLY,
     "Official space for CS students and staff.", ["farah"], ["amira", "lee"]),
    ("photo", "Photography Circle", CommunityType.INTEREST, JoinPolicy.OPEN,
     "Photo walks and critique nights.", ["chloe"], ["eve"]),
]  # fmt: skip


def _days(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


def _post(users, communities, author, title, html, audience, community=None, **extra) -> Post:
    body = sanitize_html(html)
    return Post(
        author_id=users[author].id,
        community_id=communities[community].id if community else None,
        title=title,
        body_html=body,
        body_text=html_to_text(body),
        audience=audience,
        **extra,
    )


def seed(db: Session) -> None:
    """Insert the demo data set (assumes an empty database)."""
    password_hash = hash_password(DEMO_PASSWORD)
    users = {
        key: User(name=name, email=email, role=role, department=dept, password_hash=password_hash)
        for key, name, email, role, dept in USERS
    }
    users["zed"].is_suspended = True
    users["zed"].suspension_reason = "Repeated spam posts (demo account)."
    db.add_all(users.values())
    db.flush()

    communities = {}
    for key, name, ctype, policy, desc, admins, members in COMMUNITIES:
        community = Community(
            name=name, type=ctype, join_policy=policy, description=desc,
            created_by_id=users[admins[0]].id,
        )  # fmt: skip
        db.add(community)
        db.flush()
        communities[key] = community
        for admin in admins:
            db.add(
                Membership(
                    user_id=users[admin].id, community_id=community.id, role=MemberRole.ADMIN
                )
            )
        for member in members:
            db.add(Membership(user_id=users[member].id, community_id=community.id))

    now = datetime.now(UTC)
    posts = {
        "hackathon": _post(
            users, communities, "amira", "Robotics Hackathon: 24 hours of building",
            "<h2>Robotics Hackathon</h2><p>Join the <strong>Robotics Society</strong> for a "
            f"24-hour build sprint on <strong>{date.fromisoformat(_days(10)):%B %d}</strong> "
            "starting at 9:00 in Engineering Lab 3.</p><ul><li>Teams of up to 4</li>"
            "<li>Hardware kits provided</li><li>Free pizza at midnight</li></ul>"
            '<p>Sign-up details: <a href="https://example.org/hackathon">example.org/hackathon</a></p>',
            Audience.PUBLIC, "robotics", tags=["hackathon", "robotics"], is_event=True,
            event_date=_days(10), event_time="09:00", event_venue="Engineering Lab 3",
            summary="The Robotics Society runs a 24-hour hackathon in Engineering Lab 3. "
                    "Teams of up to four get hardware kits and free pizza.",
            summary_source="ai", created_at=now - timedelta(hours=5),
        ),
        "orientation": _post(
            users, communities, "farah", "Welcome week drop-in sessions",
            "<p>Faculty advisors hold drop-in sessions all week in the Library Atrium. "
            "Bring your <em>course plan</em> and questions.</p>",
            Audience.CAMPUS, tags=["welcome"], created_at=now - timedelta(days=1),
        ),
        "club_meeting": _post(
            users, communities, "amira", "Members only: competition team selection",
            "<p>We pick the regional competition team at Thursday's meeting. "
            "Members, please read the <strong>rules sheet</strong> beforehand.</p>",
            Audience.COMMUNITY, "robotics", tags=["members"], created_at=now - timedelta(hours=20),
        ),
        "grading": _post(
            users, communities, "lee", "Faculty: moderation of final-year grades",
            "<p>Second-marking for final-year projects closes on Friday. "
            "This note is for faculty only.</p>",
            Audience.FACULTY_ONLY, tags=["grading"], created_at=now - timedelta(days=2),
        ),
        "cs_seminar": _post(
            users, communities, "farah", "CS research seminar: privacy in campus apps",
            f"<p>Department seminar on {date.fromisoformat(_days(5)):%B %d} at 16:00 in "
            "Room 2.14, Turing Building.</p>",
            Audience.COMMUNITY, "cs", tags=["seminar"], is_event=True, event_date=_days(5),
            event_time="16:00", event_venue="Room 2.14, Turing Building",
            created_at=now - timedelta(hours=30),
        ),
        "photo_walk": _post(
            users, communities, "chloe", "Sunset photo walk by the river",
            "<p>Meet at the boathouse at 18:30 for golden hour. All cameras welcome, "
            "phones included!</p>",
            Audience.CAMPUS, "photo", tags=["photography"], is_event=True,
            event_date=_days(3), event_time="18:30", event_venue="the boathouse",
            created_at=now - timedelta(hours=10),
        ),
        "spam": _post(
            users, communities, "dan", "CHEAP ESSAYS!!! DM NOW",
            "<p>Get your essays written for you, guaranteed grades. DM me.</p>",
            Audience.CAMPUS, status=PostStatus.QUARANTINED, moderated_at=now - timedelta(hours=2),
            created_at=now - timedelta(hours=3),
        ),
        "rant": _post(
            users, communities, "eve", "Opinion: the library closes too early",
            "<p>The library closing at 8pm is ridiculous during exams. Who decided this?</p>",
            Audience.CAMPUS, status=PostStatus.REMOVED, moderated_at=now - timedelta(days=1),
            created_at=now - timedelta(days=1, hours=2),
        ),
    }  # fmt: skip
    for post in posts.values():
        post.updated_at = post.created_at
    db.add_all(posts.values())
    db.flush()

    db.add_all([
        Comment(post_id=posts["hackathon"].id, author_id=users["ben"].id, body="Count me in!"),
        Comment(post_id=posts["hackathon"].id, author_id=users["chloe"].id,
                body="Can non-engineers join a team?"),
        Comment(post_id=posts["orientation"].id, author_id=users["dan"].id,
                body="Is there a session on Friday too?"),
        Rsvp(post_id=posts["hackathon"].id, user_id=users["ben"].id, status=RsvpStatus.ATTENDING),
        Rsvp(post_id=posts["hackathon"].id, user_id=users["dan"].id, status=RsvpStatus.MAYBE),
        Rsvp(post_id=posts["photo_walk"].id, user_id=users["eve"].id, status=RsvpStatus.ATTENDING),
    ])  # fmt: skip

    # Three flags quarantined the spam post; one flag waits on the photo walk.
    for reporter in ("amira", "chloe", "eve"):
        db.add(Flag(post_id=posts["spam"].id, reporter_id=users[reporter].id,
                    reason=FlagReason.SPAM))  # fmt: skip
    db.add(
        Flag(
            post_id=posts["photo_walk"].id,
            reporter_id=users["dan"].id,
            reason=FlagReason.POLICY_VIOLATION,
            note="Is the river path open after dark?",
        )
    )
    db.add(
        AuditLog(
            action="post.auto_quarantined",
            target_type="post",
            target_id=posts["spam"].id,
            details={"threshold": 3},
        )
    )
    db.add(
        AuditLog(
            actor_id=users["sam"].id,
            action="post.removed",
            target_type="post",
            target_id=posts["rant"].id,
            details={"note": "Personal attack on staff."},
        )
    )
    db.add(
        AuditLog(
            actor_id=users["sam"].id,
            action="user.suspended",
            target_type="user",
            target_id=users["zed"].id,
            details={"reason": users["zed"].suspension_reason},
        )
    )
    appeal = Appeal(
        post_id=posts["rant"].id, author_id=users["eve"].id,
        justification="I criticised a policy, not a person. Happy to edit the wording.",
    )  # fmt: skip
    db.add(appeal)
    db.flush()
    db.add(AuditLog(actor_id=users["eve"].id, action="appeal.submitted", target_type="appeal",
                    target_id=appeal.id, details={"post_id": posts["rant"].id}))  # fmt: skip

    # A shared draft ready for the live-collaboration demo (Amira + Ben).
    body = sanitize_html(
        "<p>The Robotics Society open day returns! Tour the workshop, drive a rover "
        f"and meet the team on {date.fromisoformat(_days(14)):%B %d} from 13:00 "
        "in the Engineering Atrium.</p>"
    )
    draft = Draft(
        author_id=users["amira"].id, title="Robotics open day",
        body_html=body, body_text=html_to_text(body),
        details={"audience": "campus", "community_id": communities["robotics"].id,
                 "tags": ["open-day"], "is_event": False},
    )  # fmt: skip
    db.add(draft)
    db.flush()
    db.add(DraftCoeditor(draft_id=draft.id, user_id=users["ben"].id))
    db.commit()


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Load UniPulse demo data.")
    parser.add_argument("--reset", action="store_true", help="delete the database first")
    args = parser.parse_args()
    url = get_settings().database_url
    if args.reset:
        engine.dispose()
        db_file = url.removeprefix("sqlite:///") if url.startswith("sqlite:///") else None
        for path in filter(None, [db_file, f"{db_file}-wal", f"{db_file}-shm"]):
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)
    init_db()
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            print("Database already has data; use --reset to start over.")
            return
        seed(db)
    location = url.removeprefix("sqlite:///") if url.startswith("sqlite") else url
    print(f"Demo data loaded into {location or DEFAULT_DB_PATH}.")
    print(f"Sign in as e.g. amira@unipulse.example with password '{DEMO_PASSWORD}'.")


if __name__ == "__main__":
    sys.exit(main())
