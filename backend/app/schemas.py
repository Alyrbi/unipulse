"""Pydantic request/response models: the REST contract (served as OpenAPI at /docs)."""

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.models import (
    AppealStatus,
    Audience,
    CommentStatus,
    CommunityType,
    DraftStatus,
    FlagReason,
    FlagStatus,
    JoinPolicy,
    MemberRole,
    PostStatus,
    Role,
    RsvpStatus,
)

TITLE_MIN, TITLE_MAX = 3, 120
BODY_TEXT_MIN, BODY_TEXT_MAX = 5, 5000
BODY_HTML_MAX = 50_000
MAX_TAGS = 5
_TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

Stripped = Annotated[str, StringConstraints(strip_whitespace=True)]


def _normalise_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        slug = re.sub(r"[^a-z0-9-]+", "-", tag.strip().lower()).strip("-")
        if not slug:
            continue
        if not _TAG.match(slug):
            raise ValueError(f"Tag '{tag}' must be at most 24 letters, digits or dashes.")
        if slug not in cleaned:
            cleaned.append(slug)
    if len(cleaned) > MAX_TAGS:
        raise ValueError(f"Use at most {MAX_TAGS} tags.")
    return cleaned


def _check_date(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    date.fromisoformat(value)  # raises ValueError for bad dates
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Use the format YYYY-MM-DD.")
    return value


def _check_time(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    if not _TIME.match(value):
        raise ValueError("Use 24-hour HH:MM.")
    return value


Tags = Annotated[list[str], AfterValidator(_normalise_tags)]
EventDate = Annotated[str | None, AfterValidator(_check_date)]
EventTime = Annotated[str | None, AfterValidator(_check_time)]


class OrmModel(BaseModel):
    """Base for response models built from ORM objects."""

    model_config = ConfigDict(from_attributes=True)


# --- users and auth ------------------------------------------------------


class UserPublic(OrmModel):
    """What other users may see about a user."""

    id: str
    name: str
    role: Role
    department: str | None = None


class UserMe(UserPublic):
    """The signed-in user's own profile."""

    email: str
    is_suspended: bool


class UserLookup(UserPublic):
    """Search result used when inviting a co-editor or member by email."""

    email: str


class LoginRequest(BaseModel):
    """Credentials for ``POST /api/auth/login``."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"email": "amira@unipulse.example", "password": "unipulse-demo"}]
        }
    )

    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RegisterRequest(BaseModel):
    """Self-registration; restricted to the (fictional) campus email domain."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "email": "noor@unipulse.example",
                    "name": "Noor Ali",
                    "password": "a-long-password",
                    "department": "Physics",
                }
            ]
        }
    )

    email: EmailStr
    name: Stripped = Field(min_length=2, max_length=100)
    password: str = Field(min_length=10, max_length=200)
    department: Stripped | None = Field(default=None, max_length=80)


class TokenResponse(BaseModel):
    """A signed session token and the user it belongs to."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                    "token_type": "bearer",
                    "user": {
                        "id": "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f",
                        "name": "Amira Khan",
                        "role": "student",
                        "department": "Computer Science",
                        "email": "amira@unipulse.example",
                        "is_suspended": False,
                    },
                }
            ]
        }
    )

    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - a scheme name, not a secret
    user: UserMe


# --- communities ----------------------------------------------------------


class CommunityCreate(BaseModel):
    """Body of ``POST /api/communities``."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Chess Club",
                    "description": "Weekly games and tournaments.",
                    "type": "club",
                    "join_policy": "open",
                }
            ]
        }
    )

    name: Stripped = Field(min_length=3, max_length=100)
    description: Stripped = Field(default="", max_length=500)
    type: CommunityType
    join_policy: JoinPolicy = JoinPolicy.OPEN


class CommunityRef(OrmModel):
    """Short reference to a community embedded in other responses."""

    id: str
    name: str


class CommunityOut(OrmModel):
    """A community as listed to signed-in users."""

    id: str
    name: str
    description: str
    type: CommunityType
    join_policy: JoinPolicy
    member_count: int
    my_role: MemberRole | None
    created_at: datetime


class MemberOut(BaseModel):
    """A member as shown to other members."""

    user: UserPublic
    role: MemberRole
    joined_at: datetime


class CommunityDetail(CommunityOut):
    """A community with its member list (members list only for members)."""

    members: list[MemberOut] | None


class AddMemberRequest(BaseModel):
    """Body for an admin adding a member by email."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"email": "ben@unipulse.example"}]})

    email: EmailStr


class UpdateMemberRequest(BaseModel):
    """Body for an admin changing a member's community role."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"role": "admin"}]})

    role: MemberRole


# --- posts ----------------------------------------------------------------


class EventFields(BaseModel):
    """Optional event metadata shared by posts and drafts."""

    is_event: bool = False
    event_date: EventDate = None
    event_time: EventTime = None
    event_venue: Stripped | None = Field(default=None, max_length=120)


class PostCreate(EventFields):
    """Body of ``POST /api/posts``. The author is always the signed-in user."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Robotics Hackathon: 24 hours of building",
                    "body_html": "<h2>Robotics Hackathon</h2><p>Join us for a 24-hour build sprint on <strong>December 12</strong> at 9:00 in Engineering Lab 3.</p><ul><li>Teams of up to 4</li><li>Kits provided</li></ul>",
                    "audience": "public",
                    "community_id": "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d",
                    "tags": ["hackathon", "robotics"],
                    "is_event": True,
                    "event_date": "2026-12-12",
                    "event_time": "09:00",
                    "event_venue": "Engineering Lab 3",
                    "summary": None,
                    "summary_source": None,
                }
            ]
        }
    )

    title: Stripped = Field(min_length=TITLE_MIN, max_length=TITLE_MAX)
    body_html: str = Field(min_length=1, max_length=BODY_HTML_MAX)
    audience: Audience
    community_id: str | None = None
    tags: Tags = Field(default_factory=list)
    summary: Stripped | None = Field(default=None, max_length=400)
    summary_source: Literal["ai", "author"] | None = None


class PostUpdate(BaseModel):
    """Body of ``PATCH /api/posts/{id}``; omitted fields are unchanged."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "summary": "The Robotics Society runs a 24-hour hackathon in Engineering Lab 3.",
                    "summary_source": "ai",
                }
            ]
        }
    )

    title: Stripped | None = Field(default=None, min_length=TITLE_MIN, max_length=TITLE_MAX)
    body_html: str | None = Field(default=None, min_length=1, max_length=BODY_HTML_MAX)
    audience: Audience | None = None
    tags: Tags | None = None
    is_event: bool | None = None
    event_date: EventDate = None
    event_time: EventTime = None
    event_venue: Stripped | None = Field(default=None, max_length=120)
    summary: Stripped | None = Field(default=None, max_length=400)
    summary_source: Literal["ai", "author"] | None = None


class RsvpCounts(BaseModel):
    """How many people answered each RSVP option."""

    attending: int = 0
    maybe: int = 0
    declined: int = 0


class AppealOut(OrmModel):
    """An appeal as seen by its author and by moderators."""

    id: str
    post_id: str
    status: AppealStatus
    justification: str
    decision_note: str | None
    created_at: datetime
    decided_at: datetime | None


class PostOut(BaseModel):
    """A post as returned to a user allowed to see it."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "3f2b8c1e-6d4a-4f7e-9a1b-2c3d4e5f6a7b",
                    "title": "Robotics Hackathon: 24 hours of building",
                    "body_html": "<h2>Robotics Hackathon</h2><p>Join us for a 24-hour build sprint on <strong>December 12</strong> at 9:00 in Engineering Lab 3.</p><ul><li>Teams of up to 4</li><li>Kits provided</li></ul>",
                    "audience": "public",
                    "status": "published",
                    "community": {
                        "id": "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d",
                        "name": "Robotics Society",
                    },
                    "author": {
                        "id": "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f",
                        "name": "Amira Khan",
                        "role": "student",
                        "department": "Computer Science",
                    },
                    "tags": ["hackathon", "robotics"],
                    "is_event": True,
                    "event_date": "2026-12-12",
                    "event_time": "09:00",
                    "event_venue": "Engineering Lab 3",
                    "summary": "The Robotics Society runs a 24-hour hackathon in Engineering Lab 3.",
                    "summary_source": "ai",
                    "created_at": "2026-12-01T09:30:00Z",
                    "updated_at": "2026-12-01T09:30:00Z",
                    "edited": False,
                    "comment_count": 2,
                    "rsvp_counts": {"attending": 1, "maybe": 1, "declined": 0},
                    "my_rsvp": None,
                    "can_edit": False,
                    "can_delete": False,
                    "appeal": None,
                    "appeal_deadline": None,
                    "can_appeal": False,
                }
            ]
        }
    )

    id: str
    title: str
    body_html: str
    audience: Audience
    status: PostStatus
    community: CommunityRef | None
    author: UserPublic
    tags: list[str]
    is_event: bool
    event_date: str | None
    event_time: str | None
    event_venue: str | None
    summary: str | None
    summary_source: str | None
    created_at: datetime
    updated_at: datetime
    edited: bool
    comment_count: int
    rsvp_counts: RsvpCounts
    my_rsvp: RsvpStatus | None
    can_edit: bool
    can_delete: bool
    # Moderation information, filled in only for the author and moderators.
    appeal: AppealOut | None = None
    appeal_deadline: datetime | None = None
    can_appeal: bool = False


class PostList(BaseModel):
    """A page of posts."""

    items: list[PostOut]
    total: int


class RevisionOut(OrmModel):
    """A previous version of a post."""

    id: str
    title: str
    body_html: str
    created_at: datetime


# --- interaction ----------------------------------------------------------


class CommentCreate(BaseModel):
    """Body of ``POST /api/posts/{id}/comments`` (plain text)."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"body": "Can non-engineers join a team?"}]}
    )

    body: Stripped = Field(min_length=1, max_length=1000)


class CommentOut(BaseModel):
    """A comment; the body is hidden once a moderator removes it."""

    id: str
    author: UserPublic
    body: str | None
    status: CommentStatus
    created_at: datetime
    can_remove: bool


class RsvpRequest(BaseModel):
    """Body of ``PUT /api/posts/{id}/rsvp``."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"status": "attending"}]})

    status: RsvpStatus


class RsvpOut(BaseModel):
    """The caller's RSVP and the updated counts."""

    my_rsvp: RsvpStatus | None
    rsvp_counts: RsvpCounts


# --- moderation -----------------------------------------------------------


class FlagCreate(BaseModel):
    """Body of ``POST /api/posts/{id}/flags``."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"reason": "spam", "note": "Advertises essay-writing services."}]
        }
    )

    reason: FlagReason
    note: Stripped | None = Field(default=None, max_length=300)


class FlagResult(BaseModel):
    """Outcome of flagging; ``post_status`` shows if quarantine was triggered."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"flag_id": "7e6d5c4b-3a29-4180-9f8e-7d6c5b4a3928", "post_status": "quarantined"}
            ]
        }
    )

    flag_id: str
    post_status: PostStatus


class FlagOut(BaseModel):
    """A flag as shown in the moderator queue."""

    id: str
    reason: FlagReason
    note: str | None
    status: FlagStatus
    reporter: UserPublic
    created_at: datetime


class QueueItem(BaseModel):
    """A post awaiting moderator attention."""

    post: PostOut
    open_flag_count: int
    flags: list[FlagOut]


class AppealCreate(BaseModel):
    """Body of ``POST /api/posts/{id}/appeals``."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"justification": "I criticised a policy, not a person. Happy to edit the wording."}
            ]
        }
    )

    justification: Stripped = Field(min_length=20, max_length=2000)


class AppealQueueItem(AppealOut):
    """An appeal with its post, for the moderator queue."""

    post: PostOut


class AppealDecision(BaseModel):
    """Moderator decision; ``approve`` reinstates the post."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"decision": "approve", "note": "Criticising a policy is allowed."}]
        }
    )

    decision: Literal["approve", "reject"]
    note: Stripped = Field(min_length=3, max_length=1000)


class ModerationNote(BaseModel):
    """Reason recorded with a moderator action."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"note": "Commercial spam."}]})

    note: Stripped = Field(min_length=3, max_length=1000)


class SuspendRequest(BaseModel):
    """Body of the suspend-user action."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"reason": "Repeated spam posts."}]})

    reason: Stripped = Field(min_length=5, max_length=300)


class AuditOut(BaseModel):
    """An audit-log entry."""

    id: str
    created_at: datetime
    actor: UserPublic | None
    action: str
    target_type: str
    target_id: str
    details: dict[str, Any]


# --- drafts ---------------------------------------------------------------


class DraftDetails(EventFields):
    """Non-text draft fields, edited and versioned as one group."""

    audience: Audience = Audience.CAMPUS
    community_id: str | None = None
    tags: Tags = Field(default_factory=list)
    summary: Stripped | None = Field(default=None, max_length=400)
    summary_source: Literal["ai", "author"] | None = None


class DraftCreate(BaseModel):
    """Body of ``POST /api/drafts``."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Robotics open day",
                    "details": {
                        "audience": "campus",
                        "community_id": "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d",
                        "tags": ["open-day"],
                        "is_event": False,
                    },
                }
            ]
        }
    )

    title: Stripped = Field(default="", max_length=TITLE_MAX)
    details: DraftDetails = Field(default_factory=DraftDetails)


class DraftVersions(BaseModel):
    """Current version of each independently edited field group."""

    title: int
    body: int
    details: int


class DraftOut(BaseModel):
    """A draft as seen by its author and co-editors."""

    id: str
    author: UserPublic
    status: DraftStatus
    title: str
    body_html: str
    details: DraftDetails
    versions: DraftVersions
    coeditors: list[UserPublic]
    published_post_id: str | None
    updated_at: datetime
    can_manage: bool


class DraftSummary(BaseModel):
    """A draft in a list."""

    id: str
    title: str
    status: DraftStatus
    author: UserPublic
    updated_at: datetime
    is_author: bool


DraftField = Literal["title", "body", "details"]


class DraftFieldUpdate(BaseModel):
    """One versioned change, sent over the WebSocket or ``PATCH /api/drafts/{id}``."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"field": "title", "base_version": 3, "value": "Robotics open day 2026"},
                {"field": "body", "base_version": 2, "value": "<p>Tours at <b>noon</b>.</p>"},
                {
                    "field": "details",
                    "base_version": 1,
                    "value": {
                        "audience": "community",
                        "community_id": "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d",
                        "tags": ["open-day"],
                        "is_event": True,
                        "event_date": "2026-12-15",
                        "event_time": "13:00",
                        "event_venue": "Engineering Atrium",
                        "summary": None,
                        "summary_source": None,
                    },
                },
            ]
        }
    )

    field: DraftField
    base_version: int = Field(ge=1)
    value: Any


class DraftFieldUpdated(BaseModel):
    """Result of an accepted change."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"field": "title", "version": 4, "value": "Robotics open day 2026"}]
        }
    )

    field: DraftField
    version: int
    value: Any


class CoeditorAdd(BaseModel):
    """Body for inviting a co-editor by email."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"email": "ben@unipulse.example"}]})

    email: EmailStr


class PublishResult(BaseModel):
    """The post created by publishing a draft."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"post_id": "3f2b8c1e-6d4a-4f7e-9a1b-2c3d4e5f6a7b"}]}
    )

    post_id: str


# --- AI ------------------------------------------------------------------


class DigestRequest(BaseModel):
    """Body of ``POST /api/ai/pulsedigest``: exactly one of the two ids."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"draft_id": "e0c2d40a-aecb-4e1b-b6c4-2f7ebfaa596d"},
                {"post_id": "3f2b8c1e-6d4a-4f7e-9a1b-2c3d4e5f6a7b"},
            ]
        }
    )

    draft_id: str | None = None
    post_id: str | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> "DigestRequest":
        if (self.draft_id is None) == (self.post_id is None):
            raise ValueError("Send exactly one of draft_id or post_id.")
        return self


class RemovedSuggestion(BaseModel):
    """A model suggestion that failed a check and was not shown."""

    field: str
    value: str
    reason: str


class DigestSuggestion(BaseModel):
    """Checked PulseDigest output: a proposal the author must accept."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "summary": "The Robotics Society is holding an open day. Visitors can tour the workshop, drive a rover and meet the team.",
                    "is_event": True,
                    "event_date": "2026-12-15",
                    "event_time": "13:00",
                    "event_venue": "Engineering Atrium",
                    "tags": ["robotics", "open-day"],
                    "removed": [
                        {
                            "field": "event_date",
                            "value": "2027-12-15",
                            "reason": "Your text gives no year; using 2026-12-15",
                        }
                    ],
                    "model": "gemini-2.5-flash",
                }
            ]
        }
    )

    summary: str
    is_event: bool
    event_date: str | None
    event_time: str | None
    event_venue: str | None
    tags: list[str]
    removed: list[RemovedSuggestion]
    model: str


class AIStatus(BaseModel):
    """Whether the AI feature can be used right now."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "configured": True,
                    "model": "gemini-2.5-flash",
                    "available": True,
                    "message": "Ready.",
                }
            ]
        }
    )

    configured: bool
    model: str | None
    available: bool
    message: str
