"""Crawler orchestration, run history, and live status router (protected)."""

import asyncio
import json

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import StreamingResponse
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
from app.services.key_checker import run_all_key_checks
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
    mode = payload.mode if payload is not None else None
    return await scheduler.run_crawl(platforms=platforms, mode=mode, triggered_by="manual")


@router.post("/run-async", status_code=202, summary="Start an asynchronous background crawler run")
async def trigger_async_crawler_run(
    payload: CrawlerTriggerRequest | None = Body(default=None),
) -> dict[str, object]:
    """Kick off the crawler in the background and return immediately so clients stream progress."""
    scheduler = get_crawler_scheduler()
    platforms = payload.platforms if payload is not None else None
    mode = payload.mode if payload is not None else None
    active_platforms, resolved_mode = scheduler.start_background_crawl(
        platforms=platforms,
        mode=mode,
        triggered_by="manual",
    )
    return {
        "started": True,
        "status": "running",
        "active_platforms": active_platforms,
        "mode": resolved_mode,
    }


@router.get("/stream", summary="Real-time SSE stream of live fetching progress events")
async def stream_crawler_events(
    request: Request,
    once: bool = Query(default=False, description="Close after sending initial snapshot (for quick probes/tests)"),
) -> StreamingResponse:
    """Stream Server-Sent Events for live crawler progress and keyword extraction."""
    scheduler = get_crawler_scheduler()

    async def event_generator():
        queue = scheduler.subscribe()
        try:
            snapshot = {
                "event": "snapshot",
                "status": "running" if scheduler.is_running else "idle",
                "active_platforms": scheduler.active_platforms,
                "recent_events": scheduler.recent_events(),
            }
            yield f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"
            if once:
                return

            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                    ev_name = str(item.get("event") or "message")
                    yield f"event: {ev_name}\ndata: {json.dumps(item)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            scheduler.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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


@router.get("/check-keys", summary="Verify Reddit, SerpAPI, and configured LLM API keys via tiny live probes")
async def check_configured_api_keys() -> dict[str, object]:
    """Run one tiny real call against each configured provider and return PASS/FAIL diagnostics."""
    return await run_all_key_checks()
