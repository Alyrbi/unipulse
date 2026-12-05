"""PulseDigest endpoints. The browser calls these; only the backend calls the model."""

from datetime import date
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends

from app.ai.pulsedigest import AIError, PulseDigestService, ai_not_configured
from app.config import get_settings
from app.deps import CurrentUser, DbSession
from app.errors import error_responses, forbidden
from app.schemas import AIStatus, DigestRequest, DigestSuggestion
from app.services import drafts as draft_service
from app.services import posts as post_service
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/ai", tags=["ai"])


@lru_cache
def get_digest_service() -> PulseDigestService:
    """The process-wide PulseDigest service (tests override this dependency)."""
    return PulseDigestService(get_settings())


@lru_cache
def get_ai_limiter() -> RateLimiter:
    """Per-user request limit that protects the provider quota."""
    return RateLimiter(get_settings().ai_requests_per_minute)


DigestService = Annotated[PulseDigestService, Depends(get_digest_service)]
AILimiter = Annotated[RateLimiter, Depends(get_ai_limiter)]


@router.get("/status", response_model=AIStatus, responses=error_responses(401, 403))
def ai_status(_: CurrentUser, service: DigestService) -> AIStatus:
    """Whether PulseDigest can be used, so the UI can explain a disabled button.

    **Role:** any signed-in user.
    """
    if not service.configured:
        return AIStatus(configured=False, model=None, available=False,
                        message="PulseDigest is not set up on this server.")  # fmt: skip
    if service.breaker.is_open:
        return AIStatus(configured=True, model=service.model_name, available=False,
                        message="PulseDigest is paused after repeated failures.")  # fmt: skip
    return AIStatus(configured=True, model=service.model_name, available=True, message="Ready.")


@router.post(
    "/pulsedigest",
    response_model=DigestSuggestion,
    responses=error_responses(
        401,
        403,
        404,
        429,
        502,
        503,
        504,
        s403="`FORBIDDEN`: PulseDigest works on your own posts only.",
        s404="`NOT_FOUND`: no such draft/post, or you may not see it.",
    ),
)
async def pulsedigest(
    body: DigestRequest,
    user: CurrentUser,
    db: DbSession,
    service: DigestService,
    limiter: AILimiter,
) -> DigestSuggestion:
    """Suggest a summary and event details for a draft or one of your posts.

    **Role:** author or co-editor of the draft, or author of the post.

    Access is checked *before* the model is called: the draft must be one you
    author or co-edit, the post one you wrote. Only its title and plain-text
    body are sent. The result is a suggestion; nothing is saved here.

    Errors: 404 (no access), 429 ``RATE_LIMITED``, 503 ``AI_NOT_CONFIGURED`` /
    ``AI_UNAVAILABLE``, 504 ``AI_TIMEOUT``, 502 ``AI_BAD_OUTPUT``.
    """
    if body.draft_id is not None:
        draft = draft_service.get_accessible_draft(db, user, body.draft_id)
        title, text = draft.title, draft.body_text
    else:
        post = post_service.get_visible_post(db, user, body.post_id)
        if post.author_id != user.id:
            raise forbidden("PulseDigest works on your own posts and drafts.")
        title, text = post.title, post.body_text
    db.close()  # do not hold a database connection while waiting on the model
    if len(text.strip()) < 20:
        raise AIError(422, "TEXT_TOO_SHORT", "Write at least a couple of sentences first.")
    if not service.configured:
        raise ai_not_configured()
    if not limiter.hit(user.id):
        raise AIError(429, "RATE_LIMITED", "Too many AI requests. Wait a minute.")
    return await service.suggest(title, text, today=date.today())
