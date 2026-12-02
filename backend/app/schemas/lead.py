"""Lead Pydantic v2 schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import CloudProvider, LeadScore, LeadStatus, Platform


class LeadBase(BaseModel):
    platform: Platform
    source_url: str = Field(..., min_length=1, max_length=1024)
    author_name: str | None = Field(default=None, max_length=255)
    author_handle: str | None = Field(default=None, max_length=255)
    company: str | None = Field(default=None, max_length=255)
    post_text: str = Field(..., min_length=1)
    post_summary: str | None = None
    requirement: str | None = None
    cloud_providers: list[CloudProvider] = Field(..., min_length=1)
    score: LeadScore
    score_reason: str | None = None
    confidence: int = Field(default=0, ge=0, le=100)
    keyword_matched: str | None = Field(default=None, max_length=255)
    status: LeadStatus = LeadStatus.NEW
    notes: str | None = None
    date_posted: datetime | None = None

    @field_validator("cloud_providers")
    @classmethod
    def deduplicate_cloud_providers(cls, value: list[CloudProvider]) -> list[CloudProvider]:
        seen: list[CloudProvider] = []
        for item in value:
            if item not in seen:
                seen.append(item)
        return seen


class LeadCreate(LeadBase):
    content_hash: str = Field(..., min_length=16, max_length=64)
    raw_llm_output: dict[str, Any] | None = None
    date_found: datetime | None = None


class LeadUpdate(BaseModel):
    status: LeadStatus | None = None
    notes: str | None = None
    score: LeadScore | None = None


class LeadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: Platform
    source_url: str
    content_hash: str
    author_name: str | None
    author_handle: str | None
    company: str | None
    post_text: str
    post_summary: str | None
    requirement: str | None
    cloud_provider: str
    cloud_providers: list[CloudProvider]
    score: LeadScore
    score_reason: str | None
    confidence: int
    keyword_matched: str | None
    status: LeadStatus
    notes: str | None
    raw_llm_output: dict[str, Any] | None
    date_posted: datetime | None
    date_found: datetime
    created_at: datetime
    updated_at: datetime


class LeadListResponse(BaseModel):
    items: list[LeadRead]
    total: int
    limit: int
    offset: int


class LeadImportItem(BaseModel):
    url: str = Field(..., min_length=1, max_length=1024)
    text: str = Field(..., min_length=1)
    author_name: str | None = Field(default=None, max_length=255)
    author_handle: str | None = Field(default=None, max_length=255)
    posted_at: datetime | None = None
    platform: Platform | None = None


class LeadImportRequest(BaseModel):
    platform: Platform = Platform.LINKEDIN
    items: list[LeadImportItem] = Field(..., min_length=1)
