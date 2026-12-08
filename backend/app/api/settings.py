"""Crawler settings router with live APScheduler rescheduling (protected)."""

from datetime import datetime, timezone
import time

from fastapi import APIRouter, Depends, Query
import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import get_settings
from app.crawlers.live_public import use_proxy_env
from app.db.seed import seed_default_crawler_settings
from app.db.session import get_db
from app.models.crawler_settings import CrawlerSettings
from app.models.enums import LLMProvider
from app.models.keyword import Keyword
from app.schemas.keyword import KeywordRead
from app.schemas.settings import (
    ConnectorHealthItem,
    ConnectorsHealthResponse,
    CrawlerSettingsRead,
    CrawlerSettingsUpdate,
    CrawlerSettingsWithKeywordsRead,
    PlatformCapability,
)
from app.services.scheduler import get_crawler_scheduler, resolve_fetch_mode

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


def _build_platform_status(settings_row: CrawlerSettings) -> dict[str, PlatformCapability]:
    cfg = get_settings()
    effective_mode, use_public_fallback = resolve_fetch_mode(cfg, settings_row)
    has_reddit = bool(
        cfg.REDDIT_CLIENT_ID
        and cfg.REDDIT_CLIENT_ID.strip()
        and cfg.REDDIT_CLIENT_SECRET
        and cfg.REDDIT_CLIENT_SECRET.strip()
    )
    has_serp = bool(cfg.SERP_API_KEY and cfg.SERP_API_KEY.strip())

    if effective_mode == "demo":
        return {
            "LINKEDIN": PlatformCapability(
                configured=True,
                mode="demo",
                source_engine="mock",
                hint=(
                    "Demo Simulation mode active (deterministic sample leads). "
                    "Switch Fetch Mode to Live Fetching to pull public web discussions."
                ),
            ),
            "QUORA": PlatformCapability(
                configured=True,
                mode="demo",
                source_engine="mock",
                hint=(
                    "Demo Simulation mode active (deterministic sample leads). "
                    "Switch Fetch Mode to Live Fetching to query live Quora threads."
                ),
            ),
            "REDDIT": PlatformCapability(
                configured=True,
                mode="demo",
                source_engine="mock",
                hint=(
                    "Demo Simulation mode active (deterministic sample leads). "
                    "Switch Fetch Mode to Live Fetching for live Arctic Shift/PullPush search."
                ),
            ),
        }

    return {
        "LINKEDIN": PlatformCapability(
            configured=has_serp or use_public_fallback,
            mode="live" if (has_serp or use_public_fallback) else "limited",
            source_engine="serpapi" if has_serp else ("google_news_rss" if use_public_fallback else "none"),
            hint=(
                "Live SerpAPI public LinkedIn search configured (+ manual CSV/JSON import)."
                if has_serp
                else (
                    "Limited Google News RSS (site:linkedin.com/posts) + CSV/JSON import active; configure SERP_API_KEY for full <24h LinkedIn feed search."
                    if use_public_fallback
                    else "SERP_API_KEY missing — automated search skipped; use manual CSV/JSON import."
                )
            ),
        ),
        "QUORA": PlatformCapability(
            configured=has_serp or use_public_fallback,
            mode="live" if (has_serp or use_public_fallback) else "limited",
            source_engine="serpapi" if has_serp else ("google_news_rss" if use_public_fallback else "none"),
            hint=(
                "Live SerpAPI public Quora search configured."
                if has_serp
                else (
                    "Limited Google News RSS (site:quora.com) fallback active; configure SERP_API_KEY for full <24h Quora Q&A search."
                    if use_public_fallback
                    else "SERP_API_KEY missing — live Quora crawl will be skipped."
                )
            ),
        ),
        "REDDIT": PlatformCapability(
            configured=has_serp or has_reddit or use_public_fallback,
            mode="live" if (has_serp or has_reddit or use_public_fallback) else "limited",
            source_engine=(
                "serpapi_primary+praw"
                if (has_serp and has_reddit)
                else (
                    "serpapi_primary"
                    if has_serp
                    else ("praw" if has_reddit else ("arctic_shift_pullpush" if use_public_fallback else "none"))
                )
            ),
            hint=(
                "SerpAPI primary Reddit discovery (site:reddit.com, tbs=qdr:d, posts-only) + optional PRAW configured."
                if (has_serp and has_reddit)
                else (
                    "SerpAPI primary Reddit discovery active (site:reddit.com, tbs=qdr:d, posts-only)."
                    if has_serp
                    else (
                        "Optional Reddit PRAW credentials configured (SerpAPI unset)."
                        if has_reddit
                        else (
                            "Zero-key Arctic Shift Reddit search active; configure SERP_API_KEY for site-wide <24h discovery."
                            if use_public_fallback
                            else "SERP_API_KEY (primary) and REDDIT_CLIENT_ID/SECRET missing — live Reddit crawl will be skipped."
                        )
                    )
                )
            ),
        ),
    }


def _build_full_settings_response(
    db: Session, settings_row: CrawlerSettings
) -> CrawlerSettingsWithKeywordsRead:
    cfg = get_settings()
    effective_mode, use_public_fallback = resolve_fetch_mode(cfg, settings_row)
    has_llm_key = bool(cfg.active_llm_api_key and cfg.active_llm_api_key.strip())
    llm_mode = (
        "demo"
        if effective_mode == "demo"
        else ("api_key" if has_llm_key else "heuristic_fallback")
    )
    keywords = list(db.scalars(select(Keyword).order_by(Keyword.id.asc())).all())
    return CrawlerSettingsWithKeywordsRead(
        id=settings_row.id,
        frequency=settings_row.frequency,
        enabled_platforms=settings_row.enabled_platforms,
        fetch_mode=settings_row.fetch_mode or "auto",
        max_posts_per_run=settings_row.max_posts_per_run,
        last_run_at=settings_row.last_run_at,
        next_run_at=settings_row.next_run_at,
        updated_at=settings_row.updated_at,
        demo_mode=(effective_mode == "demo"),
        effective_fetch_mode=effective_mode,
        public_live_fallback=use_public_fallback,
        llm_mode=llm_mode,
        platform_status=_build_platform_status(settings_row),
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
    if payload.fetch_mode is not None:
        settings_row.fetch_mode = payload.fetch_mode
    if payload.max_posts_per_run is not None:
        settings_row.max_posts_per_run = payload.max_posts_per_run

    db.commit()
    db.refresh(settings_row)

    settings_row = get_crawler_scheduler().reschedule_from_settings(db, settings_row)
    return _build_full_settings_response(db, settings_row)


@router.get(
    "/connectors-health",
    response_model=ConnectorsHealthResponse,
    summary="Check status of database, auth, LLM API keys, and social platform connectors",
)
async def get_connectors_health(
    probe: bool = Query(
        default=False,
        description="Run live HTTP reachability probes against external APIs and public feeds",
    ),
    db: Session = Depends(get_db),
) -> ConnectorsHealthResponse:
    cfg = get_settings()
    settings_row = _get_or_seed_settings(db)
    effective_mode, use_public_fallback = resolve_fetch_mode(cfg, settings_row)
    connectors: list[ConnectorHealthItem] = []

    # 1. Database health
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        db_ms = round((time.perf_counter() - t0) * 1000)
        connectors.append(
            ConnectorHealthItem(
                name="Database Storage",
                category="core",
                status="working",
                key_configured=True,
                engine="sqlite" if cfg.USE_SQLITE else "postgresql",
                detail=f"Connected and responding cleanly ({'SQLite' if cfg.USE_SQLITE else 'PostgreSQL'}).",
                latency_ms=db_ms,
            )
        )
    except Exception as exc:
        connectors.append(
            ConnectorHealthItem(
                name="Database Storage",
                category="core",
                status="degraded",
                key_configured=True,
                engine="sqlite" if cfg.USE_SQLITE else "postgresql",
                detail=f"Database error: {exc}",
            )
        )

    # 2. JWT & Auth
    connectors.append(
        ConnectorHealthItem(
            name="Admin Auth & JWT",
            category="core",
            status="working" if len(cfg.JWT_SECRET_KEY) >= 32 else "degraded",
            key_configured=len(cfg.JWT_SECRET_KEY) >= 32,
            engine=cfg.JWT_ALGORITHM,
            detail=f"JWT signing configured ({cfg.JWT_ALGORITHM}) for {cfg.ADMIN_EMAIL}.",
        )
    )

    # 3. LLM Extraction Engine (Gemini / Anthropic / OpenAI or zero-key heuristic)
    has_llm_key = bool(cfg.active_llm_api_key and cfg.active_llm_api_key.strip())
    llm_detail = (
        f"{cfg.LLM_PROVIDER.value.title()} API key configured."
        if has_llm_key
        else "No paid LLM API key configured — using deterministic heuristic NLP extractor (zero-key ready)."
    )
    llm_status = "working" if has_llm_key else "fallback_active"
    llm_latency: int | None = None
    if probe and has_llm_key:
        t1 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=6.0, trust_env=use_proxy_env()) as client:
                if cfg.LLM_PROVIDER == LLMProvider.GEMINI:
                    r = await client.get(
                        "https://generativelanguage.googleapis.com/v1beta/models",
                        params={"key": cfg.active_llm_api_key},
                    )
                elif cfg.LLM_PROVIDER == LLMProvider.OPENAI:
                    r = await client.get(
                        "https://api.openai.com/v1/models",
                        headers={"Authorization": f"Bearer {cfg.active_llm_api_key}"},
                    )
                else:
                    r = await client.get(
                        "https://api.anthropic.com/v1/models",
                        headers={
                            "x-api-key": str(cfg.active_llm_api_key),
                            "anthropic-version": "2023-06-01",
                        },
                    )
                llm_latency = round((time.perf_counter() - t1) * 1000)
                if r.status_code == 200:
                    llm_status = "working"
                    llm_detail = f"{cfg.LLM_PROVIDER.value.title()} API key verified live ({r.status_code} OK)."
                else:
                    llm_status = "fallback_active" if use_public_fallback else "degraded"
                    llm_detail = f"{cfg.LLM_PROVIDER.value.title()} returned HTTP {r.status_code}; heuristic NLP fallback active."
        except Exception as exc:
            llm_status = "fallback_active" if use_public_fallback else "degraded"
            llm_detail = f"{cfg.LLM_PROVIDER.value.title()} probe error ({exc}); heuristic NLP fallback active."

    connectors.append(
        ConnectorHealthItem(
            name=f"AI Extractor ({cfg.LLM_PROVIDER.value.upper()})",
            category="llm",
            status=llm_status,
            key_configured=has_llm_key,
            engine=cfg.LLM_PROVIDER.value if has_llm_key else "heuristic_nlp",
            detail=llm_detail,
            latency_ms=llm_latency,
        )
    )

    # 4. Social Platforms (Reddit, Quora, LinkedIn)
    has_reddit = bool(
        cfg.REDDIT_CLIENT_ID
        and cfg.REDDIT_CLIENT_ID.strip()
        and cfg.REDDIT_CLIENT_SECRET
        and cfg.REDDIT_CLIENT_SECRET.strip()
    )
    has_serp = bool(cfg.SERP_API_KEY and cfg.SERP_API_KEY.strip())

    # Helper for public HTTP probes when ?probe=true
    gnews_ok = False
    gnews_ms: int | None = None
    reddit_pub_ok = False
    reddit_pub_ms: int | None = None
    if probe and use_public_fallback:
        async with httpx.AsyncClient(
            timeout=6.0, follow_redirects=True, trust_env=use_proxy_env()
        ) as client:
            if not has_serp:
                tg = time.perf_counter()
                try:
                    rg = await client.get(
                        "https://news.google.com/rss/search",
                        params={"q": 'site:quora.com "AWS credits" when:1d', "hl": "en-US", "gl": "US", "ceid": "US:en"},
                    )
                    gnews_ms = round((time.perf_counter() - tg) * 1000)
                    gnews_ok = rg.status_code == 200
                except Exception:
                    gnews_ok = False
            if not has_reddit:
                tr = time.perf_counter()
                try:
                    rr = await client.get(
                        "https://arctic-shift.photon-reddit.com/api/posts/search",
                        params={"subreddit": "startups", "limit": 1},
                    )
                    reddit_pub_ms = round((time.perf_counter() - tr) * 1000)
                    reddit_pub_ok = rr.status_code == 200
                except Exception:
                    reddit_pub_ok = False
                if not reddit_pub_ok:
                    try:
                        tr2 = time.perf_counter()
                        rp = await client.get(
                            "https://api.pullpush.io/reddit/search/submission/",
                            params={"q": "AWS credits", "size": 1},
                        )
                        reddit_pub_ms = round((time.perf_counter() - tr2) * 1000)
                        reddit_pub_ok = rp.status_code == 200
                    except Exception:
                        reddit_pub_ok = False

    connectors.append(
        ConnectorHealthItem(
            name="Reddit Crawler",
            category="crawler",
            status=(
                "working"
                if (has_serp or has_reddit or (use_public_fallback and (not probe or reddit_pub_ok)))
                else ("fallback_active" if use_public_fallback else "key_missing")
            ),
            key_configured=has_serp or has_reddit,
            engine=(
                "serpapi_primary+praw"
                if (has_serp and has_reddit)
                else (
                    "serpapi_primary"
                    if has_serp
                    else ("praw" if has_reddit else ("arctic_shift_pullpush" if use_public_fallback else "unconfigured"))
                )
            ),
            detail=(
                "SerpAPI primary Reddit discovery (`site:reddit.com`, `tbs=qdr:d`, posts-only) + optional PRAW configured."
                if (has_serp and has_reddit)
                else (
                    "SerpAPI primary Reddit discovery active (`site:reddit.com`, `tbs=qdr:d`, posts-only)."
                    if has_serp
                    else (
                        "Optional Reddit PRAW credentials configured."
                        if has_reddit
                        else (
                            "Zero-key live Arctic Shift + PullPush Reddit JSON feed ready."
                            if (not probe or reddit_pub_ok)
                            else "Reddit public feed timeout; will retry automatically during crawl."
                        )
                    )
                )
            ),
            latency_ms=reddit_pub_ms,
        )
    )

    connectors.append(
        ConnectorHealthItem(
            name="Quora Crawler",
            category="crawler",
            status=(
                "working"
                if has_serp
                else ("fallback_active" if use_public_fallback else "key_missing")
            ),
            key_configured=has_serp,
            engine="serpapi" if has_serp else ("google_news_rss" if use_public_fallback else "unconfigured"),
            detail=(
                "SerpAPI key configured for Quora <24h discovery."
                if has_serp
                else (
                    "Google News RSS (site:quora.com) fallback active; Quora Q&A search requires SERP_API_KEY for full <24h results."
                    if (not probe or gnews_ok)
                    else "Google News RSS probe failed and SERP_API_KEY is not set."
                )
            ),
            latency_ms=gnews_ms,
        )
    )

    connectors.append(
        ConnectorHealthItem(
            name="LinkedIn Crawler",
            category="crawler",
            status=(
                "working"
                if has_serp
                else ("fallback_active" if use_public_fallback else "key_missing")
            ),
            key_configured=has_serp,
            engine="serpapi" if has_serp else ("google_news_rss" if use_public_fallback else "unconfigured"),
            detail=(
                "SerpAPI key configured for LinkedIn <24h discovery (+ CSV/JSON import)."
                if has_serp
                else (
                    "Google News RSS (site:linkedin.com/posts) + CSV/JSON import active; configure SERP_API_KEY for full <24h LinkedIn feed search."
                    if (not probe or gnews_ok)
                    else "Google News RSS probe failed and SERP_API_KEY is not set; CSV/JSON import still works."
                )
            ),
            latency_ms=gnews_ms,
        )
    )

    scheduler = get_crawler_scheduler()
    connectors.append(
        ConnectorHealthItem(
            name="Background Scheduler",
            category="core",
            status="working" if scheduler.scheduler_running else "degraded",
            key_configured=True,
            engine="apscheduler",
            detail=(
                f"Active ({settings_row.frequency} cadence)."
                if scheduler.scheduler_running
                else "Scheduler paused or inactive."
            ),
        )
    )

    degraded_core = any(c.category == "core" and c.status == "degraded" for c in connectors)
    return ConnectorsHealthResponse(
        overall_status="degraded" if degraded_core else "ready",
        effective_fetch_mode=effective_mode,
        checked_at=datetime.now(timezone.utc),
        connectors=connectors,
    )
