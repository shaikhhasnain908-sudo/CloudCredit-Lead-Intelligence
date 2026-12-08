"""Quora crawler using SerpAPI (`site:quora.com`) + optional robots.txt-compliant Playwright fetch."""

import asyncio
from datetime import datetime, timedelta, timezone
import importlib.util
import logging
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import Settings
from app.crawlers.base import (
    BaseCrawler,
    CrawlerCredentialsMissingError,
    RawPost,
    is_profile_or_non_post,
    is_valid_post_url_for_platform,
)
from app.crawlers.live_public import fetch_quora_public_posts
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


class QuoraCrawler(BaseCrawler):
    """Quora public Q&A crawler via SerpAPI and optional robots.txt-checked Playwright fetch."""

    platform = Platform.QUORA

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

    async def _can_fetch_robots(self, target_url: str) -> bool:
        parsed = urlparse(target_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(robots_url, headers={"User-Agent": self.user_agent})
            if resp.status_code >= 400:
                return False
            rp = RobotFileParser()
            rp.parse(resp.text.splitlines())
            return rp.can_fetch(self.user_agent, target_url)
        except Exception as exc:
            logger.warning("Failed to inspect robots.txt; skipping Playwright fetch", extra={"error": str(exc)})
            return False

    async def _optional_playwright_enrich(self, url: str) -> str | None:
        if not self.settings.ENABLE_PLAYWRIGHT:
            return None
        if importlib.util.find_spec("playwright") is None:
            logger.info("Playwright package not installed; using SerpAPI snippet only")
            return None
        if not await self._can_fetch_robots(url):
            logger.info("robots.txt disallows crawling URL; keeping SerpAPI snippet", extra={"url": url})
            return None

        await self._throttle()
        from playwright.async_api import async_playwright  # type: ignore[import-not-found]

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                context = await browser.new_context(user_agent=self.user_agent)
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
                content = await page.inner_text("main")
                return content.strip()[:2500] if content else None
            finally:
                await browser.close()

    async def search(self, keyword: str, limit: int = 50) -> list[RawPost]:
        window_hours = float(getattr(self.settings, "LEAD_WINDOW_HOURS", 24))
        cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)

        if not self.is_configured():
            if self.public_fallback:
                await asyncio.sleep(0.15)
                return await fetch_quora_public_posts(
                    keyword,
                    limit=limit,
                    max_age_hours=window_hours,
                    user_agent=self.user_agent,
                    http_client=self._http_client,
                )
            logger.warning("SERP_API_KEY missing; skipping Quora public search")
            raise CrawlerCredentialsMissingError(
                "SERP_API_KEY not configured for Quora public discovery."
            )

        query = build_serp_query("site:quora.com", keyword)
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
                        "SerpAPI Quora pagination error on later page; keeping collected posts",
                        extra={"start": start_offset, "error": str(exc)},
                    )
                    break
                if self.public_fallback and page_idx == 0:
                    logger.warning("SerpAPI Quora search failed; falling back to Google News RSS", extra={"error": str(exc)})
                    return await fetch_quora_public_posts(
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
                if not is_valid_post_url_for_platform(Platform.QUORA, link):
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

                enriched = await self._optional_playwright_enrich(link)
                if enriched:
                    text = f"{title}\n{enriched}".strip()

                page_had_recent = True
                seen_urls.add(link)
                posts.append(
                    RawPost(
                        platform=Platform.QUORA,
                        url=link,
                        author_name=None,
                        author_handle=None,
                        text=text,
                        posted_at=posted_at,
                        metadata={"source": "playwright" if enriched else "serpapi", "kind": "post"},
                    )
                )
                if len(posts) >= limit:
                    break

            if not should_advance_serp_page(organic, page_had_recent=page_had_recent, page_size=page_size):
                break
            start_offset += len(organic)

        if self.public_fallback and len(posts) < limit and self._http_client is None:
            try:
                rss_posts = await fetch_quora_public_posts(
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
                logger.debug("Quora public RSS supplement skipped", extra={"error": str(exc)})

        return posts
