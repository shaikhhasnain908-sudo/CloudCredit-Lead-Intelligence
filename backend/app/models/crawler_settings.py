"""CrawlerSettings ORM model storing crawler cadence and platform toggles."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def default_enabled_platforms() -> dict[str, bool]:
    return {"LINKEDIN": True, "QUORA": True, "REDDIT": True}


class CrawlerSettings(Base):
    __tablename__ = "crawler_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    frequency: Mapped[str] = mapped_column(String(64), nullable=False, default="1h")
    enabled_platforms: Mapped[dict[str, bool]] = mapped_column(
        JSON, nullable=False, default=default_enabled_platforms
    )
    fetch_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="auto", server_default="auto"
    )
    max_posts_per_run: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
