"""Crawler execution Pydantic v2 schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.enums import CrawlerRunStatus, Platform


class CrawlerTriggerRequest(BaseModel):
    platforms: list[Platform] | None = None
    mode: Literal["auto", "live", "demo"] | None = None


class CrawlerRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    started_at: datetime
    finished_at: datetime | None
    status: CrawlerRunStatus
    posts_fetched: int
    leads_created: int
    duplicates_skipped: int
    filtered_out: int = 0
    dropped_old: int = 0
    error_message: str | None


class CrawlerRunListResponse(BaseModel):
    items: list[CrawlerRunRead]
    total: int
    limit: int
    offset: int


class CrawlerStatusResponse(BaseModel):
    status: Literal["running", "idle"]
    active_platforms: list[str]
    scheduler_running: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    last_run: CrawlerRunRead | None = None
