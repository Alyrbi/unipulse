"""ORM models: the persistent data of UniPulse."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.db import Base


def utcnow() -> datetime:
    """Current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    """Datetime column that always round-trips as timezone-aware UTC.

    SQLite has no timezone support and would hand back naive datetimes,
    which cannot be compared with ``utcnow()``.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        """Store as naive UTC (SQLite has no timezone support)."""
        if value is not None:
            if value.tzinfo is None:
                raise ValueError("Naive datetimes are not allowed; use UTC.")
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        """Read back as timezone-aware UTC."""
        return value.replace(tzinfo=UTC) if value is not None else None


def new_id() -> str:
    """Random UUID4 primary key as a string."""
    return str(uuid4())


def _enum(enum_cls: type[StrEnum]) -> SAEnum:
    # Stored as plain strings with a CHECK constraint, so SQLite rejects
    # values outside the enum even if a bug bypasses Pydantic validation.
    return SAEnum(
        enum_cls,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda e: [m.value for m in e],
        length=32,
    )


class Role(StrEnum):
    """Campus-wide role of a user."""

    STUDENT = "student"
    FACULTY = "faculty"
    MODERATOR = "moderator"


class CommunityType(StrEnum):
    """Kind of community space."""

    CLUB = "club"
    DEPARTMENT = "department"
    INTEREST = "interest"


class JoinPolicy(StrEnum):
    """Whether users can join a community themselves."""

    OPEN = "open"
    INVITE_ONLY = "invite_only"


class MemberRole(StrEnum):
    """Role of a user inside one community (club executives are ``admin``)."""

    ADMIN = "admin"
    MEMBER = "member"


class Audience(StrEnum):
    """Who may read a post (see app/policies.py)."""

    PUBLIC = "public"
    CAMPUS = "campus"
    COMMUNITY = "community"
    FACULTY_ONLY = "faculty_only"


class PostStatus(StrEnum):
    """Moderation state of a post."""

    PUBLISHED = "published"
    QUARANTINED = "quarantined"
    REMOVED = "removed"


class DraftStatus(StrEnum):
    """Lifecycle of a collaborative draft."""

    OPEN = "open"
    PUBLISHED = "published"


class RsvpStatus(StrEnum):
    """Answer to an event invitation."""

    ATTENDING = "attending"
    MAYBE = "maybe"
    DECLINED = "declined"


class FlagReason(StrEnum):
    """Mandatory category of a flag (A1: FR-MOD-01)."""

    SPAM = "spam"
    HARASSMENT = "harassment"
    POLICY_VIOLATION = "policy_violation"
    MISINFORMATION = "misinformation"


class FlagStatus(StrEnum):
    """Whether a flag still counts towards the quarantine threshold."""

    OPEN = "open"
    DISMISSED = "dismissed"
    UPHELD = "upheld"


class AppealStatus(StrEnum):
    """Outcome of an appeal. ``approved`` means the post is reinstated."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class CommentStatus(StrEnum):
    """Visibility of a comment."""

    VISIBLE = "visible"
    REMOVED = "removed"


class User(Base):
    """A campus member. Passwords are stored only as Argon2id hashes."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role), default=Role.STUDENT)
    department: Mapped[str | None] = mapped_column(String(80))
    is_suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    suspension_reason: Mapped[str | None] = mapped_column(String(300))
    # Bumped on logout and suspension: every older token stops working.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Community(Base):
    """A club, department or interest group."""

    __tablename__ = "communities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    type: Mapped[CommunityType] = mapped_column(_enum(CommunityType))
    join_policy: Mapped[JoinPolicy] = mapped_column(_enum(JoinPolicy), default=JoinPolicy.OPEN)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="community", cascade="all, delete-orphan"
    )


class Membership(Base):
    """Links a user to a community with a community role."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "community_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    community_id: Mapped[str] = mapped_column(
        ForeignKey("communities.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[MemberRole] = mapped_column(_enum(MemberRole), default=MemberRole.MEMBER)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    user: Mapped[User] = relationship()
    community: Mapped[Community] = relationship(back_populates="memberships")


class Post(Base):
    """A published announcement or discussion post with rich-text body."""

    __tablename__ = "posts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    community_id: Mapped[str | None] = mapped_column(
        ForeignKey("communities.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    # Sanitised HTML (allow-list, see app/services/rich_text.py) and its
    # plain-text projection used for search, length rules and the LLM.
    body_html: Mapped[str] = mapped_column(Text)
    body_text: Mapped[str] = mapped_column(Text)
    audience: Mapped[Audience] = mapped_column(_enum(Audience), index=True)
    status: Mapped[PostStatus] = mapped_column(
        _enum(PostStatus), default=PostStatus.PUBLISHED, index=True
    )
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_event: Mapped[bool] = mapped_column(Boolean, default=False)
    event_date: Mapped[str | None] = mapped_column(String(10))  # YYYY-MM-DD
    event_time: Mapped[str | None] = mapped_column(String(5))  # HH:MM
    event_venue: Mapped[str | None] = mapped_column(String(120))
    summary: Mapped[str | None] = mapped_column(String(400))
    summary_source: Mapped[str | None] = mapped_column(String(10))  # "ai" | "author"
    moderated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    author: Mapped[User] = relationship()
    community: Mapped[Community | None] = relationship()
    revisions: Mapped[list["PostRevision"]] = relationship(
        cascade="all, delete-orphan", order_by="PostRevision.created_at"
    )


class PostRevision(Base):
    """A previous version of a post, saved on every edit (A1: FR-PUB-03)."""

    __tablename__ = "post_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    post_id: Mapped[str] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    body_html: Mapped[str] = mapped_column(Text)
    edited_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Draft(Base):
    """A shared draft edited live by its author and co-editors.

    Each field group has its own version number, so two people editing
    different groups never conflict (optimistic concurrency, A1 ADR-02).
    """

    __tablename__ = "drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[DraftStatus] = mapped_column(_enum(DraftStatus), default=DraftStatus.OPEN)
    title: Mapped[str] = mapped_column(String(120), default="")
    title_version: Mapped[int] = mapped_column(Integer, default=1)
    body_html: Mapped[str] = mapped_column(Text, default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    body_version: Mapped[int] = mapped_column(Integer, default=1)
    # audience, community_id, tags, event fields and summary.
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    details_version: Mapped[int] = mapped_column(Integer, default=1)
    published_post_id: Mapped[str | None] = mapped_column(
        ForeignKey("posts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    author: Mapped[User] = relationship()
    coeditors: Mapped[list["DraftCoeditor"]] = relationship(cascade="all, delete-orphan")


class DraftCoeditor(Base):
    """Grants a user the right to join a draft's collaboration channel."""

    __tablename__ = "draft_coeditors"
    __table_args__ = (UniqueConstraint("draft_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    draft_id: Mapped[str] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    added_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    user: Mapped[User] = relationship()


class Comment(Base):
    """A plain-text comment on a post."""

    __tablename__ = "comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    post_id: Mapped[str] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(String(1000))
    status: Mapped[CommentStatus] = mapped_column(
        _enum(CommentStatus), default=CommentStatus.VISIBLE
    )
    removed_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    author: Mapped[User] = relationship()


class Rsvp(Base):
    """A user's answer to an event post."""

    __tablename__ = "rsvps"
    __table_args__ = (UniqueConstraint("post_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    post_id: Mapped[str] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[RsvpStatus] = mapped_column(_enum(RsvpStatus))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Flag(Base):
    """A report against a post. One per user per post (unique constraint)."""

    __tablename__ = "flags"
    __table_args__ = (UniqueConstraint("post_id", "reporter_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    post_id: Mapped[str] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    reason: Mapped[FlagReason] = mapped_column(_enum(FlagReason))
    note: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[FlagStatus] = mapped_column(_enum(FlagStatus), default=FlagStatus.OPEN)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    reporter: Mapped[User] = relationship()


class Appeal(Base):
    """An author's request to reinstate a quarantined or removed post."""

    __tablename__ = "appeals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    post_id: Mapped[str] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    justification: Mapped[str] = mapped_column(String(2000))
    status: Mapped[AppealStatus] = mapped_column(_enum(AppealStatus), default=AppealStatus.PENDING)
    decided_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decision_note: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    post: Mapped[Post] = relationship()
    author: Mapped[User] = relationship(foreign_keys=[author_id])


class AuditLog(Base):
    """Append-only record of moderation and security actions (A1: NFR-AUDIT-01)."""

    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60))
    target_type: Mapped[str] = mapped_column(String(30))
    target_id: Mapped[str] = mapped_column(String(36))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    actor: Mapped[User | None] = relationship()
