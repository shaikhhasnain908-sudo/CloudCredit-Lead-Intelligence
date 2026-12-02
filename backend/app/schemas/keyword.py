"""Keyword Pydantic v2 schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

_ALLOWED_SCOPES = {"ALL", "LINKEDIN", "QUORA", "REDDIT"}
_ALLOWED_CLOUD_TAGS = {"AWS", "GCP", "AZURE", "GENERAL"}


def _validate_scopes(scopes: list[str]) -> list[str]:
    cleaned: list[str] = []
    for scope in scopes:
        upper = scope.strip().upper()
        if upper not in _ALLOWED_SCOPES:
            raise ValueError(f"Unsupported platform_scope '{scope}'. Allowed: {sorted(_ALLOWED_SCOPES)}")
        if upper not in cleaned:
            cleaned.append(upper)
    if not cleaned:
        raise ValueError("platform_scope must contain at least one entry")
    if "ALL" in cleaned:
        return ["ALL"]
    return cleaned


def _validate_cloud_tag(tag: str) -> str:
    upper = tag.strip().upper()
    if upper not in _ALLOWED_CLOUD_TAGS:
        raise ValueError(f"Unsupported cloud_tag '{tag}'. Allowed: {sorted(_ALLOWED_CLOUD_TAGS)}")
    return upper


class KeywordCreate(BaseModel):
    term: str = Field(..., min_length=2, max_length=255)
    platform_scope: list[str] = Field(default_factory=lambda: ["ALL"])
    cloud_tag: str = Field(default="GENERAL", max_length=32)
    is_active: bool = True

    @field_validator("term")
    @classmethod
    def clean_term(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Keyword term must be at least 2 characters")
        return cleaned

    @field_validator("platform_scope")
    @classmethod
    def check_scopes(cls, value: list[str]) -> list[str]:
        return _validate_scopes(value)

    @field_validator("cloud_tag")
    @classmethod
    def check_cloud_tag(cls, value: str) -> str:
        return _validate_cloud_tag(value)


class KeywordUpdate(BaseModel):
    term: str | None = Field(default=None, min_length=2, max_length=255)
    platform_scope: list[str] | None = None
    cloud_tag: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None

    @field_validator("term")
    @classmethod
    def clean_term(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Keyword term must be at least 2 characters")
        return cleaned

    @field_validator("platform_scope")
    @classmethod
    def check_scopes(cls, value: list[str] | None) -> list[str] | None:
        return _validate_scopes(value) if value is not None else None

    @field_validator("cloud_tag")
    @classmethod
    def check_cloud_tag(cls, value: str | None) -> str | None:
        return _validate_cloud_tag(value) if value is not None else None


class KeywordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    term: str
    platform_scope: list[str]
    cloud_tag: str
    is_active: bool
    created_at: datetime
