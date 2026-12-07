"""Application configuration via pydantic-settings (no hardcoded secrets)."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMProvider(StrEnum):
    GEMINI = "gemini"
    ANTHROPIC = "anthropic"
    OPENAI = "openai"

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_DIR = Path(__file__).resolve().parents[2]


def _resolve_env_files() -> tuple[str, ...]:
    candidates = [_PROJECT_ROOT / ".env", _BACKEND_DIR / ".env"]
    return tuple(str(path) for path in candidates if path.exists())


class Settings(BaseSettings):
    """Typed environment-backed runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=_resolve_env_files(),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "CloudCredit Lead Intelligence"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    DEMO_MODE: bool = True

    # Database
    USE_SQLITE: bool = True
    SQLITE_URL: str = "sqlite:///./cloudcredit_dev.db"
    DATABASE_URL: str | None = None

    # Security / Auth (must be provided via environment; never hardcoded)
    JWT_SECRET_KEY: str = Field(..., min_length=16)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, ge=5, le=10080)
    ADMIN_EMAIL: str = Field(..., min_length=3)
    ADMIN_PASSWORD: str = Field(..., min_length=8)

    # Provider-agnostic LLM settings
    LLM_PROVIDER: LLMProvider = LLMProvider.GEMINI
    LLM_MODEL: str | None = None
    GEMINI_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None

    # Social / Search crawler API credentials
    REDDIT_CLIENT_ID: str | None = None
    REDDIT_CLIENT_SECRET: str | None = None
    REDDIT_USER_AGENT: str = "CloudCreditLeadIntelligence/0.1"
    SERP_API_KEY: str | None = None
    CRAWLER_USER_AGENT: str = "CloudCreditLeadIntelligence/0.1 (+https://cloudcredit.io)"
    ENABLE_PLAYWRIGHT: bool = False
    PUBLIC_LIVE_FALLBACK: bool = False

    # Crawler data limits & rolling 24h window
    LEAD_WINDOW_HOURS: int = Field(default=24, ge=1, le=720)
    REDDIT_MAX_POSTS_PER_KEYWORD: int = Field(default=200, ge=1, le=1000)
    SERP_MAX_PAGES: int = Field(default=5, ge=1, le=20)
    MAX_POSTS_PER_RUN_DEFAULT: int = Field(default=200, ge=10, le=2000)
    CRAWLER_DEFAULT_FREQUENCY: str = "1h"

    # Rate-limiting & retry configuration
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = Field(default=60, ge=1, le=5000)
    CRAWLER_RATE_LIMIT_DELAY_SECONDS: float = Field(default=2.0, ge=0.0, le=60.0)
    CRAWLER_MAX_RETRIES: int = Field(default=3, ge=0, le=10)

    # CORS & Logging
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["json", "console"] = "console"

    @field_validator("ADMIN_EMAIL")
    @classmethod
    def validate_admin_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("ADMIN_EMAIL must be a valid email address")
        return cleaned

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        upper = value.strip().upper()
        if upper not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"Unsupported LOG_LEVEL: {value}")
        return upper

    @model_validator(mode="after")
    def validate_database_selection(self) -> "Settings":
        if not self.USE_SQLITE and not self.DATABASE_URL:
            raise ValueError("DATABASE_URL must be configured when USE_SQLITE is false")
        return self

    @property
    def effective_database_url(self) -> str:
        """Return active SQLAlchemy connection URI for SQLite or PostgreSQL."""
        if self.USE_SQLITE:
            return self.SQLITE_URL
        assert self.DATABASE_URL is not None
        if self.DATABASE_URL.startswith("postgresql://"):
            return self.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
        return self.DATABASE_URL

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def active_llm_api_key(self) -> str | None:
        if self.LLM_PROVIDER == LLMProvider.GEMINI:
            return self.GEMINI_API_KEY
        if self.LLM_PROVIDER == LLMProvider.ANTHROPIC:
            return self.ANTHROPIC_API_KEY
        return self.OPENAI_API_KEY


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
