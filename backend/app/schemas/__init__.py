"""Pydantic v2 schema registry."""

from app.schemas.auth import LoginRequest, TokenResponse, UserRead
from app.schemas.common import ErrorDetail, ErrorResponse, HealthResponse, MessageResponse
from app.schemas.crawler import CrawlerRunRead, CrawlerTriggerRequest
from app.schemas.keyword import KeywordCreate, KeywordRead, KeywordUpdate
from app.schemas.lead import LeadCreate, LeadListResponse, LeadRead, LeadUpdate
from app.schemas.settings import CrawlerSettingsRead, CrawlerSettingsUpdate

__all__ = [
    "CrawlerRunRead",
    "CrawlerSettingsRead",
    "CrawlerSettingsUpdate",
    "CrawlerTriggerRequest",
    "ErrorDetail",
    "ErrorResponse",
    "HealthResponse",
    "KeywordCreate",
    "KeywordRead",
    "KeywordUpdate",
    "LeadCreate",
    "LeadListResponse",
    "LeadRead",
    "LeadUpdate",
    "LoginRequest",
    "MessageResponse",
    "TokenResponse",
    "UserRead",
]
