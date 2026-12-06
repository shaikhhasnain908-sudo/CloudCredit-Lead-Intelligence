"""LinkedIn public post discovery via SerpAPI + Terms-of-Service documentation.

TERMS OF SERVICE & PLATFORM LIMITATIONS:
- This crawler NEVER logs into LinkedIn, NEVER automates authenticated browser sessions,
  and NEVER scrapes private profiles or logged-in feeds.
- Automated discovery relies exclusively on public search engine results via SerpAPI
  (`site:linkedin.com/posts` / `site:linkedin.com/feed/update`). Search engine index
  coverage and snippet completeness are bounded by what Google publicly indexes.
- For full-text LinkedIn lead ingestion without SERP truncation, administrators should use
  the manual CSV/JSON import endpoint (`POST /leads/import`).
"""

import asyncio
import logging
import re

import httpx

from app.core.config import Settings
from app.crawlers.base import BaseCrawler, CrawlerCredentialsMissingError, RawPost
from app.crawlers.live_public import fetch_linkedin_public_posts
from app.crawlers.serp_client import (
    extract_serp_item_date,
    fetch_serpapi_results,
    parse_relative_or_iso_date,
)
from app.models.enums import Platform

logger = logging.getLogger(__name__)


class LinkedInCrawler(BaseCrawler):
    """Compliant LinkedIn public-post crawler using SerpAPI (no logged-in scraping)."""

    platform = Platform.LINKEDIN

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
        public_fallback: bool = False,
        rate_limit_delay: float | None = None,
        max_retries: int | None = None,
        backoff_base_seconds: float = 1.0,
    ) -> None:
        super().__init__(
            settings=settings,
            rate_limit_delay=rate_limit_delay,
            max_retries=max_retries,
            backoff_base_seconds=backoff_base_seconds,
        )
        self._http_client = http_client
        self.public_fallback = public_fallback

    def is_configured(self) -> bool:
        return bool(self.settings.SERP_API_KEY and self.settings.SERP_API_KEY.strip())

    @staticmethod
    def _extract_author_from_title(title: str) -> str | None:
        match = re.match(r"^([^|\-–:]{2,60}?)\s+(?:on LinkedIn|posted on LinkedIn)\b", title, re.I)
        if match:
            return match.group(1).strip()
        return None

    async def search(self, keyword: str, limit: int = 50) -> list[RawPost]:
        if not self.is_configured():
            if self.public_fallback:
                await asyncio.sleep(0.15)
                return await fetch_linkedin_public_posts(
                    keyword,
                    limit=limit,
                    user_agent=self.user_agent,
                    http_client=self._http_client,
                )
            logger.warning(
                "SERP_API_KEY missing; skipping LinkedIn public search (use POST /leads/import for manual LinkedIn ingestion)"
            )
            raise CrawlerCredentialsMissingError(
                "SERP_API_KEY not configured for LinkedIn public discovery; use manual CSV/JSON import or configure SERP_API_KEY."
            )

        query = f'(site:linkedin.com/posts OR site:linkedin.com/feed/update OR site:linkedin.com/pulse) "{keyword}"'
        try:
            organic = await fetch_serpapi_results(
                self,
                api_key=self.settings.SERP_API_KEY,
                query=query,
                num_results=min(limit, 20),
                tbs="qdr:d",
                http_client=self._http_client,
            )
        except Exception as exc:
            if self.public_fallback:
                logger.warning("SerpAPI LinkedIn search failed; falling back to Google News RSS", extra={"error": str(exc)})
                return await fetch_linkedin_public_posts(
                    keyword,
                    limit=limit,
                    user_agent=self.user_agent,
                    http_client=self._http_client,
                )
            raise

        posts: list[RawPost] = []
        for item in organic[:limit]:
            link = str(item.get("link") or "").strip()
            lower_link = link.lower()
            if "linkedin.com" not in lower_link:
                continue
            if not any(seg in lower_link for seg in ("/posts/", "/feed/update/", "/pulse/")):
                continue
            title = str(item.get("title") or "").strip()
            snippet = str(item.get("snippet") or "").strip()
            text = f"{title}\n{snippet}".strip() if title and snippet else (snippet or title)
            if not text:
                continue

            posts.append(
                RawPost(
                    platform=Platform.LINKEDIN,
                    url=link,
                    author_name=self._extract_author_from_title(title),
                    author_handle=None,
                    text=text,
                    posted_at=extract_serp_item_date(item) or parse_relative_or_iso_date(item.get("date")),
                    metadata={"source": "serpapi"},
                )
            )
        return posts
