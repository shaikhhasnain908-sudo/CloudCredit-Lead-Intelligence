"""Reddit crawler powered by official Reddit API via PRAW."""

import asyncio
from datetime import datetime, timezone
import logging
from typing import Any

import praw

from app.core.config import Settings
from app.crawlers.base import BaseCrawler, CrawlerCredentialsMissingError, RawPost
from app.crawlers.live_public import fetch_reddit_public_posts
from app.models.enums import Platform

logger = logging.getLogger(__name__)

TARGET_SUBREDDITS: tuple[str, ...] = (
    "aws",
    "AWSCertifications",
    "startups",
    "SaaS",
    "devops",
    "googlecloud",
    "azure",
    "Entrepreneur",
    "indiehackers",
    "learnprogramming",
)


class RedditCrawler(BaseCrawler):
    """Official Reddit API crawler via PRAW searching site-wide and targeted subreddits."""

    platform = Platform.REDDIT

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        reddit_client: Any = None,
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
        self.public_fallback = public_fallback
        self.user_agent = self.settings.REDDIT_USER_AGENT or self.user_agent

    def is_configured(self) -> bool:
        if self._reddit_client is not None:
            return True
        return bool(
            self.settings.REDDIT_CLIENT_ID
            and self.settings.REDDIT_CLIENT_ID.strip()
            and self.settings.REDDIT_CLIENT_SECRET
            and self.settings.REDDIT_CLIENT_SECRET.strip()
        )

    def _get_client(self) -> Any:
        if self._reddit_client is not None:
            return self._reddit_client
        if not self.is_configured():
            logger.warning(
                "Reddit credentials missing; skipping live Reddit crawl",
                extra={"missing": ["REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"]},
            )
            raise CrawlerCredentialsMissingError(
                "REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET are not configured."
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
        posts: list[RawPost] = []
        comments_obj = getattr(submission, "comments", None)
        if comments_obj is None:
            return posts
        if hasattr(comments_obj, "replace_more"):
            try:
                comments_obj.replace_more(limit=0)
            except Exception:
                pass

        tokens = [t.lower() for t in keyword.split() if len(t) >= 3]
        for comment in list(comments_obj)[:15]:
            body = getattr(comment, "body", "") or ""
            if not body or body in {"[deleted]", "[removed]"}:
                continue
            lowered = body.lower()
            if not any(tok in lowered for tok in tokens) and "credit" not in lowered:
                continue
            permalink = getattr(comment, "permalink", "") or ""
            if not permalink:
                continue
            author = getattr(comment, "author", None)
            author_str = str(author) if author else None
            posts.append(
                RawPost(
                    platform=Platform.REDDIT,
                    url=f"https://www.reddit.com{permalink}",
                    author_name=None,
                    author_handle=f"u/{author_str}" if author_str else None,
                    text=body.strip(),
                    posted_at=RedditCrawler._to_utc_datetime(getattr(comment, "created_utc", None)),
                    metadata={"kind": "comment", "subreddit": str(getattr(submission, "subreddit", ""))},
                )
            )
            if len(posts) >= max_comments:
                break
        return posts

    def _search_subreddit_sync(self, client: Any, subreddit_name: str, keyword: str, limit: int) -> list[RawPost]:
        results: list[RawPost] = []
        subreddit = client.subreddit(subreddit_name)
        for submission in subreddit.search(keyword, sort="new", time_filter="month", limit=limit):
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
            if not url:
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
                    posted_at=self._to_utc_datetime(getattr(submission, "created_utc", None)),
                    metadata={
                        "kind": "submission",
                        "subreddit": str(getattr(submission, "subreddit", subreddit_name)),
                    },
                )
            )
            results.extend(self._extract_relevant_comments(submission, keyword))
        return results

    async def search(self, keyword: str, limit: int = 50) -> list[RawPost]:
        """Search Reddit via official PRAW credentials or zero-key Arctic Shift/PullPush fallback."""
        if not self.is_configured():
            if self.public_fallback:
                await asyncio.sleep(0.15)
                return await fetch_reddit_public_posts(
                    keyword,
                    limit=limit,
                    user_agent=self.user_agent,
                )
        try:
            client = self._get_client()
        except Exception as exc:
            if self._reddit_client is None and self.public_fallback:
                logger.warning("Reddit PRAW auth failed; falling back to public sources", extra={"error": str(exc)})
                return await fetch_reddit_public_posts(keyword, limit=limit, user_agent=self.user_agent)
            raise
        scopes = ("all",) + TARGET_SUBREDDITS
        per_scope_limit = max(3, min(15, max(1, limit // len(scopes)) + 2))

        collected: list[RawPost] = []
        seen_urls: set[str] = set()

        try:
            for sub_name in scopes:
                if len(collected) >= limit:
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
                    if len(collected) >= limit:
                        break
        except Exception as exc:
            if self._reddit_client is None and self.public_fallback and not collected:
                logger.warning("Reddit PRAW search failed; falling back to public sources", extra={"error": str(exc)})
                return await fetch_reddit_public_posts(keyword, limit=limit, user_agent=self.user_agent)
            raise

        return collected
