"""API router assembly."""

from fastapi import APIRouter

from app.api import auth, crawler, export, health, keywords, leads, settings, stats

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)

# Root-mounted REST endpoints documented in OpenAPI (/leads, /stats, /keywords, /settings/crawler, /crawler, /export)
api_router.include_router(leads.router)
api_router.include_router(keywords.router)
api_router.include_router(settings.router)
api_router.include_router(crawler.router)
api_router.include_router(stats.router)
api_router.include_router(export.router)

# Backward-compatible /api/* prefix aliases preserved from Part 1
protected_api_router = APIRouter(prefix="/api", include_in_schema=False)
protected_api_router.include_router(leads.router)
protected_api_router.include_router(keywords.router)
protected_api_router.include_router(settings.router)
protected_api_router.include_router(crawler.router)
protected_api_router.include_router(stats.router)
protected_api_router.include_router(export.router)

api_router.include_router(protected_api_router)
