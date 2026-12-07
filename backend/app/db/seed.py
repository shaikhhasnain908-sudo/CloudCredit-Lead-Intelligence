"""Idempotent database seed routines executed on startup."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.crawler_settings import CrawlerSettings, default_enabled_platforms
from app.models.enums import UserRole
from app.models.user import User

logger = logging.getLogger(__name__)


def seed_admin_user(db: Session) -> User:
    """Create or ensure the initial admin user from environment variables."""
    settings = get_settings()
    admin_email = settings.ADMIN_EMAIL.strip().lower()

    user = db.scalar(select(User).where(User.email == admin_email))
    if user is None:
        user = User(
            email=admin_email,
            hashed_password=hash_password(settings.ADMIN_PASSWORD),
            role=UserRole.ADMIN.value,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        logger.info("Seeded initial admin user", extra={"email": admin_email})
        return user

    changed = False
    if user.role != UserRole.ADMIN.value:
        user.role = UserRole.ADMIN.value
        changed = True
    if not user.is_active:
        user.is_active = True
        changed = True

    if changed:
        db.commit()
        db.refresh(user)
    return user


def seed_default_crawler_settings(db: Session) -> CrawlerSettings:
    """Ensure a baseline crawler_settings row exists."""
    existing = db.scalar(select(CrawlerSettings).limit(1))
    if existing is not None:
        return existing

    cfg = get_settings()
    settings_row = CrawlerSettings(
        frequency=cfg.CRAWLER_DEFAULT_FREQUENCY,
        enabled_platforms=default_enabled_platforms(),
        max_posts_per_run=cfg.MAX_POSTS_PER_RUN_DEFAULT,
    )
    db.add(settings_row)
    db.commit()
    db.refresh(settings_row)
    logger.info("Seeded default crawler settings")
    return settings_row


def seed_default_keywords(db: Session) -> int:
    """Ensure starter cloud-credit keywords are seeded on first run."""
    from app.services.keyword_engine import KeywordEngine

    return KeywordEngine.seed_defaults(db)
