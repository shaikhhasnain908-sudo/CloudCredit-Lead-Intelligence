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
from datetime import datetime, timedelta, timezone
import logging
import re

import httpx

from app.core.config import Settings
from app.crawlers.base import (
    BaseCrawler,
    CrawlerCredentialsMissingError,
    RawPost,
    is_profile_or_non_post,
    is_valid_post_url_for_platform,
)
from app.crawlers.live_public import fetch_linkedin_public_posts
from app.crawlers.serp_client import (
    build_serp_query,
    extract_serp_item_date,
    fetch_page_published_at,
    fetch_serpapi_results,
    serp_tbs_for_window,
    should_advance_serp_page,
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
        window_hours = float(getattr(self.settings, "LEAD_WINDOW_HOURS", 24))
        cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)

        if not self.is_configured():
            if self.public_fallback:
                await asyncio.sleep(0.15)
                return await fetch_linkedin_public_posts(
                    keyword,
                    limit=limit,
                    max_age_hours=window_hours,
                    user_agent=self.user_agent,
                    http_client=self._http_client,
                )
            logger.warning(
                "SERP_API_KEY missing; skipping LinkedIn public search (use POST /leads/import for manual LinkedIn ingestion)"
            )
            raise CrawlerCredentialsMissingError(
                "SERP_API_KEY not configured for LinkedIn public discovery; use manual CSV/JSON import or configure SERP_API_KEY."
            )

        query = build_serp_query("(site:linkedin.com/posts OR site:linkedin.com/feed/update)", keyword)
        max_pages = max(1, int(getattr(self.settings, "SERP_MAX_PAGES", 5)))
        page_size = min(20, max(10, limit))
        posts: list[RawPost] = []
        seen_urls: set[str] = set()
        start_offset = 0

        for page_idx in range(max_pages):
            if len(posts) >= limit:
                break
            try:
                organic = await fetch_serpapi_results(
                    self,
                    api_key=self.settings.SERP_API_KEY,
                    query=query,
                    num_results=page_size,
                    start=start_offset,
                    tbs=serp_tbs_for_window(window_hours),
                    http_client=self._http_client,
                )
            except Exception as exc:
                if page_idx > 0 and posts:
                    logger.warning(
                        "SerpAPI LinkedIn pagination error on later page; keeping collected posts",
                        extra={"start": start_offset, "error": str(exc)},
                    )
                    break
                if self.public_fallback and page_idx == 0:
                    logger.warning("SerpAPI LinkedIn search failed; falling back to Google News RSS", extra={"error": str(exc)})
                    return await fetch_linkedin_public_posts(
                        keyword,
                        limit=limit,
                        max_age_hours=window_hours,
                        user_agent=self.user_agent,
                        http_client=self._http_client,
                    )
                raise

            if not organic:
                break

            page_had_recent = False
            for item in organic:
                link = str(item.get("link") or "").strip()
                if not link or link in seen_urls:
                    continue
                if not is_valid_post_url_for_platform(Platform.LINKEDIN, link):
                    continue
                title = str(item.get("title") or "").strip()
                snippet = str(item.get("snippet") or "").strip()
                text = f"{title}\n{snippet}".strip() if title and snippet else (snippet or title)
                if not text or is_profile_or_non_post(link, text):
                    continue

                posted_at = extract_serp_item_date(item)
                if posted_at is None:
                    posted_at = await fetch_page_published_at(
                        link, user_agent=self.user_agent, http_client=self._http_client
                    )
                if posted_at is None or posted_at < cutoff:
                    continue

                page_had_recent = True
                seen_urls.add(link)
                posts.append(
                    RawPost(
                        platform=Platform.LINKEDIN,
                        url=link,
                        author_name=self._extract_author_from_title(title),
                        author_handle=None,
                        text=text,
                        posted_at=posted_at,
                        metadata={"source": "serpapi", "kind": "post"},
                    )
                )
                if len(posts) >= limit:
                    break

            if not should_advance_serp_page(organic, page_had_recent=page_had_recent, page_size=page_size):
                break
            start_offset += len(organic)

        if self.public_fallback and len(posts) < limit and self._http_client is None:
            try:
                rss_posts = await fetch_linkedin_public_posts(
                    keyword,
                    limit=limit - len(posts),
                    max_age_hours=window_hours,
                    user_agent=self.user_agent,
                )
                for rp in rss_posts:
                    if rp.url not in seen_urls:
                        seen_urls.add(rp.url)
                        posts.append(rp)
                        if len(posts) >= limit:
                            break
            except Exception as exc:
                logger.debug("LinkedIn public RSS supplement skipped", extra={"error": str(exc)})

        return posts
