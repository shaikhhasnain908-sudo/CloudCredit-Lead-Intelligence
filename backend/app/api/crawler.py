"""Crawler orchestration, run history, and live status router (protected)."""

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.db.seed import seed_default_crawler_settings
from app.db.session import get_db
from app.models.crawler_run import CrawlerRun
from app.models.crawler_settings import CrawlerSettings
from app.schemas.crawler import (
    CrawlerRunListResponse,
    CrawlerRunRead,
    CrawlerStatusResponse,
    CrawlerTriggerRequest,
)
from app.services.scheduler import get_crawler_scheduler

router = APIRouter(
    prefix="/crawler",
    tags=["Crawler"],
    dependencies=[Depends(get_current_admin)],
)


@router.post("/run", response_model=list[CrawlerRunRead], summary="Trigger a manual crawler run")
async def trigger_manual_crawler_run(
    payload: CrawlerTriggerRequest | None = Body(default=None),
) -> list[CrawlerRun]:
    """Run the discovery crawler immediately for all enabled or specified platforms."""
    scheduler = get_crawler_scheduler()
    platforms = payload.platforms if payload is not None else None
    return await scheduler.run_crawl(platforms=platforms, triggered_by="manual")


@router.get("/runs", response_model=CrawlerRunListResponse, summary="List paginated crawler runs")
def list_crawler_runs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CrawlerRunListResponse:
    total = db.scalar(select(func.count()).select_from(CrawlerRun)) or 0
    rows = db.scalars(
        select(CrawlerRun)
        .order_by(CrawlerRun.started_at.desc(), CrawlerRun.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return CrawlerRunListResponse(
        items=[CrawlerRunRead.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/status", response_model=CrawlerStatusResponse, summary="Get live crawler scheduler status")
def get_crawler_status(db: Session = Depends(get_db)) -> CrawlerStatusResponse:
    scheduler = get_crawler_scheduler()
    settings_row = db.scalar(select(CrawlerSettings).limit(1))
    if settings_row is None:
        settings_row = seed_default_crawler_settings(db)

    last_run = db.scalar(
        select(CrawlerRun).order_by(CrawlerRun.started_at.desc(), CrawlerRun.id.desc()).limit(1)
    )
    return CrawlerStatusResponse(
        status="running" if scheduler.is_running else "idle",
        active_platforms=scheduler.active_platforms,
        scheduler_running=scheduler.scheduler_running,
        last_run_at=settings_row.last_run_at,
        next_run_at=settings_row.next_run_at,
        last_run=CrawlerRunRead.model_validate(last_run) if last_run is not None else None,
    )
