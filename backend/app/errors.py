"""One error format for every failure: ``{error_code, message, details}``.

This fixes the A1 proof-of-concept mismatch, where FastAPI's default
``{"detail": ...}`` body did not follow the documented contract.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorResponse(BaseModel):
    """Body of every error response (REST)."""

    error_code: str = Field(description="Stable, machine-readable code, e.g. NOT_FOUND.")
    message: str = Field(description="Human-readable explanation, safe to show to users.")
    details: dict[str, Any] = Field(
        default_factory=dict,
        description="Extra data. Validation errors list `fields`; version conflicts "
        "carry `field`, `current_version` and `current_value`.",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"error_code": "NOT_FOUND", "message": "Post not found.", "details": {}},
                {
                    "error_code": "VALIDATION_ERROR",
                    "message": "The request is invalid.",
                    "details": {
                        "fields": [
                            {
                                "field": "title",
                                "message": "String should have at least 3 characters",
                            }  # noqa: E501
                        ]
                    },
                },
            ]
        }
    )


# Standard meaning of each error status, used in the OpenAPI document.
_ERROR_DESCRIPTIONS = {
    401: "`UNAUTHORIZED`: no token, or the token is invalid, expired or signed out.",
    403: "`FORBIDDEN` (role or ownership rule) or `ACCOUNT_SUSPENDED`.",
    404: "`NOT_FOUND`: does not exist **or** the caller may not see it (same answer).",
    409: "Conflict with the current state (code names the reason, e.g. `ALREADY_FLAGGED`).",
    422: "`VALIDATION_ERROR`: the body or query is invalid; `details.fields` lists problems.",
    429: "`RATE_LIMITED`: too many requests; wait a minute.",
    502: "`AI_BAD_OUTPUT`: the model's answer was unusable.",
    503: "`AI_NOT_CONFIGURED` or `AI_UNAVAILABLE`: no model, provider down, or paused.",
    504: "`AI_TIMEOUT`: the model did not answer in time.",
}


def error_responses(*statuses: int, **custom: str) -> dict[int | str, dict[str, Any]]:
    """OpenAPI `responses=` entries for the given error statuses.

    Every route also documents 422 because FastAPI validates all input.
    ``custom`` overrides a description, keyed ``s409="..."``.
    """
    result: dict[int | str, dict[str, Any]] = {}
    for status in sorted({*statuses, 422}):
        description = custom.get(f"s{status}", _ERROR_DESCRIPTIONS[status])
        result[status] = {"model": ErrorResponse, "description": description}
    return result


class AppError(Exception):
    """An expected failure with an HTTP status and a stable error code."""

    def __init__(
        self,
        status_code: int,
        error_code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.details = details or {}


def not_found(what: str = "Resource") -> AppError:
    """404 used both for missing items and for items the user may not see.

    Returning the same answer in both cases means a user cannot probe for the
    existence of content their audience rules hide from them.
    """
    return AppError(404, "NOT_FOUND", f"{what} not found.")


def forbidden(message: str, error_code: str = "FORBIDDEN") -> AppError:
    """403 for actions on content the user can see but may not change."""
    return AppError(403, error_code, message)


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict:
    """Build the JSON body shared by every error response."""
    return {"error_code": code, "message": message, "details": details or {}}


_STATUS_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    429: "RATE_LIMITED",
}


def install_error_handlers(app: FastAPI) -> None:
    """Register handlers that convert every exception to the shared format."""

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(
            error_body(exc.error_code, exc.message, exc.details),
            status_code=exc.status_code,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {
                "field": ".".join(str(p) for p in err["loc"] if p != "body"),
                "message": err["msg"],
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            error_body("VALIDATION_ERROR", "The request is invalid.", {"fields": fields}),
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODES.get(exc.status_code, "HTTP_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else code
        return JSONResponse(error_body(code, message), status_code=exc.status_code)

    @app.exception_handler(IntegrityError)
    async def _integrity_error(_: Request, __: IntegrityError) -> JSONResponse:
        # A unique constraint caught a race the explicit checks missed
        # (e.g. the same RSVP or membership sent twice at once).
        return JSONResponse(
            error_body("CONFLICT", "That change conflicts with existing data."),
            status_code=409,
        )

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(
            error_body("INTERNAL_ERROR", "Something went wrong on the server."),
            status_code=500,
        )
