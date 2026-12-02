"""Lead intelligence statistics router (protected)."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.db.session import get_db
from app.schemas.crawler import CrawlerRunRead
from app.services.lead_queries import (
    LeadFilterParams,
    compute_lead_stats,
    get_lead_filter_params,
)

router = APIRouter(
    prefix="/stats",
    tags=["Statistics"],
    dependencies=[Depends(get_current_admin)],
)


class DailyTrendPoint(BaseModel):
    date: str
    count: int
    hot: int
    warm: int
    cold: int


class KeywordCount(BaseModel):
    keyword: str
    count: int


class StatsSummary(BaseModel):
    total_leads: int
    hot_leads: int
    warm_leads: int
    cold_leads: int
    by_platform: dict[str, int]
    by_cloud_provider: dict[str, int]
    by_status: dict[str, int]
    trend_by_day: list[DailyTrendPoint]
    top_keywords: list[KeywordCount]
    today_new_leads: int
    last_run: CrawlerRunRead | None = None


@router.get("", response_model=StatsSummary, summary="Get lead intelligence statistics")
def get_stats_summary(
    filters: LeadFilterParams = Depends(get_lead_filter_params),
    db: Session = Depends(get_db),
) -> StatsSummary:
    data = compute_lead_stats(db, filters)
    return StatsSummary.model_validate(data)
