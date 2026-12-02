"""Crawler settings router with live APScheduler rescheduling (protected)."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import get_settings
from app.db.seed import seed_default_crawler_settings
from app.db.session import get_db
from app.models.crawler_settings import CrawlerSettings
from app.models.keyword import Keyword
from app.schemas.keyword import KeywordRead
from app.schemas.settings import (
    CrawlerSettingsRead,
    CrawlerSettingsUpdate,
    CrawlerSettingsWithKeywordsRead,
    PlatformCapability,
)
from app.services.scheduler import get_crawler_scheduler

router = APIRouter(
    prefix="/settings",
    tags=["Settings"],
    dependencies=[Depends(get_current_admin)],
)


def _get_or_seed_settings(db: Session) -> CrawlerSettings:
    row = db.scalar(select(CrawlerSettings).limit(1))
    if row is None:
        row = seed_default_crawler_settings(db)
    return row


def _build_platform_status() -> dict[str, PlatformCapability]:
    cfg = get_settings()
    has_reddit = bool(
        cfg.REDDIT_CLIENT_ID
        and cfg.REDDIT_CLIENT_ID.strip()
        and cfg.REDDIT_CLIENT_SECRET
        and cfg.REDDIT_CLIENT_SECRET.strip()
    )
    has_serp = bool(cfg.SERP_API_KEY and cfg.SERP_API_KEY.strip())

    if cfg.DEMO_MODE:
        return {
            "LINKEDIN": PlatformCapability(
                configured=has_serp,
                mode="demo",
                hint=(
                    "Running in DEMO_MODE (deterministic mock posts). SerpAPI key also configured."
                    if has_serp
                    else "API key missing — running in DEMO_MODE (manual CSV/JSON import also supported)."
                ),
            ),
            "QUORA": PlatformCapability(
                configured=has_serp,
                mode="demo",
                hint=(
                    "Running in DEMO_MODE (deterministic mock posts). SerpAPI key also configured."
                    if has_serp
                    else "API key missing — running in DEMO_MODE."
                ),
            ),
            "REDDIT": PlatformCapability(
                configured=has_reddit,
                mode="demo",
                hint=(
                    "Running in DEMO_MODE (deterministic mock posts). Reddit PRAW keys also configured."
                    if has_reddit
                    else "API key missing — running in DEMO_MODE."
                ),
            ),
        }

    return {
        "LINKEDIN": PlatformCapability(
            configured=has_serp,
            mode="live" if has_serp else "limited",
            hint=(
                "SerpAPI public LinkedIn search configured (plus manual CSV/JSON import)."
                if has_serp
                else "SERP_API_KEY missing — automated search skipped; use manual CSV/JSON import."
            ),
        ),
        "QUORA": PlatformCapability(
            configured=has_serp,
            mode="live" if has_serp else "limited",
            hint=(
                "SerpAPI public Quora search configured."
                if has_serp
                else "SERP_API_KEY missing — live Quora crawl will be skipped."
            ),
        ),
        "REDDIT": PlatformCapability(
            configured=has_reddit,
            mode="live" if has_reddit else "limited",
            hint=(
                "Official Reddit API (PRAW) credentials configured."
                if has_reddit
                else "REDDIT_CLIENT_ID / SECRET missing — live Reddit crawl will be skipped."
            ),
        ),
    }


def _build_full_settings_response(
    db: Session, settings_row: CrawlerSettings
) -> CrawlerSettingsWithKeywordsRead:
    cfg = get_settings()
    keywords = list(db.scalars(select(Keyword).order_by(Keyword.id.asc())).all())
    return CrawlerSettingsWithKeywordsRead(
        id=settings_row.id,
        frequency=settings_row.frequency,
        enabled_platforms=settings_row.enabled_platforms,
        max_posts_per_run=settings_row.max_posts_per_run,
        last_run_at=settings_row.last_run_at,
        next_run_at=settings_row.next_run_at,
        updated_at=settings_row.updated_at,
        demo_mode=cfg.DEMO_MODE,
        platform_status=_build_platform_status(),
        keywords=[KeywordRead.model_validate(k) for k in keywords],
    )


@router.get("", response_model=CrawlerSettingsRead, include_in_schema=False)
def get_crawler_settings_legacy(db: Session = Depends(get_db)) -> CrawlerSettings:
    return _get_or_seed_settings(db)


@router.get(
    "/crawler",
    response_model=CrawlerSettingsWithKeywordsRead,
    summary="Get crawler schedule, platforms, limits, and keywords",
)
def get_crawler_settings(db: Session = Depends(get_db)) -> CrawlerSettingsWithKeywordsRead:
    settings_row = _get_or_seed_settings(db)
    return _build_full_settings_response(db, settings_row)


@router.put(
    "/crawler",
    response_model=CrawlerSettingsWithKeywordsRead,
    summary="Update crawler settings and reschedule immediately",
)
def update_crawler_settings(
    payload: CrawlerSettingsUpdate,
    db: Session = Depends(get_db),
) -> CrawlerSettingsWithKeywordsRead:
    settings_row = _get_or_seed_settings(db)

    if payload.frequency is not None:
        settings_row.frequency = payload.frequency
    if payload.enabled_platforms is not None:
        merged = dict(settings_row.enabled_platforms or {})
        merged.update(payload.enabled_platforms)
        settings_row.enabled_platforms = merged
    if payload.max_posts_per_run is not None:
        settings_row.max_posts_per_run = payload.max_posts_per_run

    db.commit()
    db.refresh(settings_row)

    settings_row = get_crawler_scheduler().reschedule_from_settings(db, settings_row)
    return _build_full_settings_response(db, settings_row)
