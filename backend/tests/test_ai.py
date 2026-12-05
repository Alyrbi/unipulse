"""PulseDigest with the model replaced by Pydantic AI fakes.

``FunctionModel`` returns fixed answers (and records what it was sent), so
these tests check data minimisation, output checking and failure handling
without any network access or API key.
"""

import asyncio
from datetime import date, timedelta

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from app.ai.pulsedigest import DigestOutput, PulseDigestService, check_output
from app.api.ai import get_ai_limiter, get_digest_service
from app.config import Settings
from app.main import app
from app.models import Audience
from app.services.rate_limit import RateLimiter

TODAY = date(2026, 12, 1)  # fixed date for the pure check_output tests
# The endpoint uses the real date, so the API tests use an event 10 days ahead.
EVENT_DAY = date.today() + timedelta(days=10)
BODY = (
    f"<p>The Robotics Society hosts a rover workshop on {EVENT_DAY:%B} {EVENT_DAY.day} "
    "at 14:00 in Engineering Lab 3. Bring a laptop; kits are provided.</p>"
)


class Recorder:
    """A FunctionModel body that returns a fixed answer and records prompts."""

    def __init__(self, answer: dict | None = None, delay: float = 0.0, raw_text: str | None = None):
        self.answer = answer
        self.delay = delay
        self.raw_text = raw_text
        self.prompts: list[str] = []

    async def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.prompts.append(
            "\n".join(str(getattr(p, "content", "")) for m in messages for p in m.parts)
        )
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.raw_text is not None:
            return ModelResponse(parts=[TextPart(self.raw_text)])
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, self.answer)])


GOOD = {
    "summary": "The Robotics Society runs a rover workshop in Engineering Lab 3. Kits are provided.",
    "is_event": True,
    "event_date": EVENT_DAY.isoformat(),
    "event_time": "14:00",
    "event_venue": "Engineering Lab 3",
    "tags": ["Robotics", "workshop"],
}


def use_model(model, timeout: float = 2.0) -> PulseDigestService:
    """Install a PulseDigest service backed by ``model`` for this test."""
    settings = Settings(llm_timeout_seconds=timeout, ai_breaker_failures=3)
    service = PulseDigestService(settings, model=model)
    app.dependency_overrides[get_digest_service] = lambda: service
    app.dependency_overrides[get_ai_limiter] = lambda: RateLimiter(100)
    return service


@pytest.fixture
def draft(client, make, auth):
    author = make.user(name="Author")
    created = client.post(
        "/api/drafts", json={"title": "Rover workshop"}, headers=auth(author)
    ).json()
    client.patch(f"/api/drafts/{created['id']}",
                 json={"field": "body", "base_version": 1, "value": BODY}, headers=auth(author))  # fmt: skip
    return author, created["id"]


def test_good_answer_becomes_a_checked_suggestion(client, auth, draft):
    author, draft_id = draft
    recorder = Recorder(GOOD)
    use_model(FunctionModel(recorder))
    response = client.post("/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["event_date"] == EVENT_DAY.isoformat()
    assert body["event_venue"] == "Engineering Lab 3"
    assert body["event_time"] == "14:00"
    assert body["tags"] == ["robotics", "workshop"]
    assert body["removed"] == []


def test_only_title_and_plain_body_are_sent_to_the_model(client, auth, draft):
    author, draft_id = draft
    recorder = Recorder(GOOD)
    use_model(FunctionModel(recorder))
    client.post("/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author))
    prompt = recorder.prompts[0]
    assert "Rover workshop" in prompt and "Engineering Lab 3" in prompt
    assert "<p>" not in prompt  # markup stripped
    assert author.email not in prompt and author.name not in prompt  # no personal data


def test_model_is_never_called_for_a_user_without_access(client, make, auth, draft):
    _, draft_id = draft
    stranger = make.user(name="Stranger")
    recorder = Recorder(GOOD)
    use_model(FunctionModel(recorder))
    response = client.post(
        "/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(stranger)
    )
    assert response.status_code == 404
    assert recorder.prompts == []


def test_post_digest_only_for_own_posts(client, make, auth):
    author, reader = make.user(), make.user()
    post = make.post(author, Audience.CAMPUS)
    recorder = Recorder(GOOD)
    use_model(FunctionModel(recorder))
    response = client.post(
        "/api/ai/pulsedigest", json={"post_id": post["id"]}, headers=auth(reader)
    )
    assert response.status_code == 403
    assert recorder.prompts == []


def test_ungrounded_details_are_removed_and_reported(client, auth, draft):
    author, draft_id = draft
    other_day = EVENT_DAY + timedelta(days=3)  # plausible, but not in the text
    invented = {**GOOD, "event_venue": "Main Stadium", "event_date": other_day.isoformat(),
                "event_time": "19:30",
                "summary": "Rover workshop today. Kits provided. Also see www.phish.example now."}  # fmt: skip
    use_model(FunctionModel(Recorder(invented)))
    body = client.post(
        "/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author)
    ).json()
    assert body["event_venue"] is None
    assert body["event_date"] is None
    assert body["event_time"] is None
    assert "phish" not in body["summary"]
    assert body["summary"].count(".") <= 2  # cut to two sentences
    assert {r["field"] for r in body["removed"]} == {
        "event_venue",
        "event_date",
        "event_time",
        "summary",
    }


def test_slow_model_times_out_with_a_clear_message(client, auth, draft):
    author, draft_id = draft
    use_model(FunctionModel(Recorder(GOOD, delay=2.0)), timeout=0.2)
    response = client.post("/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author))
    assert response.status_code == 504
    assert response.json()["error_code"] == "AI_TIMEOUT"


def test_unusable_output_is_reported_not_shown(client, auth, draft):
    author, draft_id = draft
    use_model(FunctionModel(Recorder(raw_text="I cannot help with that.")))
    response = client.post("/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author))
    assert response.status_code == 502
    assert response.json()["error_code"] == "AI_BAD_OUTPUT"


def test_empty_summary_is_unusable(client, auth, draft):
    author, draft_id = draft
    use_model(FunctionModel(Recorder({**GOOD, "summary": "<b></b>"})))
    response = client.post("/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author))
    assert response.json()["error_code"] == "AI_BAD_OUTPUT"


def test_breaker_opens_after_repeated_failures(client, auth, draft):
    author, draft_id = draft
    recorder = Recorder(GOOD, delay=2.0)
    use_model(FunctionModel(recorder), timeout=0.1)
    codes = [
        client.post(
            "/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author)
        ).json()["error_code"]
        for _ in range(4)
    ]
    assert codes == ["AI_TIMEOUT"] * 3 + ["AI_UNAVAILABLE"]
    assert len(recorder.prompts) == 3  # the 4th request never reached the model
    status = client.get("/api/ai/status", headers=auth(author)).json()
    assert status["available"] is False


def test_not_configured_server_still_works_and_explains(client, auth, draft):
    author, draft_id = draft
    status = client.get("/api/ai/status", headers=auth(author)).json()
    assert status == {"configured": False, "model": None, "available": False,
                      "message": "PulseDigest is not set up on this server."}  # fmt: skip
    response = client.post("/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author))
    assert response.status_code == 503
    assert response.json()["error_code"] == "AI_NOT_CONFIGURED"
    # Everything else is unaffected.
    assert client.get("/api/posts", headers=auth(author)).status_code == 200


def test_testmodel_end_to_end_produces_schema_valid_output(client, auth, draft):
    """Pydantic AI's TestModel fills the schema with generated values."""
    author, draft_id = draft
    use_model(TestModel(custom_output_args={**GOOD, "is_event": False}))
    body = client.post(
        "/api/ai/pulsedigest", json={"draft_id": draft_id}, headers=auth(author)
    ).json()
    assert body["is_event"] is False
    assert body["event_venue"] is None  # event fields dropped when not an event


def test_accepted_suggestion_is_saved_only_through_normal_validation(client, auth, draft):
    """Accepting = the author sends the (possibly edited) values as a normal update."""
    author, draft_id = draft
    current = client.get(f"/api/drafts/{draft_id}", headers=auth(author)).json()
    bad = client.patch(f"/api/drafts/{draft_id}", json={
        "field": "details", "base_version": current["versions"]["details"],
        "value": {**current["details"], "summary": "x" * 401, "summary_source": "ai"},
    }, headers=auth(author))  # fmt: skip
    assert bad.status_code == 422
    ok = client.patch(f"/api/drafts/{draft_id}", json={
        "field": "details", "base_version": current["versions"]["details"],
        "value": {**current["details"], "summary": "Rover workshop in Lab 3.",
                  "summary_source": "ai"},
    }, headers=auth(author))  # fmt: skip
    assert ok.status_code == 200


@pytest.mark.parametrize(
    ("text", "value", "grounded"),
    [
        ("Meet on 12 December", "2026-12-12", True),
        ("Meet on Dec 12th", "2026-12-12", True),
        ("Meet on 12/12", "2026-12-12", True),
        ("Meet on December 13", "2026-12-12", False),
        ("Meet next Friday", "2026-12-04", False),
    ],
)
def test_date_grounding(text, value, grounded):
    raw = DigestOutput(summary="A short summary here.", is_event=True, event_date=value)
    result = check_output(raw, text, TODAY, "fake")
    assert (result.event_date == value) is grounded


@pytest.mark.parametrize(
    ("text", "value", "grounded"),
    [("at 2pm", "14:00", True), ("at 14:00", "14:00", True), ("at 2:30 p.m.", "14:30", True),
     ("at noon", "12:00", True), ("at 3pm", "14:00", False)],
)  # fmt: skip
def test_time_grounding(text, value, grounded):
    raw = DigestOutput(summary="A short summary here.", is_event=True, event_time=value)
    assert (check_output(raw, text, TODAY, "fake").event_time == value) is grounded


def test_past_dates_are_rejected():
    raw = DigestOutput(summary="A short summary here.", is_event=True, event_date="2025-12-12")
    result = check_output(raw, "on December 12 2025", TODAY, "fake")
    assert result.event_date is None
    assert result.removed[0].reason.startswith("Date is in the past")


@pytest.mark.parametrize(
    ("base_url", "key", "configured"),
    [
        ("https://generativelanguage.googleapis.com/v1beta/openai/", "", False),
        ("https://generativelanguage.googleapis.com/v1beta/openai/", "k", True),
        ("http://localhost:1234/v1", "", True),
        ("", "k", False),
    ],
)
def test_llm_configured_needs_a_key_for_hosted_providers(base_url, key, configured):
    settings = Settings(llm_base_url=base_url, llm_api_key=key, llm_model="m")
    assert settings.llm_configured is configured


@pytest.mark.parametrize(
    ("text", "model_date", "expected"),
    [
        # Real Gemini answer: next year chosen although this year's date is still ahead.
        ("Open day on December 15 from 13:00", "2027-12-15", "2026-12-15"),
        # A date already past this year means next year.
        ("Kick-off on January 10", "2026-01-10", "2027-01-10"),
        # A year written in the text is respected.
        ("Gala on 15 December 2027", "2027-12-15", "2027-12-15"),
    ],
)
def test_year_is_decided_by_the_server_when_the_text_has_none(text, model_date, expected):
    raw = DigestOutput(summary="A short summary here.", is_event=True, event_date=model_date)
    result = check_output(raw, text, TODAY, "fake")
    assert result.event_date == expected
    corrected = [r for r in result.removed if r.field == "event_date"]
    assert bool(corrected) is (model_date != expected)
