"""APScheduler integration for periodic and manual cloud-credit crawler runs."""

import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
from app.crawlers import CrawlerCredentialsMissingError, RawPost, get_crawler
from app.crawlers.base import BaseCrawler
from app.crawlers.live_public import clear_live_caches
from app.db.seed import seed_default_crawler_settings
from app.db.session import get_session_factory
from app.models.crawler_run import CrawlerRun
from app.models.crawler_settings import CrawlerSettings
from app.models.enums import CrawlerRunStatus, Platform
from app.services.ai_extractor import AILeadExtractor
from app.services.dedupe import normalize_source_url
from app.services.intent_filter import IntentFilter, is_profile_or_non_post
from app.services.keyword_engine import KeywordEngine
from app.services.llm_provider import MockLLMAdapter
from app.services.pipeline import process_raw_posts

logger = logging.getLogger(__name__)


def purge_non_live_leads(db: Session, *, max_age_hours: float = 24.0) -> int:
    """Remove profile/non-post items and leads older than `max_age_hours` in live mode."""
    from app.models.lead import Lead

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours)
    deleted = 0
    for lead in list(db.scalars(select(Lead)).all()):
        dt = lead.date_posted
        aware_dt = (dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)) if dt is not None else None
        if (
            is_profile_or_non_post(lead.source_url, lead.post_text)
            or IntentFilter.is_advice_or_offer(lead.post_text)
            or aware_dt is None
            or aware_dt < cutoff
        ):
            db.delete(lead)
            deleted += 1
    if deleted:
        db.commit()
        logger.info("Purged stale or profile leads in live mode", extra={"deleted": deleted})
    return deleted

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


def resolve_fetch_mode(
    cfg: Settings,
    settings_row: CrawlerSettings | None,
    mode_override: str | None = None,
) -> tuple[str, bool]:
    """Resolve effective crawl mode ('live'|'demo') and whether public live fallbacks are active.

    When DEMO_MODE=false, MockCrawler/MockLLMAdapter are strictly disabled and mode is always 'live'.
    """
    if not cfg.DEMO_MODE:
        return ("live", bool(cfg.PUBLIC_LIVE_FALLBACK))

    row_mode = getattr(settings_row, "fetch_mode", "auto") if settings_row is not None else "auto"
    override = mode_override if mode_override in {"live", "demo"} else None

    if override == "demo" or (override is None and row_mode == "demo"):
        return ("demo", False)
    if override == "live" or (override is None and row_mode == "live"):
        return ("live", True if cfg.PUBLIC_LIVE_FALLBACK else True)
    return ("demo", False)


class CrawlerScheduler:
    """Manages recurring and manual crawler runs with non-overlapping lock protection."""

    JOB_ID = "cloudcredit_periodic_crawl"

    def __init__(self) -> None:
        self.scheduler = AsyncIOScheduler(timezone=timezone.utc)
        self._run_lock = asyncio.Lock()
        self._is_running: bool = False
        self._pending_start: bool = False
        self._active_platforms: list[str] = []
        self._started: bool = False
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=60)
        self._background_task: asyncio.Task[Any] | None = None

    @property
    def is_running(self) -> bool:
        return self._is_running or self._pending_start or self._run_lock.locked()

    @property
    def active_platforms(self) -> list[str]:
        return list(self._active_platforms)

    @property
    def scheduler_running(self) -> bool:
        return self._started and self.scheduler.running

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    def recent_events(self) -> list[dict[str, Any]]:
        return list(self._recent_events)

    def _emit(self, event_type: str, **payload: Any) -> None:
        event = {
            "event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        self._recent_events.append(event)
        for queue in list(self._subscribers):
            try:
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(event)
            except Exception:
                pass

    def start(self) -> None:
        """Start APScheduler and schedule periodic crawl job from DB settings."""
        if self._started and self.scheduler.running:
            return
        self.scheduler = AsyncIOScheduler(timezone=timezone.utc)
        self.scheduler.start()
        self._started = True

        session_factory = get_session_factory()
        should_auto_crawl = False
        cfg = get_settings()
        with session_factory() as db:
            settings_row = db.scalar(select(CrawlerSettings).limit(1))
            if settings_row is None:
                settings_row = seed_default_crawler_settings(db)
            self.reschedule_from_settings(db, settings_row)
            effective_mode, _ = resolve_fetch_mode(cfg, settings_row)
            if cfg.APP_ENV != "test" and effective_mode == "live":
                last_at = settings_row.last_run_at
                if last_at is None:
                    should_auto_crawl = True
                else:
                    aware_last = last_at if last_at.tzinfo is not None else last_at.replace(tzinfo=timezone.utc)
                    should_auto_crawl = (datetime.now(timezone.utc) - aware_last) >= timedelta(minutes=15)

        if should_auto_crawl:
            try:
                asyncio.get_running_loop()
                self.start_background_crawl(mode="live", triggered_by="startup")
                logger.info("Scheduled automatic startup <24h live crawl")
            except RuntimeError:
                pass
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

    def _build_crawler(
        self,
        platform: Platform,
        *,
        force_mode: str | None = None,
        public_fallback: bool | None = None,
    ) -> BaseCrawler:
        return get_crawler(
            platform,
            settings=get_settings(),
            force_mode=force_mode,
            public_fallback=public_fallback,
        )

    def start_background_crawl(
        self,
        platforms: list[Platform] | None = None,
        *,
        mode: str | None = None,
        triggered_by: str = "manual",
    ) -> tuple[list[str], str]:
        """Validate non-overlap lock and schedule an immediate background crawl task."""
        if self.is_running:
            raise ConflictError("A crawler run is already in progress.")

        cfg = get_settings()
        session_factory = get_session_factory()
        with session_factory() as db:
            settings_row = db.scalar(select(CrawlerSettings).limit(1))
            if settings_row is None:
                settings_row = seed_default_crawler_settings(db)
            enabled_map = settings_row.enabled_platforms or {}
            if platforms:
                target_platforms = list(dict.fromkeys(platforms))
            else:
                target_platforms = [
                    p
                    for p in (Platform.LINKEDIN, Platform.QUORA, Platform.REDDIT)
                    if enabled_map.get(p.value, True)
                ]
            effective_mode, _ = resolve_fetch_mode(cfg, settings_row, mode)

        self._pending_start = True
        self._active_platforms = [p.value for p in target_platforms]

        async def _runner() -> None:
            try:
                await self.run_crawl(platforms=target_platforms, mode=mode, triggered_by=triggered_by)
            except Exception as exc:
                logger.exception("Background crawler task failed", exc_info=exc)
                self._emit("run_error", error=str(exc))
            finally:
                self._pending_start = False

        self._background_task = asyncio.create_task(_runner())
        return [p.value for p in target_platforms], effective_mode

    async def run_crawl(
        self,
        platforms: list[Platform] | None = None,
        *,
        mode: str | None = None,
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
            self._pending_start = False
            run_ids: list[int] = []
            session_factory = get_session_factory()

            try:
                cfg = get_settings()
                if cfg.APP_ENV != "test":
                    clear_live_caches()
                with session_factory() as db:
                    settings_row = db.scalar(select(CrawlerSettings).limit(1))
                    if settings_row is None:
                        settings_row = seed_default_crawler_settings(db)

                    enabled_map = settings_row.enabled_platforms or {}
                    max_posts = max(1, int(settings_row.max_posts_per_run))
                    effective_mode, use_public_fallback = resolve_fetch_mode(
                        cfg, settings_row, mode
                    )
                    if effective_mode == "live" and cfg.APP_ENV != "test":
                        purge_non_live_leads(db, max_age_hours=24.0)

                    if platforms:
                        target_platforms = list(dict.fromkeys(platforms))
                    else:
                        target_platforms = [
                            p
                            for p in (Platform.LINKEDIN, Platform.QUORA, Platform.REDDIT)
                            if enabled_map.get(p.value, True)
                        ]

                    self._active_platforms = [p.value for p in target_platforms]

                self._emit(
                    "run_started",
                    mode=effective_mode,
                    public_fallback=use_public_fallback,
                    platforms=[p.value for p in target_platforms],
                    triggered_by=triggered_by,
                )

                for platform in target_platforms:
                    run_id = await self._execute_platform_run(
                        platform,
                        max_posts=max_posts,
                        effective_mode=effective_mode,
                        use_public_fallback=use_public_fallback,
                    )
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
                        self._emit(
                            "run_completed",
                            mode=effective_mode,
                            total_fetched=0,
                            total_created=0,
                            total_duplicates=0,
                        )
                        return []
                    runs = list(
                        db.scalars(
                            select(CrawlerRun)
                            .where(CrawlerRun.id.in_(run_ids))
                            .order_by(CrawlerRun.id.asc())
                        ).all()
                    )
                    total_fetched = sum(r.posts_fetched for r in runs)
                    total_created = sum(r.leads_created for r in runs)
                    total_duplicates = sum(r.duplicates_skipped for r in runs)
                    self._emit(
                        "run_completed",
                        mode=effective_mode,
                        total_fetched=total_fetched,
                        total_created=total_created,
                        total_duplicates=total_duplicates,
                    )
                    for run in runs:
                        db.expunge(run)
                    return runs
            finally:
                self._is_running = False
                self._pending_start = False
                self._active_platforms = []

    async def _execute_platform_run(
        self,
        platform: Platform,
        *,
        max_posts: int,
        effective_mode: str = "demo",
        use_public_fallback: bool = False,
    ) -> int:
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

            self._emit(
                "platform_started",
                platform=platform.value,
                run_id=run_id,
                mode=effective_mode,
                keyword_count=len(keyword_terms),
            )

            if not keyword_terms:
                with session_factory() as db:
                    run_row = db.get(CrawlerRun, run_id)
                    assert run_row is not None
                    run_row.finished_at = datetime.now(timezone.utc)
                    run_row.status = CrawlerRunStatus.SKIPPED.value
                    run_row.error_message = "No active keywords configured for platform."
                    db.commit()
                self._emit(
                    "platform_completed",
                    platform=platform.value,
                    run_id=run_id,
                    status=CrawlerRunStatus.SKIPPED.value,
                    posts_fetched=0,
                    leads_created=0,
                    duplicates_skipped=0,
                    filtered_out=0,
                    error_message="No active keywords configured for platform.",
                )
                return run_id

            crawler = self._build_crawler(
                platform,
                force_mode=effective_mode,
                public_fallback=use_public_fallback,
            )
            cfg = get_settings()
            collected: list[RawPost] = []
            seen_urls: set[str] = set()
            ordered_keywords = sorted(active_keywords, key=lambda kw: kw.id, reverse=True)
            uses_serp = (
                effective_mode == "live"
                and bool(cfg.SERP_API_KEY and cfg.SERP_API_KEY.strip())
                and platform in {Platform.LINKEDIN, Platform.QUORA, Platform.REDDIT}
            )
            if effective_mode != "live":
                search_terms = [kw.term for kw in ordered_keywords]
            elif uses_serp:
                search_terms = KeywordEngine.group_serp_queries([kw.term for kw in ordered_keywords])
            else:
                search_terms = KeywordEngine.expand_search_queries([kw.term for kw in ordered_keywords])
            per_kw_limit = (
                max(10, min(max_posts, int(cfg.REDDIT_MAX_POSTS_PER_KEYWORD)))
                if platform == Platform.REDDIT
                else max(10, min(max_posts, 100))
            )
            if effective_mode == "demo":
                per_kw_limit = max(3, min(max_posts, 25))

            sem = asyncio.Semaphore(3)
            lock_collect = asyncio.Lock()

            async def _fetch_term(term: str) -> None:
                async with sem:
                    if len(collected) >= max_posts:
                        return
                    batch = await crawler.search(term, limit=per_kw_limit)
                    new_in_kw = 0
                    async with lock_collect:
                        for post in batch:
                            norm = normalize_source_url(post.url)
                            if norm in seen_urls:
                                continue
                            seen_urls.add(norm)
                            collected.append(post)
                            new_in_kw += 1
                            if len(collected) >= max_posts:
                                break
                        total_now = len(collected)
                    self._emit(
                        "keyword_fetched",
                        platform=platform.value,
                        run_id=run_id,
                        keyword=term,
                        raw_count=new_in_kw,
                        total_collected=total_now,
                    )

            await asyncio.gather(*[_fetch_term(term) for term in search_terms])

            extractor = (
                AILeadExtractor(llm=MockLLMAdapter())
                if (cfg.DEMO_MODE and effective_mode == "demo")
                else None
            )

            with session_factory() as db:
                result = await process_raw_posts(
                    collected,
                    platform,
                    db=db,
                    keywords=active_keywords,
                    extractor=extractor,
                    max_post_age_hours=(float(cfg.LEAD_WINDOW_HOURS) if effective_mode == "live" else None),
                    enforce_window=(effective_mode != "demo"),
                )
                run_row = db.get(CrawlerRun, run_id)
                assert run_row is not None
                run_row.finished_at = datetime.now(timezone.utc)
                run_row.posts_fetched = result.fetched
                run_row.leads_created = result.created
                run_row.duplicates_skipped = result.duplicates
                run_row.filtered_out = result.filtered_out
                run_row.dropped_old = result.dropped_old
                if result.errors > 0 and result.created == 0:
                    run_row.status = CrawlerRunStatus.FAILED.value
                    run_row.error_message = (
                        result.last_error or f"{result.errors} post(s) failed AI extraction."
                    )
                elif result.errors > 0:
                    run_row.status = CrawlerRunStatus.PARTIAL.value
                    run_row.error_message = (
                        f"{result.errors} post(s) failed AI extraction: {result.last_error}"
                        if result.last_error
                        else f"{result.errors} post(s) failed AI extraction."
                    )
                else:
                    run_row.status = CrawlerRunStatus.SUCCESS.value
                final_status = run_row.status
                final_err = run_row.error_message
                db.commit()

            self._emit(
                "platform_completed",
                platform=platform.value,
                run_id=run_id,
                status=final_status,
                posts_fetched=result.fetched,
                leads_created=result.created,
                duplicates_skipped=result.duplicates,
                filtered_out=result.filtered_out,
                dropped_old=result.dropped_old,
                error_message=final_err,
            )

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
            self._emit(
                "platform_completed",
                platform=platform.value,
                run_id=run_id,
                status=CrawlerRunStatus.SKIPPED.value,
                posts_fetched=0,
                leads_created=0,
                duplicates_skipped=0,
                filtered_out=0,
                error_message=str(exc),
            )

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
            self._emit(
                "platform_completed",
                platform=platform.value,
                run_id=run_id,
                status=CrawlerRunStatus.FAILED.value,
                posts_fetched=0,
                leads_created=0,
                duplicates_skipped=0,
                filtered_out=0,
                error_message=str(exc),
            )

        return run_id


_scheduler_singleton: CrawlerScheduler | None = None


def get_crawler_scheduler() -> CrawlerScheduler:
    """Return the process-wide CrawlerScheduler instance."""
    global _scheduler_singleton
    if _scheduler_singleton is None:
        _scheduler_singleton = CrawlerScheduler()
    return _scheduler_singleton
