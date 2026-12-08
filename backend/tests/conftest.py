"""Pytest fixtures providing isolated test environment and SQLite test database."""

from collections.abc import Generator
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Configure isolated test environment BEFORE importing app modules
_TEST_DB_PATH = Path(__file__).resolve().parent / "test_suite.db"
os.environ["APP_ENV"] = "test"
os.environ["USE_SQLITE"] = "true"
os.environ["SQLITE_URL"] = f"sqlite:///{_TEST_DB_PATH.as_posix()}"
os.environ["DEMO_MODE"] = "true"
os.environ["PUBLIC_LIVE_FALLBACK"] = "false"
os.environ["JWT_SECRET_KEY"] = "test-only-jwt-secret-key-at-least-32-chars"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"
os.environ["ADMIN_EMAIL"] = "admin@test.cloudcredit.io"
os.environ["ADMIN_PASSWORD"] = "TestAdminPass123!"
os.environ["LLM_PROVIDER"] = "gemini"
os.environ["LEAD_WINDOW_HOURS"] = "24"

from app.core.config import get_settings
from app.db.session import get_engine, get_session_factory
from app.main import create_app
from app.models import Base


@pytest.fixture(scope="function")
def client() -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient backed by a fresh SQLite test database."""
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()

    if _TEST_DB_PATH.exists():
        _TEST_DB_PATH.unlink()

    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    if _TEST_DB_PATH.exists():
        _TEST_DB_PATH.unlink()
