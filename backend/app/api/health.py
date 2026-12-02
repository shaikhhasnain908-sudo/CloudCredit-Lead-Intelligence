"""Health check endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.common import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Service and database health check")
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify API readiness and live database connectivity."""
    settings = get_settings()
    db.execute(text("SELECT 1"))
    return HealthResponse(
        status="ok",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        database="connected",
        database_backend="sqlite" if settings.USE_SQLITE else "postgresql",
        demo_mode=settings.DEMO_MODE,
        llm_provider=settings.LLM_PROVIDER.value,
    )
