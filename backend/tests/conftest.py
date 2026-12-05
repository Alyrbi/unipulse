"""Shared fixtures: a throwaway SQLite database and helpers to create data.

Environment variables are set before the app is imported, so tests never
touch ``data/unipulse.db`` and never read a real LLM key from ``.env``.
"""

import os
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="unipulse-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["JWT_SECRET"] = "test-secret-not-used-anywhere-else-0123456789"
os.environ["LLM_MODEL"] = ""
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api.auth import login_limiter  # noqa: E402
from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Audience,
    Community,
    CommunityType,
    JoinPolicy,
    MemberRole,
    Membership,
    Role,
    User,
)
from app.security import create_access_token, hash_password  # noqa: E402

PASSWORD = "correct-horse-battery"
_PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture(autouse=True)
def fresh_database() -> Iterator[None]:
    """Recreate every table before each test."""
    Base.metadata.drop_all(engine)
    init_db()
    login_limiter.reset()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A test client whose HTTP calls and WebSockets share one event loop."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db():
    """A database session for arranging and inspecting data."""
    with SessionLocal() as session:
        yield session


class Factory:
    """Creates users, communities and posts and returns auth headers."""

    def __init__(self, db, client: TestClient) -> None:
        self.db = db
        self.client = client
        self._n = 0

    def user(self, role: Role = Role.STUDENT, name: str | None = None) -> User:
        """Create a user with the shared test password."""
        self._n += 1
        user = User(
            name=name or f"{role.value.title()} {self._n}",
            email=f"user{self._n}@unipulse.example",
            role=role,
            password_hash=_PASSWORD_HASH,
        )
        self.db.add(user)
        self.db.commit()
        return user

    @staticmethod
    def headers(user: User) -> dict[str, str]:
        """Authorization header for ``user``."""
        return {"Authorization": f"Bearer {create_access_token(user)}"}

    def community(
        self,
        admin: User,
        members: tuple[User, ...] = (),
        policy: JoinPolicy = JoinPolicy.OPEN,
    ) -> Community:
        """Create a community with an admin and members."""
        self._n += 1
        community = Community(
            name=f"Community {self._n}", type=CommunityType.CLUB, join_policy=policy
        )
        self.db.add(community)
        self.db.flush()
        self.db.add(Membership(user_id=admin.id, community_id=community.id, role=MemberRole.ADMIN))
        for member in members:
            self.db.add(Membership(user_id=member.id, community_id=community.id))
        self.db.commit()
        return community

    def post(
        self,
        author: User,
        audience: Audience = Audience.CAMPUS,
        community: Community | None = None,
        **extra,
    ) -> dict:
        """Create a post through the API (so all rules apply) and return its JSON."""
        body = {
            "title": "A test post",
            "body_html": "<p>Some <strong>body</strong> text.</p>",
            "audience": audience.value,
            "community_id": community.id if community else None,
            **extra,
        }
        response = self.client.post("/api/posts", json=body, headers=self.headers(author))
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def make(db, client) -> Factory:
    """The data factory."""
    return Factory(db, client)


@pytest.fixture
def auth(make) -> Callable[[User], dict[str, str]]:
    """Shortcut for ``make.headers``."""
    return make.headers
