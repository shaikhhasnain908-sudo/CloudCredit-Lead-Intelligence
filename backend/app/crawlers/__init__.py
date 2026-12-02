"""Social platform crawler implementations and factory."""

from app.core.config import Settings, get_settings
from app.crawlers.base import (
    BaseCrawler,
    CrawlerCredentialsMissingError,
    CrawlerRequestError,
    RawPost,
    RawSocialPost,
)
from app.crawlers.linkedin import LinkedInCrawler
from app.crawlers.mock import MockCrawler
from app.crawlers.quora import QuoraCrawler
from app.crawlers.reddit import RedditCrawler
from app.models.enums import Platform


def get_crawler(platform: Platform, settings: Settings | None = None) -> BaseCrawler:
    """Instantiate MockCrawler in DEMO_MODE or the live platform crawler."""
    cfg = settings or get_settings()
    if cfg.DEMO_MODE:
        return MockCrawler(platform=platform)
    if platform == Platform.REDDIT:
        return RedditCrawler(settings=cfg)
    if platform == Platform.LINKEDIN:
        return LinkedInCrawler(settings=cfg)
    return QuoraCrawler(settings=cfg)


__all__ = [
    "BaseCrawler",
    "CrawlerCredentialsMissingError",
    "CrawlerRequestError",
    "LinkedInCrawler",
    "MockCrawler",
    "QuoraCrawler",
    "RawPost",
    "RawSocialPost",
    "RedditCrawler",
    "get_crawler",
]
