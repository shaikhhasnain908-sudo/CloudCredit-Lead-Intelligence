"""Lead ORM model storing discovered cloud-credit opportunities."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import LeadStatus


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_platform", "platform"),
        Index("ix_leads_score", "score"),
        Index("ix_leads_cloud_provider", "cloud_provider"),
        Index("ix_leads_date_found", "date_found"),
        Index("ix_leads_keyword_matched", "keyword_matched"),
        Index("ix_leads_status", "status"),
        CheckConstraint("confidence >= 0 AND confidence <= 100", name="confidence_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    author_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    author_handle: Mapped[str | None] = mapped_column(String(255), nullable=True)
    company: Mapped[str | None] = mapped_column(String(255), nullable=True)

    post_text: Mapped[str] = mapped_column(Text, nullable=False)
    post_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    requirement: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Canonical comma-separated provider string (indexed) + JSON list for multi-cloud queries
    cloud_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    cloud_providers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    score: Mapped[str] = mapped_column(String(16), nullable=False)
    score_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    keyword_matched: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=LeadStatus.NEW.value
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_llm_output: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    date_posted: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    date_found: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
