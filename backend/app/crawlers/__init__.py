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


def get_crawler(
    platform: Platform,
    settings: Settings | None = None,
    *,
    public_fallback: bool | None = None,
    force_mode: str | None = None,
) -> BaseCrawler:
    """Instantiate MockCrawler (strictly DEMO_MODE=true only) or live platform crawler."""
    cfg = settings or get_settings()
    if not cfg.DEMO_MODE:
        resolved_demo = False
    elif force_mode in (None, "auto"):
        resolved_demo = True
    else:
        resolved_demo = force_mode == "demo"

    if resolved_demo:
        return MockCrawler(platform=platform)
    use_fallback = (
        bool(cfg.PUBLIC_LIVE_FALLBACK)
        if public_fallback is None
        else bool(public_fallback)
    )
    if platform == Platform.REDDIT:
        return RedditCrawler(settings=cfg, public_fallback=use_fallback)
    if platform == Platform.LINKEDIN:
        return LinkedInCrawler(settings=cfg, public_fallback=use_fallback)
    return QuoraCrawler(settings=cfg, public_fallback=use_fallback)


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
