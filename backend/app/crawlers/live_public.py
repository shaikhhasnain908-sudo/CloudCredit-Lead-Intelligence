"""Zero-key public live fetchers for Reddit, Quora, and LinkedIn.

Uses public endpoints that work without API keys or browser automation:
- Reddit: Arctic Shift submission search (primary) + PullPush submission/comment search (secondary)
- Quora: Google News RSS indexed queries (`site:quora.com`)
- LinkedIn: Google News RSS indexed public posts (`site:linkedin.com/posts OR site:linkedin.com/pulse`)
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import logging
import re
import time
import xml.etree.ElementTree as ET

import httpx

from app.crawlers.base import RawPost
from app.models.enums import Platform

logger = logging.getLogger(__name__)

ARCTIC_SHIFT_URL = "https://arctic-shift.photon-reddit.com/api/posts/search"
PULLPUSH_SUBMISSIONS_URL = "https://api.pullpush.io/reddit/search/submission/"
PULLPUSH_COMMENTS_URL = "https://api.pullpush.io/reddit/search/comment/"
GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search"

PUBLIC_SUBREDDITS: tuple[str, ...] = (
    "startups",
    "SaaS",
    "aws",
    "googlecloud",
    "azure",
)

# Short circuit-breakers avoid hammering upstream APIs when rate-limited (422/429)
_ARCTIC_COOLDOWN_UNTIL: float = 0.0
_PULLPUSH_COOLDOWN_UNTIL: float = 0.0

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = _TAG_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _to_utc_from_epoch(value: float | int | str | None) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _parse_rss_pubdate(raw: str | None) -> datetime | None:
    if not raw or not raw.strip():
        return None
    try:
        dt = parsedate_to_datetime(raw.strip())
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _build_reddit_query_variants(keyword: str) -> list[str]:
    """Generate focused query variants while preserving keyword intent."""
    cleaned = keyword.strip()
    variants = [cleaned]
    lowered = cleaned.lower()
    if "program" in lowered:
        variants.append(re.sub(r"\bprogram\b", "", cleaned, flags=re.IGNORECASE).strip())
    if "microsoft " in lowered:
        variants.append(re.sub(r"\bmicrosoft\s+", "", cleaned, flags=re.IGNORECASE).strip())
    if "free " in lowered and "credit" in lowered:
        variants.append("cloud credits")
    seen: set[str] = set()
    ordered: list[str] = []
    for item in variants:
        key = item.lower()
        if item and key not in seen:
            seen.add(key)
            ordered.append(item)
    return ordered


def _extract_reddit_item(item: dict, *, source_name: str, kind: str = "submission") -> RawPost | None:
    if kind == "comment":
        body = str(item.get("body") or "").strip()
        if not body or body in {"[deleted]", "[removed]"}:
            return None
        text = body
    else:
        title = str(item.get("title") or "").strip()
        selftext = str(item.get("selftext") or "").strip()
        if selftext in {"[deleted]", "[removed]"}:
            selftext = ""
        text = f"{title}\n\n{selftext}".strip() if title and selftext else (title or selftext)
    if not text:
        return None

    permalink = str(item.get("permalink") or "").strip()
    subreddit = str(item.get("subreddit") or "").strip()
    item_id = str(item.get("id") or "").strip()
    if permalink.startswith("/"):
        url = f"https://www.reddit.com{permalink}"
    elif permalink.startswith("http"):
        url = permalink
    elif subreddit and item_id:
        url = f"https://www.reddit.com/r/{subreddit}/comments/{item_id}/"
    else:
        url = str(item.get("url") or "").strip()

    if not url or "reddit.com" not in url.lower():
        return None

    author = str(item.get("author") or "").strip()
    if author in {"", "[deleted]", "AutoModerator", "None"}:
        author_handle = None
    else:
        author_handle = author if author.startswith("u/") else f"u/{author}"

    return RawPost(
        platform=Platform.REDDIT,
        url=url,
        author_name=None,
        author_handle=author_handle,
        text=text[:4000],
        posted_at=_to_utc_from_epoch(item.get("created_utc")),
        metadata={
            "source": source_name,
            "kind": kind,
            "subreddit": subreddit,
        },
    )


def _select_subreddits_for_keyword(keyword: str) -> tuple[str, ...]:
    """Pick 2-3 highest-signal subreddits for a keyword to minimize rate-limit pressure."""
    lower = keyword.lower()
    if "google" in lower or "gcp" in lower:
        return ("googlecloud", "startups", "SaaS")
    if "azure" in lower or "microsoft" in lower:
        return ("azure", "startups", "SaaS")
    if "aws" in lower:
        return ("aws", "startups", "SaaS")
    return ("startups", "SaaS", "aws")


async def fetch_reddit_public_posts(
    keyword: str,
    *,
    limit: int = 20,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> list[RawPost]:
    """Fetch live Reddit posts via Arctic Shift + PullPush without API keys."""
    global _ARCTIC_COOLDOWN_UNTIL, _PULLPUSH_COOLDOWN_UNTIL

    if limit <= 0:
        return []

    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    collected: list[RawPost] = []
    seen_urls: set[str] = set()
    queries = _build_reddit_query_variants(keyword)
    q = queries[0]
    target_subs = _select_subreddits_for_keyword(keyword)

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=6.0, follow_redirects=True)
    try:
        per_sub_limit = max(3, min(10, limit))
        now = time.monotonic()

        if now >= _ARCTIC_COOLDOWN_UNTIL:
            for sub in target_subs:
                if len(collected) >= limit:
                    break
                try:
                    resp = await client.get(
                        ARCTIC_SHIFT_URL,
                        params={"subreddit": sub, "query": q, "limit": per_sub_limit},
                        headers=headers,
                    )
                    if resp.status_code in {422, 429}:
                        _ARCTIC_COOLDOWN_UNTIL = time.monotonic() + 60.0
                        logger.info(
                            "Arctic Shift rate/timeout cooldown triggered; switching to PullPush",
                            extra={"status": resp.status_code, "subreddit": sub, "query": q},
                        )
                        break
                    if resp.status_code != 200:
                        continue
                    rows = resp.json().get("data", [])
                    for item in rows:
                        if not isinstance(item, dict):
                            continue
                        post = _extract_reddit_item(item, source_name="arctic_shift", kind="submission")
                        if post is None or post.url in seen_urls:
                            continue
                        seen_urls.add(post.url)
                        collected.append(post)
                        if len(collected) >= limit:
                            break
                except Exception as exc:
                    logger.debug(
                        "Arctic Shift lookup error",
                        extra={"subreddit": sub, "query": q, "error": str(exc)},
                    )

        # Secondary PullPush lookup (submission first, comment only if submission yielded 0)
        if len(collected) < limit and time.monotonic() >= _PULLPUSH_COOLDOWN_UNTIL:
            remaining = limit - len(collected)
            endpoints = [(PULLPUSH_SUBMISSIONS_URL, "submission")]
            if not collected:
                endpoints.append((PULLPUSH_COMMENTS_URL, "comment"))
            for endpoint, kind in endpoints:
                if len(collected) >= limit:
                    break
                if kind == "comment" and collected:
                    break
                try:
                    resp = await client.get(
                        endpoint,
                        params={"q": q, "size": min(12, remaining + 2), "sort": "desc"},
                        headers=headers,
                        timeout=7.0,
                    )
                    if resp.status_code == 429:
                        _PULLPUSH_COOLDOWN_UNTIL = time.monotonic() + 30.0
                        break
                    if resp.status_code != 200:
                        continue
                    rows = resp.json().get("data", [])
                    for item in rows:
                        if not isinstance(item, dict):
                            continue
                        post = _extract_reddit_item(item, source_name="pullpush", kind=kind)
                        if post is None or post.url in seen_urls:
                            continue
                        seen_urls.add(post.url)
                        collected.append(post)
                        if len(collected) >= limit:
                            break
                except Exception as exc:
                    logger.debug(
                        "PullPush lookup error",
                        extra={"endpoint": endpoint, "query": q, "error": str(exc)},
                    )
    finally:
        if owns_client:
            await client.aclose()

    return collected[:limit]


async def _fetch_google_news_rss(
    query: str,
    *,
    limit: int = 20,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, str | None]]:
    """Fetch and parse RSS items from Google News public RSS search."""
    headers = {"User-Agent": user_agent, "Accept": "application/rss+xml, application/xml, text/xml"}
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=10.0, follow_redirects=True)
    try:
        resp = await client.get(
            GOOGLE_NEWS_RSS_URL,
            params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"},
            headers=headers,
        )
        if resp.status_code != 200:
            logger.warning(
                "Google News RSS returned non-200 status",
                extra={"status": resp.status_code, "query": query},
            )
            return []
        root = ET.fromstring(resp.text)
    except Exception as exc:
        logger.warning(
            "Failed fetching/parsing Google News RSS",
            extra={"query": query, "error": str(exc)},
        )
        return []
    finally:
        if owns_client:
            await client.aclose()

    items: list[dict[str, str | None]] = []
    for node in root.findall("./channel/item"):
        title = _strip_html(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        desc = _strip_html(node.findtext("description") or "")
        pub_date = (node.findtext("pubDate") or "").strip() or None
        source_el = node.find("source")
        source_name = (source_el.text or "").strip() if source_el is not None else ""
        source_url = source_el.attrib.get("url", "").strip() if source_el is not None else ""
        if not link or not title:
            continue
        items.append(
            {
                "title": title,
                "link": link,
                "description": desc,
                "pub_date": pub_date,
                "source_name": source_name,
                "source_url": source_url,
            }
        )
        if len(items) >= limit * 2:
            break
    return items


async def fetch_quora_public_posts(
    keyword: str,
    *,
    limit: int = 20,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> list[RawPost]:
    """Fetch public Quora discussions indexed in Google News RSS without API keys."""
    if limit <= 0:
        return []

    query = f'site:quora.com "{keyword.strip()}"'
    rss_items = await _fetch_google_news_rss(
        query, limit=limit, user_agent=user_agent, http_client=http_client
    )

    posts: list[RawPost] = []
    seen_urls: set[str] = set()
    for item in rss_items:
        title = item["title"] or ""
        desc = item["description"] or ""
        source_url = (item["source_url"] or "").lower()
        source_name = (item["source_name"] or "").lower()
        link = item["link"] or ""

        if "quora" not in source_url and "quora" not in source_name and "quora" not in title.lower():
            continue

        clean_title = re.sub(r"\s*[-–|]\s*Quora\s*$", "", title, flags=re.IGNORECASE).strip()
        clean_desc = re.sub(r"\s*Quora\s*$", "", desc, flags=re.IGNORECASE).strip()
        if clean_desc and clean_desc.lower() not in clean_title.lower() and clean_title.lower() not in clean_desc.lower():
            text = f"{clean_title}\n{clean_desc}".strip()
        else:
            text = clean_title or clean_desc
        if not text or link in seen_urls:
            continue

        seen_urls.add(link)
        posts.append(
            RawPost(
                platform=Platform.QUORA,
                url=link,
                author_name=None,
                author_handle=None,
                text=text[:3000],
                posted_at=_parse_rss_pubdate(item["pub_date"]),
                metadata={"source": "google_news_rss", "site": "quora.com"},
            )
        )
        if len(posts) >= limit:
            break
    return posts


def _extract_linkedin_author(title: str) -> str | None:
    match = re.match(
        r"^([^|\-–:]{2,60}?)\s+(?:on LinkedIn|posted on LinkedIn)\b",
        title,
        flags=re.IGNORECASE,
    )
    if match:
        return match.group(1).strip()
    return None


async def fetch_linkedin_public_posts(
    keyword: str,
    *,
    limit: int = 20,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> list[RawPost]:
    """Fetch public LinkedIn posts/pulse articles indexed in Google News RSS without API keys."""
    if limit <= 0:
        return []

    query = f'(site:linkedin.com/posts OR site:linkedin.com/pulse) "{keyword.strip()}"'
    rss_items = await _fetch_google_news_rss(
        query, limit=limit, user_agent=user_agent, http_client=http_client
    )

    posts: list[RawPost] = []
    seen_urls: set[str] = set()
    for item in rss_items:
        title = item["title"] or ""
        desc = item["description"] or ""
        source_url = (item["source_url"] or "").lower()
        source_name = (item["source_name"] or "").lower()
        link = item["link"] or ""

        if "linkedin" not in source_url and "linkedin" not in source_name and "linkedin" not in title.lower():
            continue

        author_name = _extract_linkedin_author(title)
        clean_title = re.sub(r"\s*[-–|]\s*LinkedIn\s*$", "", title, flags=re.IGNORECASE).strip()
        clean_desc = re.sub(r"\s*LinkedIn\s*$", "", desc, flags=re.IGNORECASE).strip()
        if clean_desc and clean_desc.lower() not in clean_title.lower() and clean_title.lower() not in clean_desc.lower():
            text = f"{clean_title}\n{clean_desc}".strip()
        else:
            text = clean_title or clean_desc
        if not text or link in seen_urls:
            continue

        seen_urls.add(link)
        posts.append(
            RawPost(
                platform=Platform.LINKEDIN,
                url=link,
                author_name=author_name,
                author_handle=None,
                text=text[:3000],
                posted_at=_parse_rss_pubdate(item["pub_date"]),
                metadata={"source": "google_news_rss", "site": "linkedin.com"},
            )
        )
        if len(posts) >= limit:
            break
    return posts
