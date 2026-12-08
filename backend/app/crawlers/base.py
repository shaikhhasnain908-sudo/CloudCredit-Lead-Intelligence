"""Base crawler interface, shared rate-limiting, exponential backoff, and logging."""

from abc import ABC, abstractmethod
import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
import logging
import re
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.models.enums import Platform

T = TypeVar("T")
logger = logging.getLogger(__name__)


class CrawlerCredentialsMissingError(RuntimeError):
    """Raised cleanly when a live connector lacks required API credentials."""


class CrawlerRequestError(RuntimeError):
    """Raised when a crawler request fails after exhausting retries."""


class RawPost(BaseModel):
    """Normalized post payload returned by any platform crawler."""

    platform: Platform
    url: str
    author_name: str | None = None
    author_handle: str | None = None
    text: str
    posted_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


RawSocialPost = RawPost

_NON_POST_URL_RE = re.compile(
    r"(?:"
    r"linkedin\.com/(?:in|pub|company|jobs|school|learning|showcase|events)/|"
    r"linkedin\.com/(?:posts|feed)/?$|"
    r"quora\.com/(?:profile|topic|space|spaces|about|search|directory)/|"
    r"quora\.com/q/|"
    r"reddit\.com/(?:user|u)/[^/]+/?$|"
    r"reddit\.com/r/[^/]+/comments/[^/]+/[^/]+/[a-z0-9]{5,10}/?(?:[?#].*)?$"
    r")",
    re.IGNORECASE,
)

_PROFILE_BIO_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:professional\s+profile|open\s+to\s+work|ex[-\s]+intern|final\s+year.*student)\b", re.IGNORECASE),
    re.compile(r"\b(?:analyst|engineer|developer|consultant|intern|manager|architect|specialist|student|graduate)\b[^.\n]{0,70}@\s*[A-Z]", re.IGNORECASE),
)


def is_valid_post_url_for_platform(platform: Platform, url: str | None) -> bool:
    """Ensure URL belongs to an actual post/submission rather than profiles, company pages, or comments."""
    raw = (url or "").strip()
    if not raw or _NON_POST_URL_RE.search(raw):
        return False
    lower = raw.lower()
    if platform == Platform.LINKEDIN:
        if "linkedin.com" not in lower:
            return False
        return "/posts/" in lower or "/feed/update/" in lower
    if platform == Platform.QUORA:
        if "quora.com" not in lower:
            return False
        # Exclude root quora.com or listing pages with no question/answer slug
        path = re.sub(r"^https?://[^/]+", "", lower).split("?")[0].split("#")[0].strip("/")
        if not path or "/" not in path and "-" not in path:
            return False
        return True
    if platform == Platform.REDDIT:
        if "reddit.com" not in lower:
            return False
        # Strictly require Reddit post URLs matching reddit.com/r/<subreddit>/comments/<post_id>
        # (_NON_POST_URL_RE above already rejects comment reply permalinks and user pages).
        return bool(re.search(r"reddit\.com/r/[^/]+/comments/[a-z0-9]+", lower))
    return True


def is_profile_or_non_post(url: str | None, text: str | None) -> bool:
    """Return True if URL or snippet represents a user/company profile rather than an actual post."""
    raw_url = (url or "").strip()
    if raw_url and _NON_POST_URL_RE.search(raw_url):
        return True
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    for pat in _PROFILE_BIO_PATTERNS:
        if pat.search(cleaned):
            return True
    first_line = cleaned.splitlines()[0].strip()
    if re.match(r"^.{2,90}\s+[-–]\s+.{2,100}\s*\|\s*.+\|", first_line) and first_line.count("|") >= 2:
        return True
    return False


def _is_retryable_exception(exc: Exception) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {429, 500, 502, 503, 504}
    if isinstance(exc, (httpx.RequestError, TimeoutError, ConnectionError)):
        return True
    # PRAW API / rate limit transient exceptions
    exc_module = type(exc).__module__
    if exc_module.startswith("praw") or exc_module.startswith("prawcore"):
        return True
    return False


class BaseCrawler(ABC):
    """Abstract base class implemented by platform-specific crawlers."""

    platform: Platform

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        rate_limit_delay: float | None = None,
        max_retries: int | None = None,
        backoff_base_seconds: float = 1.0,
        user_agent: str | None = None,
    ) -> None:
        cfg = settings or get_settings()
        self.settings = cfg
        self.rate_limit_delay = (
            cfg.CRAWLER_RATE_LIMIT_DELAY_SECONDS
            if rate_limit_delay is None
            else max(0.0, rate_limit_delay)
        )
        self.max_retries = cfg.CRAWLER_MAX_RETRIES if max_retries is None else max(0, max_retries)
        self.backoff_base_seconds = max(0.0, backoff_base_seconds)
        self.user_agent = user_agent or cfg.CRAWLER_USER_AGENT
        self._last_request_ts: float = 0.0

    def is_configured(self) -> bool:
        """Return True if required credentials for this crawler are available."""
        return True

    async def _throttle(self) -> None:
        """Enforce minimum delay between outbound requests."""
        if self.rate_limit_delay <= 0:
            return
        loop = asyncio.get_running_loop()
        now = loop.time()
        elapsed = now - self._last_request_ts
        if self._last_request_ts > 0 and elapsed < self.rate_limit_delay:
            await asyncio.sleep(self.rate_limit_delay - elapsed)
        self._last_request_ts = loop.time()

    async def _execute_with_backoff(
        self,
        operation_name: str,
        coro_factory: Callable[[], Awaitable[T]],
    ) -> T:
        """Run an async request with rate-limiting, request logging, and exponential backoff."""
        attempt = 0
        while True:
            await self._throttle()
            logger.info(
                "Crawler outbound request",
                extra={
                    "platform": self.platform.value,
                    "operation": operation_name,
                    "attempt": attempt + 1,
                    "user_agent": self.user_agent,
                },
            )
            try:
                return await coro_factory()
            except Exception as exc:
                if not _is_retryable_exception(exc) or attempt >= self.max_retries:
                    logger.error(
                        "Crawler request failed",
                        extra={
                            "platform": self.platform.value,
                            "operation": operation_name,
                            "attempt": attempt + 1,
                            "error": str(exc),
                        },
                    )
                    if isinstance(exc, CrawlerCredentialsMissingError):
                        raise
                    raise CrawlerRequestError(
                        f"{self.platform.value} {operation_name} failed: {exc}"
                    ) from exc

                delay = min(30.0, self.backoff_base_seconds * (2**attempt))
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                    retry_after = exc.response.headers.get("Retry-After")
                    if retry_after and retry_after.isdigit():
                        delay = max(delay, float(retry_after))

                logger.warning(
                    "Crawler transient error; retrying with backoff",
                    extra={
                        "platform": self.platform.value,
                        "operation": operation_name,
                        "attempt": attempt + 1,
                        "backoff_seconds": delay,
                        "error": str(exc),
                    },
                )
                attempt += 1
                await asyncio.sleep(delay)

    @abstractmethod
    async def search(self, keyword: str, limit: int = 50) -> list[RawPost]:
        """Search platform content matching the provided keyword."""
