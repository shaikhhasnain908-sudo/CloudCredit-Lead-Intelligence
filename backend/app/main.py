"""FastAPI application entrypoint for CloudCredit Lead Intelligence."""

from contextlib import asynccontextmanager
import logging
import time
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app.api import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.db.seed import seed_admin_user, seed_default_crawler_settings, seed_default_keywords
from app.db.session import get_engine, get_session_factory
from app.services.scheduler import get_crawler_scheduler, purge_non_live_leads

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize logging, verify tables, seed defaults, and start scheduler."""
    settings = get_settings()
    configure_logging(level=settings.LOG_LEVEL, log_format=settings.LOG_FORMAT)
    logger.info(
        "Starting CloudCredit Lead Intelligence API",
        extra={"env": settings.APP_ENV, "demo_mode": settings.DEMO_MODE},
    )

    scheduler = get_crawler_scheduler()
    engine = get_engine()
    inspector = inspect(engine)
    if inspector.has_table("users"):
        if inspector.has_table("crawler_settings"):
            cols = {col["name"] for col in inspector.get_columns("crawler_settings")}
            if "fetch_mode" not in cols:
                with engine.begin() as conn:
                    conn.execute(
                        text(
                            "ALTER TABLE crawler_settings ADD COLUMN fetch_mode VARCHAR(16) NOT NULL DEFAULT 'auto'"
                        )
                    )
        if inspector.has_table("crawler_runs"):
            run_cols = {col["name"] for col in inspector.get_columns("crawler_runs")}
            with engine.begin() as conn:
                if "filtered_out" not in run_cols:
                    conn.execute(
                        text(
                            "ALTER TABLE crawler_runs ADD COLUMN filtered_out INTEGER NOT NULL DEFAULT 0"
                        )
                    )
                if "dropped_old" not in run_cols:
                    conn.execute(
                        text(
                            "ALTER TABLE crawler_runs ADD COLUMN dropped_old INTEGER NOT NULL DEFAULT 0"
                        )
                    )
        session_factory = get_session_factory()
        with session_factory() as db:
            seed_admin_user(db)
            if inspector.has_table("crawler_settings"):
                seed_default_crawler_settings(db)
            if inspector.has_table("keywords"):
                seed_default_keywords(db)
                from app.services.keyword_engine import KeywordEngine

                KeywordEngine.ensure_prd_keywords(db)
            if inspector.has_table("leads") and settings.APP_ENV != "test" and not settings.DEMO_MODE:
                purge_non_live_leads(db, max_age_hours=float(settings.LEAD_WINDOW_HOURS))
        if inspector.has_table("crawler_settings"):
            scheduler.start()
    else:
        logger.warning(
            "Database tables not found on startup; run 'alembic upgrade head' before serving requests."
        )

    yield
    scheduler.shutdown()
    logger.info("Shutting down CloudCredit Lead Intelligence API")


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Automated, AI-powered cloud credit lead discovery platform indexing LinkedIn, "
            "Quora, and Reddit for AWS, GCP, and Azure credit opportunities."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.info(
                "HTTP request processed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "elapsed_ms": elapsed_ms,
                },
            )
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = req_id
        return response

    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
