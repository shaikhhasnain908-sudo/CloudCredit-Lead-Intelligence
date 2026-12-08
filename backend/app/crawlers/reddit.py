"""Reddit crawler using SerpAPI (`site:reddit.com`, `tbs=qdr:d`, posts-only) as primary source and optional PRAW."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import re
from typing import Any

import httpx
import praw

from app.core.config import Settings
from app.crawlers.base import (
    BaseCrawler,
    CrawlerCredentialsMissingError,
    RawPost,
    is_profile_or_non_post,
    is_valid_post_url_for_platform,
)
from app.crawlers.live_public import fetch_reddit_public_posts, use_proxy_env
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

TARGET_SUBREDDITS: tuple[str, ...] = (
    "startups",
    "Entrepreneur",
    "SaaS",
    "aws",
    "googlecloud",
    "AZURE",
    "devops",
    "webdev",
    "programming",
    "indiehackers",
    "smallbusiness",
    "EntrepreneurRideAlong",
    "cscareerquestions",
    "learnprogramming",
    "MachineLearning",
    "selfhosted",
    "ycombinator",
    "SideProject",
)


_REDDIT_COMMENT_ID_RE = re.compile(r"/comments/([a-z0-9]+)/", re.IGNORECASE)


class RedditCrawler(BaseCrawler):
    """Reddit submission crawler: SerpAPI (`site:reddit.com`) primary, optional PRAW when configured."""

    platform = Platform.REDDIT

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        reddit_client: Any = None,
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
            user_agent=(settings.REDDIT_USER_AGENT if settings else None),
        )
        self._reddit_client = reddit_client
        self._http_client = http_client
        self.public_fallback = public_fallback
        self.user_agent = self.settings.REDDIT_USER_AGENT or self.user_agent

    def has_praw_credentials(self) -> bool:
        if self._reddit_client is not None:
            return True
        return bool(
            self.settings.REDDIT_CLIENT_ID
            and self.settings.REDDIT_CLIENT_ID.strip()
            and self.settings.REDDIT_CLIENT_SECRET
            and self.settings.REDDIT_CLIENT_SECRET.strip()
        )

    def has_serpapi_credentials(self) -> bool:
        return bool(self.settings.SERP_API_KEY and self.settings.SERP_API_KEY.strip())

    def is_configured(self) -> bool:
        return self.has_serpapi_credentials() or self.has_praw_credentials()

    def _get_client(self) -> Any:
        if self._reddit_client is not None:
            return self._reddit_client
        if not self.has_praw_credentials():
            logger.warning(
                "Reddit credentials missing; skipping live Reddit crawl",
                extra={"missing": ["SERP_API_KEY", "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"]},
            )
            raise CrawlerCredentialsMissingError(
                "SERP_API_KEY (primary) and REDDIT_CLIENT_ID/REDDIT_CLIENT_SECRET (optional PRAW) are not configured."
            )
        self._reddit_client = praw.Reddit(
            client_id=self.settings.REDDIT_CLIENT_ID,
            client_secret=self.settings.REDDIT_CLIENT_SECRET,
            user_agent=self.user_agent,
            check_for_async=False,
        )
        return self._reddit_client

    @staticmethod
    def _to_utc_datetime(created_utc: float | int | None) -> datetime | None:
        if created_utc is None:
            return None
        return datetime.fromtimestamp(float(created_utc), tz=timezone.utc)

    @staticmethod
    def _extract_relevant_comments(
        submission: Any,
        keyword: str,
        *,
        max_comments: int = 3,
    ) -> list[RawPost]:
        """Disabled by policy: posts-only mode forbids ingesting Reddit comments/replies."""
        return []

    def _search_subreddit_sync(self, client: Any, subreddit_name: str, keyword: str, limit: int) -> list[RawPost]:
        results: list[RawPost] = []
        window_hours = int(getattr(self.settings, "LEAD_WINDOW_HOURS", 24))
        cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)
        subreddit = client.subreddit(subreddit_name)
        for submission in subreddit.search(keyword, sort="new", time_filter="day", limit=limit):
            posted_at = self._to_utc_datetime(getattr(submission, "created_utc", None))
            if posted_at is None:
                continue
            if posted_at < cutoff:
                # Results are sorted newest-first (`sort="new"`): stop paginating once outside the 24h window.
                break

            title = getattr(submission, "title", "") or ""
            selftext = getattr(submission, "selftext", "") or ""
            full_text = f"{title}\n\n{selftext}".strip() if selftext else title.strip()
            if not full_text:
                continue
            permalink = getattr(submission, "permalink", "") or ""
            url = (
                f"https://www.reddit.com{permalink}"
                if permalink
                else getattr(submission, "url", "")
            )
            if not url or is_profile_or_non_post(url, full_text):
                continue
            author = getattr(submission, "author", None)
            author_str = str(author) if author else None
            results.append(
                RawPost(
                    platform=Platform.REDDIT,
                    url=url,
                    author_name=None,
                    author_handle=f"u/{author_str}" if author_str else None,
                    text=full_text,
                    posted_at=posted_at,
                    metadata={
                        "kind": "submission",
                        "subreddit": str(getattr(submission, "subreddit", subreddit_name)),
                    },
                )
            )
        return results

    async def _search_reddit_via_serpapi(
        self, keyword: str, *, window_hours: float, limit: int
    ) -> list[RawPost]:
        """Primary Reddit search via SerpAPI (`site:reddit.com`, `tbs=qdr:d`, `start` pagination, posts-only)."""
        api_key = self.settings.SERP_API_KEY
        if not api_key or not api_key.strip():
            return []
        query = build_serp_query("site:reddit.com", keyword)
        cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)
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
                    api_key=api_key,
                    query=query,
                    num_results=page_size,
                    start=start_offset,
                    tbs=serp_tbs_for_window(window_hours),
                    http_client=self._http_client,
                )
            except Exception as exc:
                if page_idx > 0 and posts:
                    logger.warning(
                        "SerpAPI Reddit pagination error on later page; keeping collected posts",
                        extra={"start": start_offset, "error": str(exc)},
                    )
                    break
                raise
            if not organic:
                break

            candidates: list[tuple[str, str | None, dict[str, Any]]] = []
            id_map: dict[str, dict[str, Any]] = {}
            ids_to_lookup: list[str] = []
            for item in organic:
                link = str(item.get("link") or "").strip()
                if not link or link in seen_urls:
                    continue
                if not is_valid_post_url_for_platform(Platform.REDDIT, link):
                    continue
                m = _REDDIT_COMMENT_ID_RE.search(link)
                post_id = m.group(1) if m else None
                if post_id and post_id not in ids_to_lookup:
                    ids_to_lookup.append(post_id)
                candidates.append((link, post_id, item))

            if ids_to_lookup:
                try:
                    if self._http_client is not None:
                        resp = await self._http_client.get(
                            "https://arctic-shift.photon-reddit.com/api/posts/ids",
                            params={"ids": ",".join(ids_to_lookup[:50])},
                        )
                    else:
                        async with httpx.AsyncClient(timeout=10.0, trust_env=use_proxy_env()) as client:
                            resp = await client.get(
                                "https://arctic-shift.photon-reddit.com/api/posts/ids",
                                params={"ids": ",".join(ids_to_lookup[:50])},
                            )
                    if resp.status_code == 200:
                        for row in resp.json().get("data", []):
                            if isinstance(row, dict) and row.get("id"):
                                id_map[str(row["id"])] = row
                except Exception as exc:
                    logger.debug("Arctic Shift ID hydration failed", extra={"error": str(exc)})

            page_had_recent = False
            for link, post_id, item in candidates:
                if link in seen_urls:
                    continue
                hydrated = id_map.get(post_id) if post_id else None
                posted_at: datetime | None = None
                author_handle: str | None = None
                text = ""
                if hydrated:
                    posted_at = self._to_utc_datetime(hydrated.get("created_utc"))
                    author = str(hydrated.get("author") or "").strip()
                    if author and author not in {"[deleted]", "AutoModerator", "None"}:
                        author_handle = author if author.startswith("u/") else f"u/{author}"
                    title_h = str(hydrated.get("title") or "").strip()
                    body_h = str(hydrated.get("selftext") or "").strip()
                    if body_h in {"[deleted]", "[removed]"}:
                        body_h = ""
                    text = f"{title_h}\n\n{body_h}".strip() if title_h and body_h else (title_h or body_h)
                if posted_at is None:
                    posted_at = extract_serp_item_date(item)
                if posted_at is None:
                    posted_at = await fetch_page_published_at(
                        link, user_agent=self.user_agent, http_client=self._http_client
                    )
                if not text:
                    t = str(item.get("title") or "").strip()
                    s = str(item.get("snippet") or "").strip()
                    text = f"{t}\n{s}".strip() if t and s else (s or t)
                if not text or posted_at is None or posted_at < cutoff or is_profile_or_non_post(link, text):
                    continue
                page_had_recent = True
                seen_urls.add(link)
                posts.append(
                    RawPost(
                        platform=Platform.REDDIT,
                        url=link,
                        author_name=None,
                        author_handle=author_handle,
                        text=text[:4000],
                        posted_at=posted_at,
                        metadata={
                            "source": "serpapi_arctic_ids" if hydrated else "serpapi",
                            "kind": "submission",
                        },
                    )
                )
                if len(posts) >= limit:
                    break

            if not should_advance_serp_page(organic, page_had_recent=page_had_recent, page_size=page_size):
                break
            start_offset += len(organic)

        return posts

    async def _search_via_praw(self, keyword: str, *, effective_limit: int) -> list[RawPost]:
        client = self._get_client()
        scopes = ("all",) + TARGET_SUBREDDITS
        per_scope_limit = max(25, min(200, max(1, effective_limit // 4)))

        collected: list[RawPost] = []
        seen_urls: set[str] = set()
        for sub_name in scopes:
            if len(collected) >= effective_limit:
                break
            batch = await self._execute_with_backoff(
                f"reddit_search:r/{sub_name}:{keyword}",
                lambda s=sub_name: asyncio.to_thread(
                    self._search_subreddit_sync, client, s, keyword, per_scope_limit
                ),
            )
            for item in batch:
                if item.url in seen_urls:
                    continue
                seen_urls.add(item.url)
                collected.append(item)
                if len(collected) >= effective_limit:
                    break
        return collected

    async def search(self, keyword: str, limit: int | None = None) -> list[RawPost]:
        """Search Reddit submissions strictly within LEAD_WINDOW_HOURS.

        Priority:
        1. Injected `_reddit_client` (test harness)
        2. SerpAPI PRIMARY (`site:reddit.com`, `tbs=qdr:d`, posts-only `/r/*/comments/*`, `start` pagination)
           + optional PRAW / Arctic Shift supplement when configured
        3. PRAW fallback (only if SerpAPI is unset and valid REDDIT_CLIENT_ID/SECRET exist)
        4. Zero-key public fallback (only if `public_fallback=True`)
        """
        effective_limit = int(
            limit if limit is not None else getattr(self.settings, "REDDIT_MAX_POSTS_PER_KEYWORD", 200)
        )
        window_hours = float(getattr(self.settings, "LEAD_WINDOW_HOURS", 24))

        if self._reddit_client is not None:
            return await self._search_via_praw(keyword, effective_limit=effective_limit)

        collected: list[RawPost] = []
        seen_urls: set[str] = set()

        if self.has_serpapi_credentials():
            try:
                serp_posts = await self._search_reddit_via_serpapi(
                    keyword, window_hours=window_hours, limit=effective_limit
                )
                for p in serp_posts:
                    if p.url not in seen_urls:
                        seen_urls.add(p.url)
                        collected.append(p)
            except Exception as exc:
                if not self.has_praw_credentials() and not self.public_fallback:
                    raise
                logger.warning("SerpAPI primary Reddit search failed; trying fallback", extra={"error": str(exc)})

            # Optional PRAW supplement only if valid REDDIT_CLIENT_ID/SECRET also exist
            if len(collected) < effective_limit and self.has_praw_credentials():
                try:
                    praw_posts = await self._search_via_praw(
                        keyword, effective_limit=effective_limit - len(collected)
                    )
                    for p in praw_posts:
                        if p.url not in seen_urls:
                            seen_urls.add(p.url)
                            collected.append(p)
                except Exception as exc:
                    logger.warning("Optional PRAW Reddit supplement failed; continuing with SerpAPI results", extra={"error": str(exc)})

            if len(collected) < effective_limit and self.public_fallback:
                pub_posts = await fetch_reddit_public_posts(
                    keyword,
                    limit=effective_limit - len(collected),
                    max_age_hours=window_hours,
                    user_agent=self.user_agent,
                )
                for p in pub_posts:
                    if p.url not in seen_urls:
                        seen_urls.add(p.url)
                        collected.append(p)
            return collected[:effective_limit]

        if self.has_praw_credentials():
            try:
                return await self._search_via_praw(keyword, effective_limit=effective_limit)
            except Exception as exc:
                if self.public_fallback:
                    logger.warning("PRAW Reddit search failed; falling back to public sources", extra={"error": str(exc)})
                    return await fetch_reddit_public_posts(
                        keyword,
                        limit=effective_limit,
                        max_age_hours=window_hours,
                        user_agent=self.user_agent,
                    )
                raise

        if self.public_fallback:
            await asyncio.sleep(0.15)
            return await fetch_reddit_public_posts(
                keyword,
                limit=effective_limit,
                max_age_hours=window_hours,
                user_agent=self.user_agent,
            )

        self._get_client()  # raises CrawlerCredentialsMissingError cleanly
        return []
