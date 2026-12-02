"""Domain enumerations shared across models, schemas, and services."""

from enum import StrEnum

from app.core.config import LLMProvider


class Platform(StrEnum):
    LINKEDIN = "LINKEDIN"
    QUORA = "QUORA"
    REDDIT = "REDDIT"


class LeadScore(StrEnum):
    HOT = "HOT"
    WARM = "WARM"
    COLD = "COLD"


class CloudProvider(StrEnum):
    AWS = "AWS"
    GCP = "GCP"
    AZURE = "AZURE"


class LeadStatus(StrEnum):
    NEW = "NEW"
    CONTACTED = "CONTACTED"
    QUALIFIED = "QUALIFIED"
    DISCARDED = "DISCARDED"


class CrawlerRunStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    SKIPPED = "SKIPPED"


class UserRole(StrEnum):
    ADMIN = "admin"


__all__ = [
    "CloudProvider",
    "CrawlerRunStatus",
    "LLMProvider",
    "LeadScore",
    "LeadStatus",
    "Platform",
    "UserRole",
]
