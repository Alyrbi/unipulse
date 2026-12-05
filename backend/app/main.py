"""FastAPI application factory and entry point (``uvicorn app.main:app``)."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ai, auth, communities, drafts, health, moderation, posts, users
from app.config import get_settings
from app.db import init_db
from app.errors import install_error_handlers
from app.realtime import drafts_ws

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

API_DESCRIPTION = """
REST API of **UniPulse**, a campus social network (first release).

## Authentication
`POST /api/auth/login` returns a session token. Send it on every other request as
`Authorization: Bearer <token>`. Tokens last 8 hours and stop working at once after
logout or suspension. Public endpoints accept the header too; a token that is present
but invalid is rejected with 401, never treated as anonymous.

## Roles
* **Campus role** of each user: `student`, `faculty` or `moderator`.
* **Community role** inside a community: `admin` (club executive) or `member`.
* Each endpoint states its required role. Ownership rules (author of a post,
  co-editor of a draft) are checked as well.

## Visibility
Posts have an audience: `public` (everyone, also signed out), `campus` (signed-in users),
`community` (members of its community) or `faculty_only`. Content you may not see
answers **404 exactly like content that does not exist**.

## Errors
Every error has the same body: `{"error_code": str, "message": str, "details": object}`.
`error_code` is stable and machine-readable; `message` can be shown to users.

## Real time
Live co-editing uses the WebSocket `/ws/drafts/{draft_id}`, which OpenAPI cannot
describe. See `docs/websocket.md` in the repository.
"""

TAGS = [
    {"name": "health", "description": "Liveness check."},
    {"name": "auth", "description": "Sign in, register, sign out, current user."},
    {"name": "users", "description": "Look up users to invite them."},
    {"name": "communities", "description": "Clubs, departments and interest groups."},
    {"name": "posts", "description": "Feed, posts, comments, RSVPs, flags and appeals."},
    {"name": "drafts", "description": "Shared drafts (REST side of live co-editing)."},
    {"name": "moderation", "description": "Moderator tools. All endpoints need `moderator`."},
    {"name": "ai", "description": "PulseDigest: AI summary and event details for authors."},
]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Create tables on startup so a fresh clone runs without a migration step."""
    init_db()
    yield


def create_app() -> FastAPI:
    """Build the API: routers, WebSocket channel, CORS and error handlers."""
    settings = get_settings()
    app = FastAPI(
        title="UniPulse API",
        version="1.0.0",
        summary="Campus social network: first release (Assignment 2).",
        description=API_DESCRIPTION,
        openapi_tags=TAGS,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    install_error_handlers(app)
    for module in (health, auth, users, communities, posts, drafts, moderation, ai):
        app.include_router(module.router)
    app.include_router(drafts_ws.router)
    return app


app = create_app()
