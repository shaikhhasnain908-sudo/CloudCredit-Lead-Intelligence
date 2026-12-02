"""APScheduler integration for periodic and manual cloud-credit crawler runs."""

import asyncio
from datetime import datetime, timezone
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError
from app.crawlers import CrawlerCredentialsMissingError, RawPost, get_crawler
from app.crawlers.base import BaseCrawler
from app.db.seed import seed_default_crawler_settings
from app.db.session import get_session_factory
from app.models.crawler_run import CrawlerRun
from app.models.crawler_settings import CrawlerSettings
from app.models.enums import CrawlerRunStatus, Platform
from app.services.dedupe import normalize_source_url
from app.services.keyword_engine import KeywordEngine
from app.services.pipeline import process_raw_posts

logger = logging.getLogger(__name__)

_PRESET_INTERVALS: dict[str, int] = {
    "1h": 1,
    "hourly": 1,
    "every 1h": 1,
    "6h": 6,
    "every 6h": 6,
    "12h": 12,
    "every 12h": 12,
    "24h": 24,
    "daily": 24,
    "every 24h": 24,
}


def build_trigger(frequency: str) -> IntervalTrigger | CronTrigger:
    """Parse preset intervals ('1h', 'hourly', '6h', '12h', '24h', 'daily') or 5-field cron."""
    cleaned = frequency.strip().lower()
    if cleaned in _PRESET_INTERVALS:
        return IntervalTrigger(hours=_PRESET_INTERVALS[cleaned], timezone=timezone.utc)
    try:
        return CronTrigger.from_crontab(frequency.strip(), timezone=timezone.utc)
    except ValueError as exc:
        raise ValueError(
            f"Unsupported frequency '{frequency}'. Use hourly/1h/6h/12h/24h/daily or a 5-field cron expression."
        ) from exc


class CrawlerScheduler:
    """Manages recurring and manual crawler runs with non-overlapping lock protection."""

    JOB_ID = "cloudcredit_periodic_crawl"

    def __init__(self) -> None:
        self.scheduler = AsyncIOScheduler(timezone=timezone.utc)
        self._run_lock = asyncio.Lock()
        self._is_running: bool = False
        self._active_platforms: list[str] = []
        self._started: bool = False

    @property
    def is_running(self) -> bool:
        return self._is_running or self._run_lock.locked()

    @property
    def active_platforms(self) -> list[str]:
        return list(self._active_platforms)

    @property
    def scheduler_running(self) -> bool:
        return self._started and self.scheduler.running

    def start(self) -> None:
        """Start APScheduler and schedule periodic crawl job from DB settings."""
        if self._started and self.scheduler.running:
            return
        self.scheduler = AsyncIOScheduler(timezone=timezone.utc)
        self.scheduler.start()
        self._started = True

        session_factory = get_session_factory()
        with session_factory() as db:
            settings_row = db.scalar(select(CrawlerSettings).limit(1))
            if settings_row is None:
                settings_row = seed_default_crawler_settings(db)
            self.reschedule_from_settings(db, settings_row)
        logger.info("CrawlerScheduler started")

    def shutdown(self) -> None:
        """Stop APScheduler cleanly on application shutdown."""
        if self._started and self.scheduler.running:
            self.scheduler.shutdown(wait=False)
        self._started = False
        logger.info("CrawlerScheduler stopped")

    def reschedule_from_settings(
        self, db: Session, settings_row: CrawlerSettings
    ) -> CrawlerSettings:
        """Update the APScheduler job immediately when crawler_settings change."""
        trigger = build_trigger(settings_row.frequency)
        now = datetime.now(timezone.utc)

        self.scheduler.add_job(
            self._scheduled_job_entrypoint,
            trigger=trigger,
            id=self.JOB_ID,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        job = self.scheduler.get_job(self.JOB_ID)
        next_run = getattr(job, "next_run_time", None) if job is not None else None
        if next_run is None:
            next_run = trigger.get_next_fire_time(None, now)

        settings_row.next_run_at = next_run
        db.commit()
        db.refresh(settings_row)
        logger.info(
            "Rescheduled crawler job",
            extra={
                "frequency": settings_row.frequency,
                "next_run_at": next_run.isoformat() if next_run else None,
            },
        )
        return settings_row

    async def _scheduled_job_entrypoint(self) -> None:
        try:
            await self.run_crawl(platforms=None, triggered_by="scheduler")
        except Exception as exc:
            logger.exception("Scheduled crawl tick failed", exc_info=exc)

    def _build_crawler(self, platform: Platform) -> BaseCrawler:
        return get_crawler(platform, settings=get_settings())

    async def run_crawl(
        self,
        platforms: list[Platform] | None = None,
        *,
        triggered_by: str = "manual",
    ) -> list[CrawlerRun]:
        """Execute a crawl across enabled (or requested) platforms with overlap locking."""
        if self._run_lock.locked():
            if triggered_by == "manual":
                raise ConflictError("A crawler run is already in progress.")
            logger.warning("Skipping scheduled crawler tick because a run is already active")
            return []

        async with self._run_lock:
            self._is_running = True
            run_ids: list[int] = []
            session_factory = get_session_factory()

            try:
                with session_factory() as db:
                    settings_row = db.scalar(select(CrawlerSettings).limit(1))
                    if settings_row is None:
                        settings_row = seed_default_crawler_settings(db)

                    enabled_map = settings_row.enabled_platforms or {}
                    max_posts = max(1, int(settings_row.max_posts_per_run))

                    if platforms:
                        target_platforms = list(dict.fromkeys(platforms))
                    else:
                        target_platforms = [
                            p
                            for p in (Platform.LINKEDIN, Platform.QUORA, Platform.REDDIT)
                            if enabled_map.get(p.value, True)
                        ]

                    self._active_platforms = [p.value for p in target_platforms]

                for platform in target_platforms:
                    run_id = await self._execute_platform_run(platform, max_posts=max_posts)
                    run_ids.append(run_id)

                with session_factory() as db:
                    settings_row = db.scalar(select(CrawlerSettings).limit(1))
                    if settings_row is not None:
                        settings_row.last_run_at = datetime.now(timezone.utc)
                        job = self.scheduler.get_job(self.JOB_ID)
                        if job is not None and getattr(job, "next_run_time", None) is not None:
                            settings_row.next_run_at = job.next_run_time
                        else:
                            trigger = build_trigger(settings_row.frequency)
                            settings_row.next_run_at = trigger.get_next_fire_time(
                                None, settings_row.last_run_at
                            )
                        db.commit()

                    if not run_ids:
                        return []
                    runs = list(
                        db.scalars(
                            select(CrawlerRun)
                            .where(CrawlerRun.id.in_(run_ids))
                            .order_by(CrawlerRun.id.asc())
                        ).all()
                    )
                    for run in runs:
                        db.expunge(run)
                    return runs
            finally:
                self._is_running = False
                self._active_platforms = []

    async def _execute_platform_run(self, platform: Platform, *, max_posts: int) -> int:
        session_factory = get_session_factory()
        with session_factory() as db:
            run = CrawlerRun(
                platform=platform.value,
                started_at=datetime.now(timezone.utc),
                status=CrawlerRunStatus.RUNNING.value,
            )
            db.add(run)
            db.commit()
            db.refresh(run)
            run_id = run.id

        try:
            with session_factory() as db:
                active_keywords = KeywordEngine.get_active_keywords(db, platform=platform)
                keyword_terms = [kw.term for kw in active_keywords]

            if not keyword_terms:
                with session_factory() as db:
                    run_row = db.get(CrawlerRun, run_id)
                    assert run_row is not None
                    run_row.finished_at = datetime.now(timezone.utc)
                    run_row.status = CrawlerRunStatus.SKIPPED.value
                    run_row.error_message = "No active keywords configured for platform."
                    db.commit()
                return run_id

            crawler = self._build_crawler(platform)
            collected: list[RawPost] = []
            seen_urls: set[str] = set()
            # Allocate fair per-keyword quota (newest keywords first) so every active term is searched
            ordered_keywords = sorted(active_keywords, key=lambda kw: kw.id, reverse=True)
            num_terms = len(ordered_keywords)
            base_quota = max_posts // num_terms
            remainder = max_posts % num_terms

            for idx, kw in enumerate(ordered_keywords):
                remaining = max_posts - len(collected)
                if remaining <= 0:
                    break
                kw_quota = base_quota + (1 if idx < remainder else 0)
                if kw_quota <= 0:
                    continue
                batch = await crawler.search(kw.term, limit=min(remaining, kw_quota))
                for post in batch:
                    norm = normalize_source_url(post.url)
                    if norm in seen_urls:
                        continue
                    seen_urls.add(norm)
                    collected.append(post)
                    if len(collected) >= max_posts:
                        break

            with session_factory() as db:
                result = await process_raw_posts(
                    collected,
                    platform,
                    db=db,
                    keywords=active_keywords,
                )
                run_row = db.get(CrawlerRun, run_id)
                assert run_row is not None
                run_row.finished_at = datetime.now(timezone.utc)
                run_row.posts_fetched = result.fetched
                run_row.leads_created = result.created
                run_row.duplicates_skipped = result.duplicates
                if result.errors > 0:
                    run_row.status = CrawlerRunStatus.PARTIAL.value
                    run_row.error_message = f"{result.errors} post(s) failed AI extraction."
                else:
                    run_row.status = CrawlerRunStatus.SUCCESS.value
                db.commit()

        except CrawlerCredentialsMissingError as exc:
            logger.warning(
                "Skipping crawler run due to missing credentials",
                extra={"platform": platform.value, "reason": str(exc)},
            )
            with session_factory() as db:
                run_row = db.get(CrawlerRun, run_id)
                if run_row is not None:
                    run_row.finished_at = datetime.now(timezone.utc)
                    run_row.status = CrawlerRunStatus.SKIPPED.value
                    run_row.error_message = str(exc)
                    db.commit()

        except Exception as exc:
            logger.exception(
                "Crawler run failed for platform",
                extra={"platform": platform.value, "error": str(exc)},
            )
            with session_factory() as db:
                run_row = db.get(CrawlerRun, run_id)
                if run_row is not None:
                    run_row.finished_at = datetime.now(timezone.utc)
                    run_row.status = CrawlerRunStatus.FAILED.value
                    run_row.error_message = str(exc)
                    db.commit()

        return run_id


_scheduler_singleton: CrawlerScheduler | None = None


def get_crawler_scheduler() -> CrawlerScheduler:
    """Return the process-wide CrawlerScheduler instance."""
    global _scheduler_singleton
    if _scheduler_singleton is None:
        _scheduler_singleton = CrawlerScheduler()
    return _scheduler_singleton
