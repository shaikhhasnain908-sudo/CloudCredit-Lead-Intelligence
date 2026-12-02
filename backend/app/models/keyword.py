"""Keyword ORM model for search terms monitored across platforms."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Keyword(Base):
    __tablename__ = "keywords"
    __table_args__ = (Index("ix_keywords_term", "term"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    platform_scope: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=lambda: ["ALL"]
    )
    cloud_tag: Mapped[str] = mapped_column(String(32), nullable=False, default="GENERAL")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
