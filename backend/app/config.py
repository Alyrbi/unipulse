"""Application settings, read from environment variables or ``backend/.env``.

Every secret (JWT signing key, LLM API key) comes from here and never from code,
so the repository and the browser bundle stay free of credentials.
"""

import logging
import secrets
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "unipulse.db"

logger = logging.getLogger("unipulse.config")


class Settings(BaseSettings):
    """Typed configuration for the UniPulse backend."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"

    # Auth. An empty secret means "generate a random one at startup": fine for
    # local development, but every restart signs everyone out.
    jwt_secret: str = ""
    access_token_minutes: int = 8 * 60
    login_attempts_per_minute: int = 10

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Moderation policy (A1: FR-MOD-02, FR-MOD-03).
    flag_quarantine_threshold: int = 3
    appeal_window_days: int = 7

    # LLM (PulseDigest). Unset model or base URL means "AI not configured";
    # the rest of the product keeps working.
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 10.0
    # How the model is asked for structured output: "tool" (function calling),
    # "native" (JSON schema response format) or "prompted" (JSON in plain text).
    # "prompted" suits small local models without tool support.
    llm_output_mode: str = "tool"
    ai_requests_per_minute: int = 6
    ai_breaker_failures: int = 3
    ai_breaker_cooldown_seconds: int = 30

    @property
    def llm_configured(self) -> bool:
        """True when enough LLM settings exist to attempt a model call.

        A hosted provider needs an API key; a server on this machine (LM Studio,
        Ollama) does not. Without this, copying .env.example unchanged would show
        PulseDigest as ready and then fail on every call.
        """
        if not (self.llm_model and self.llm_base_url):
            return False
        host = urlparse(self.llm_base_url).hostname or ""
        return bool(self.llm_api_key) or host in {"localhost", "127.0.0.1", "::1"}


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, generating a dev JWT secret if missing."""
    settings = Settings()
    if not settings.jwt_secret:
        settings.jwt_secret = secrets.token_urlsafe(48)
        logger.warning(
            "JWT_SECRET is not set; using a random secret for this run. "
            "Sessions will not survive a backend restart."
        )
    return settings
