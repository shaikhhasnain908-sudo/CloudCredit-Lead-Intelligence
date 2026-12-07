"""Crawler settings Pydantic v2 schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import Platform
from app.schemas.keyword import KeywordRead

_VALID_PLATFORM_KEYS = {p.value for p in Platform}


class PlatformCapability(BaseModel):
    configured: bool
    mode: Literal["demo", "live", "limited"]
    hint: str
    source_engine: str = "mock"


class CrawlerSettingsUpdate(BaseModel):
    frequency: str | None = Field(default=None, min_length=2, max_length=64)
    enabled_platforms: dict[str, bool] | None = None
    fetch_mode: Literal["auto", "live", "demo"] | None = None
    max_posts_per_run: int | None = Field(default=None, ge=1, le=2000)

    @field_validator("frequency")
    @classmethod
    def validate_frequency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from app.services.scheduler import build_trigger

        build_trigger(value)
        return value.strip()

    @field_validator("enabled_platforms")
    @classmethod
    def validate_enabled_platforms(cls, value: dict[str, bool] | None) -> dict[str, bool] | None:
        if value is None:
            return None
        normalized: dict[str, bool] = {}
        for k, v in value.items():
            upper = k.strip().upper()
            if upper not in _VALID_PLATFORM_KEYS:
                raise ValueError(
                    f"Unsupported platform '{k}'. Allowed: {sorted(_VALID_PLATFORM_KEYS)}"
                )
            normalized[upper] = bool(v)
        return normalized


class CrawlerSettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    frequency: str
    enabled_platforms: dict[str, bool]
    fetch_mode: Literal["auto", "live", "demo"] = "auto"
    max_posts_per_run: int
    last_run_at: datetime | None
    next_run_at: datetime | None
    updated_at: datetime


class CrawlerSettingsWithKeywordsRead(CrawlerSettingsRead):
    demo_mode: bool
    effective_fetch_mode: Literal["live", "demo"] = "demo"
    public_live_fallback: bool = False
    llm_mode: Literal["api_key", "heuristic_fallback", "demo"] = "demo"
    platform_status: dict[str, PlatformCapability]
    keywords: list[KeywordRead]


class ConnectorHealthItem(BaseModel):
    name: str
    category: Literal["core", "llm", "crawler"]
    status: Literal["working", "fallback_active", "key_missing", "degraded"]
    key_configured: bool
    engine: str
    detail: str
    latency_ms: int | None = None


class ConnectorsHealthResponse(BaseModel):
    overall_status: Literal["ready", "degraded"]
    effective_fetch_mode: Literal["live", "demo"]
    checked_at: datetime
    connectors: list[ConnectorHealthItem]
