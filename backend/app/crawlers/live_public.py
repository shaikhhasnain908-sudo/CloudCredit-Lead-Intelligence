"""Zero-key public live fetchers for Reddit, Quora, and LinkedIn.

Uses public endpoints that work without API keys or browser automation:
- Reddit: Arctic Shift submission search (primary) + PullPush submission/comment search (secondary)
- Quora: Google News RSS indexed queries (`site:quora.com`)
- LinkedIn: Google News RSS indexed public posts (`site:linkedin.com/posts OR site:linkedin.com/pulse`)
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import logging
import os
import re
import time
import xml.etree.ElementTree as ET

import httpx

from app.crawlers.base import RawPost, is_profile_or_non_post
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

# Short circuit-breakers and 24h snapshot cache keep real-time fetching fast and rate-limit safe
_ARCTIC_COOLDOWN_UNTIL: float = 0.0
_PULLPUSH_COOLDOWN_UNTIL: float = 0.0
_ARCTIC_SUB_CACHE: dict[str, tuple[float, list[RawPost]]] = {}
_RSS_CACHE: dict[str, tuple[float, list[dict[str, str | None]]]] = {}
_LOOP_ARCTIC_SEMS: dict[int, asyncio.Semaphore] = {}
_CACHE_TTL_SECONDS: float = 300.0
MAX_LIVE_POST_AGE_HOURS: float = 24.0


def _get_arctic_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    key = id(loop)
    sem = _LOOP_ARCTIC_SEMS.get(key)
    if sem is None:
        if len(_LOOP_ARCTIC_SEMS) > 32:
            _LOOP_ARCTIC_SEMS.clear()
        sem = asyncio.Semaphore(2)
        _LOOP_ARCTIC_SEMS[key] = sem
    return sem


def clear_live_caches() -> None:
    """Clear per-run live RSS and Arctic Shift caches so each manual/scheduled fetch pulls fresh data."""
    _ARCTIC_SUB_CACHE.clear()
    _RSS_CACHE.clear()


def use_proxy_env() -> bool:
    """Only honor explicit HTTP(S)_PROXY env vars so stale OS registry proxies never break live crawlers."""
    return bool(
        os.environ.get("HTTP_PROXY")
        or os.environ.get("HTTPS_PROXY")
        or os.environ.get("http_proxy")
        or os.environ.get("https_proxy")
    )

_TAG_RE = re.compile(r"<[^>]+>")
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_WHITESPACE_RE = re.compile(r"\s+")


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = _MD_IMG_RE.sub(" ", text)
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
        subreddit_ctx = str(item.get("subreddit") or "").strip()
        if subreddit_ctx and subreddit_ctx.lower() not in body.lower():
            text = f"[r/{subreddit_ctx}] {body}"
        else:
            text = body
    else:
        title = str(item.get("title") or "").strip()
        selftext = str(item.get("selftext") or "").strip()
        if selftext in {"[deleted]", "[removed]"}:
            selftext = ""
        text = f"{title}\n\n{selftext}".strip() if title and selftext else (title or selftext)
    text = _WHITESPACE_RE.sub(" ", _MD_IMG_RE.sub(" ", text)).strip()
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


def _is_within_last_hours(dt: datetime | None, max_age_hours: float = MAX_LIVE_POST_AGE_HOURS) -> bool:
    """Strictly allow only posts published within the last `max_age_hours` (default 24h)."""
    if dt is None:
        return False
    aware = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    age = now - aware
    return timedelta(minutes=-10) <= age <= timedelta(hours=max_age_hours)


def _matches_live_keyword(text: str, keyword: str) -> bool:
    """Check whether a live <24h post genuinely relates to cloud credits/grants/support requests."""
    lowered = text.lower()
    cleaned_kw = keyword.strip().lower()
    if cleaned_kw and cleaned_kw in lowered:
        return True
    tokens = [
        t
        for t in re.findall(r"[a-z0-9]+", cleaned_kw)
        if len(t) >= 3 and t not in {"for", "and", "the", "program", "support", "startup", "startups", "free", "cloud", "how", "get", "need", "looking"}
    ]
    if len(tokens) >= 2 and all(tok in lowered for tok in tokens):
        return True
    has_cloud = any(
        c in lowered
        for c in ("aws", "amazon web services", "gcp", "google cloud", "azure", "microsoft", "cloud", "ec2", "bedrock", "vertex")
    )
    has_signal = any(
        s in lowered
        for s in ("credit", "credits", "activate", "founders hub", "free tier", "free-tier", "quota", "cloud bill", "aws bill", "gcp bill", "azure bill", "free cloud")
    )
    return has_cloud and has_signal


def _select_subreddits_for_keyword(keyword: str) -> tuple[str, ...]:
    """Pick highest-signal cloud & startup subreddits for concurrent <24h discovery."""
    lower = keyword.lower()
    core = (
        "startups",
        "startup",
        "SaaS",
        "Entrepreneur",
        "indiehackers",
        "SideProject",
        "microsaas",
        "AI_Agents",
        "OpenAI",
        "ClaudeAI",
        "LocalLLaMA",
        "devops",
        "ycombinator",
        "MachineLearning",
        "webdev",
        "smallbusiness",
        "EntrepreneurRideAlong",
        "selfhosted",
        "cloudcomputing",
        "cloud",
        "vibecoding",
        "Startup_Ideas",
        "buildinpublic",
        "LLMDevs",
        "datascience",
        "kubernetes",
        "sysadmin",
        "solopreneur",
        "softwareengineering",
        "nextjs",
        "artificial",
        "programming",
        "cscareerquestions",
        "learnprogramming",
    )
    if "google" in lower or "gcp" in lower:
        return ("googlecloud",) + core + ("aws", "azure")
    if "azure" in lower or "microsoft" in lower:
        return ("AZURE",) + core + ("aws", "googlecloud")
    if "aws" in lower:
        return ("aws",) + core + ("azure", "googlecloud")
    return ("startups", "SaaS", "aws", "AZURE", "googlecloud") + core[2:]


async def fetch_reddit_public_posts(
    keyword: str,
    *,
    limit: int = 20,
    max_age_hours: float = MAX_LIVE_POST_AGE_HOURS,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> list[RawPost]:
    """Fetch live Reddit posts strictly within `max_age_hours` (24h) without API keys."""
    global _ARCTIC_COOLDOWN_UNTIL, _PULLPUSH_COOLDOWN_UNTIL

    if limit <= 0:
        return []

    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    collected: list[RawPost] = []
    seen_urls: set[str] = set()
    queries = _build_reddit_query_variants(keyword)
    q = queries[0]
    target_subs = _select_subreddits_for_keyword(keyword)
    cutoff_epoch = int((datetime.now(timezone.utc) - timedelta(hours=max_age_hours)).timestamp())

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(
        timeout=8.0, follow_redirects=True, trust_env=use_proxy_env()
    )
    try:
        mono_now = time.monotonic()

        if mono_now >= _ARCTIC_COOLDOWN_UNTIL:
            sem = _get_arctic_semaphore()

            async def _load_sub(sub: str) -> list[RawPost]:
                global _ARCTIC_COOLDOWN_UNTIL
                cached = _ARCTIC_SUB_CACHE.get(sub) if owns_client else None
                if cached is not None and (time.monotonic() - cached[0]) <= _CACHE_TTL_SECONDS:
                    return cached[1]
                rows_collected: list[RawPost] = []
                max_pages = 5 if owns_client else 1
                had_error = False
                async with sem:
                    before_ts: int | None = None
                    for page_idx in range(max_pages):
                        if time.monotonic() < _ARCTIC_COOLDOWN_UNTIL:
                            had_error = True
                            break
                        try:
                            params: dict[str, int | str] = {
                                "subreddit": sub,
                                "after": cutoff_epoch,
                                "limit": 100,
                            }
                            if before_ts is not None:
                                params["before"] = before_ts
                            resp = await client.get(
                                ARCTIC_SHIFT_URL,
                                params=params,
                                headers=headers,
                            )
                            if resp.status_code == 422 and owns_client:
                                await asyncio.sleep(0.55)
                                resp = await client.get(
                                    ARCTIC_SHIFT_URL,
                                    params=params,
                                    headers=headers,
                                )
                            if resp.status_code == 429:
                                _ARCTIC_COOLDOWN_UNTIL = time.monotonic() + 30.0
                                had_error = True
                                logger.info(
                                    "Arctic Shift cooldown triggered",
                                    extra={"status": resp.status_code, "subreddit": sub},
                                )
                                break
                            if resp.status_code != 200:
                                had_error = page_idx == 0
                                break
                            raw_rows = resp.json().get("data", [])
                            if not raw_rows:
                                break
                            oldest_in_page: int | None = None
                            for item in raw_rows:
                                if not isinstance(item, dict):
                                    continue
                                ts_val = item.get("created_utc")
                                if ts_val is not None:
                                    try:
                                        ts_int = int(float(ts_val))
                                        oldest_in_page = ts_int if oldest_in_page is None else min(oldest_in_page, ts_int)
                                    except (TypeError, ValueError):
                                        pass
                                post = _extract_reddit_item(item, source_name="arctic_shift", kind="submission")
                                if post is not None and _is_within_last_hours(post.posted_at, max_age_hours):
                                    rows_collected.append(post)
                            if len(raw_rows) < 25 or oldest_in_page is None or oldest_in_page <= cutoff_epoch:
                                break
                            if before_ts is not None and oldest_in_page >= before_ts:
                                break
                            before_ts = oldest_in_page - 1
                            if owns_client:
                                await asyncio.sleep(0.15)
                        except Exception as exc:
                            had_error = page_idx == 0
                            logger.debug(
                                "Arctic Shift lookup error",
                                extra={"subreddit": sub, "kind": "submission", "error": str(exc)},
                            )
                            break
                if owns_client and not had_error and time.monotonic() >= _ARCTIC_COOLDOWN_UNTIL:
                    _ARCTIC_SUB_CACHE[sub] = (time.monotonic(), rows_collected)
                return rows_collected

            if owns_client:
                batches = await asyncio.gather(*[_load_sub(sub) for sub in target_subs])
            else:
                batches = [await _load_sub(sub) for sub in target_subs]

            for sub_posts in batches:
                for post in sub_posts:
                    if post.url in seen_urls:
                        continue
                    if not _is_within_last_hours(post.posted_at, max_age_hours):
                        continue
                    if not _matches_live_keyword(post.text, keyword):
                        continue
                    seen_urls.add(post.url)
                    collected.append(post)
                    if len(collected) >= limit:
                        break
                if len(collected) >= limit:
                    break

        # Secondary PullPush lookup restricted strictly to `after=cutoff_epoch` (last 24h), submissions only
        if len(collected) < limit and time.monotonic() >= _PULLPUSH_COOLDOWN_UNTIL:
            remaining = limit - len(collected)
            endpoints = [(PULLPUSH_SUBMISSIONS_URL, "submission")]
            for endpoint, kind in endpoints:
                if len(collected) >= limit:
                    break
                try:
                    resp = await client.get(
                        endpoint,
                        params={
                            "q": q,
                            "after": cutoff_epoch,
                            "size": min(15, remaining + 3),
                            "sort": "desc",
                        },
                        headers=headers,
                        timeout=2.0,
                    )
                    if resp.status_code in {429, 502, 503, 504}:
                        _PULLPUSH_COOLDOWN_UNTIL = time.monotonic() + 90.0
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
                        if not _is_within_last_hours(post.posted_at, max_age_hours):
                            continue
                        seen_urls.add(post.url)
                        collected.append(post)
                        if len(collected) >= limit:
                            break
                except Exception as exc:
                    _PULLPUSH_COOLDOWN_UNTIL = time.monotonic() + 90.0
                    logger.debug(
                        "PullPush lookup error",
                        extra={"endpoint": endpoint, "query": q, "error": str(exc)},
                    )

        # Tertiary <24h Google News RSS fallback for indexed Reddit posts (cached across keywords in live runs)
        if len(collected) < limit:
            if owns_client:
                rd_batches = await asyncio.gather(
                    _fetch_google_news_rss(
                        'site:reddit.com ("AWS credits" OR "AWS Activate" OR "cloud credits" OR "startup credits") when:7d',
                        limit=max(limit, 80),
                        user_agent=user_agent,
                        http_client=client,
                        allow_cache=True,
                    ),
                    _fetch_google_news_rss(
                        'site:reddit.com ("Google Cloud credits" OR "GCP credits" OR "Azure credits" OR "Founders Hub") when:7d',
                        limit=max(limit, 80),
                        user_agent=user_agent,
                        http_client=client,
                        allow_cache=True,
                    ),
                    _fetch_google_news_rss(
                        'site:reddit.com ("need AWS" OR "looking for AWS" OR "AWS bill" OR "free cloud credits") when:3d',
                        limit=max(limit, 60),
                        user_agent=user_agent,
                        http_client=client,
                        allow_cache=True,
                    ),
                )
                rss_items = [*rd_batches[0], *rd_batches[1], *rd_batches[2]]
            else:
                rss_items = await _fetch_google_news_rss(
                    f'site:reddit.com "{q}" when:1d',
                    limit=limit,
                    user_agent=user_agent,
                    http_client=client,
                    allow_cache=False,
                )
            for item in rss_items:
                posted_at = _parse_rss_pubdate(item["pub_date"])
                if not _is_within_last_hours(posted_at, max_age_hours):
                    continue
                link = item["link"] or ""
                title = item["title"] or ""
                desc = item["description"] or ""
                src_u = (item["source_url"] or "").lower()
                src_n = (item["source_name"] or "").lower()
                if "reddit" not in src_u and "reddit" not in src_n and "reddit" not in title.lower():
                    continue
                if not link or link in seen_urls:
                    continue
                clean_title = re.sub(r"\s*[-–|]\s*Reddit\s*$", "", title, flags=re.IGNORECASE).strip()
                clean_desc = re.sub(r"\s*Reddit\s*$", "", desc, flags=re.IGNORECASE).strip()
                if clean_desc and clean_desc.lower() not in clean_title.lower() and clean_title.lower() not in clean_desc.lower():
                    text = f"{clean_title}\n{clean_desc}".strip()
                else:
                    text = clean_title or clean_desc
                if not text or not _matches_live_keyword(text, keyword) or is_profile_or_non_post(link, text):
                    continue
                seen_urls.add(link)
                collected.append(
                    RawPost(
                        platform=Platform.REDDIT,
                        url=link,
                        author_name=None,
                        author_handle=None,
                        text=text[:3000],
                        posted_at=posted_at,
                        metadata={"source": "google_news_rss", "site": "reddit.com", "window": "24h"},
                    )
                )
                if len(collected) >= limit:
                    break
    finally:
        if owns_client:
            await client.aclose()

    collected.sort(key=lambda p: p.posted_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return collected[:limit]


async def _fetch_google_news_rss(
    query: str,
    *,
    limit: int = 20,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
    allow_cache: bool = True,
) -> list[dict[str, str | None]]:
    """Fetch and parse RSS items from Google News public RSS search."""
    if allow_cache and http_client is None:
        cached = _RSS_CACHE.get(query)
        if cached is not None and (time.monotonic() - cached[0]) <= _CACHE_TTL_SECONDS:
            return cached[1]
    elif allow_cache:
        cached = _RSS_CACHE.get(query)
        if cached is not None and (time.monotonic() - cached[0]) <= _CACHE_TTL_SECONDS:
            return cached[1]

    headers = {"User-Agent": user_agent, "Accept": "application/rss+xml, application/xml, text/xml"}
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(
        timeout=10.0, follow_redirects=True, trust_env=use_proxy_env()
    )
    try:
        resp = await client.get(
            GOOGLE_NEWS_RSS_URL,
            params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"},
            headers=headers,
        )
        if resp.status_code != 200 or not resp.text.lstrip().startswith("<"):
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
        if len(items) >= max(limit * 2, 100):
            break
    if allow_cache:
        _RSS_CACHE[query] = (time.monotonic(), items)
    return items


async def fetch_quora_public_posts(
    keyword: str,
    *,
    limit: int = 20,
    max_age_hours: float = MAX_LIVE_POST_AGE_HOURS,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> list[RawPost]:
    """Fetch public Quora discussions published within the last `max_age_hours` (24h)."""
    if limit <= 0:
        return []

    owns = http_client is None
    if owns:
        qu_batches = await asyncio.gather(
            _fetch_google_news_rss(
                'site:quora.com ("AWS credits" OR "Azure credits" OR "Google Cloud credits" OR "GCP credits" OR "cloud credits" OR "AWS Activate") when:7d',
                limit=max(limit, 60),
                user_agent=user_agent,
                allow_cache=True,
            ),
            _fetch_google_news_rss(
                'site:quora.com (AWS OR Azure OR "Google Cloud" OR GCP OR cloud) (credits OR startup OR Activate OR "Founders Hub") when:7d',
                limit=max(limit, 60),
                user_agent=user_agent,
                allow_cache=True,
            ),
            _fetch_google_news_rss(
                'site:quora.com ("AWS credits" OR "cloud credits" OR "AWS Activate" OR "Azure credits" OR "Google Cloud credits") when:30d',
                limit=max(limit, 60),
                user_agent=user_agent,
                allow_cache=True,
            ),
        )
        rss_items = [*qu_batches[0], *qu_batches[1], *qu_batches[2]]
    else:
        query = f'site:quora.com "{keyword.strip()}" when:1d'
        rss_items = await _fetch_google_news_rss(
            query, limit=limit, user_agent=user_agent, http_client=http_client, allow_cache=False
        )
        if not rss_items:
            rss_items = await _fetch_google_news_rss(
                f"site:quora.com {keyword.strip()} when:1d",
                limit=limit,
                user_agent=user_agent,
                http_client=http_client,
                allow_cache=False,
            )

    posts: list[RawPost] = []
    seen_urls: set[str] = set()
    for item in rss_items:
        posted_at = _parse_rss_pubdate(item["pub_date"])
        if not _is_within_last_hours(posted_at, max_age_hours):
            continue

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
        if not text or link in seen_urls or is_profile_or_non_post(link, text):
            continue
        if owns and not _matches_live_keyword(text, keyword):
            continue

        seen_urls.add(link)
        posts.append(
            RawPost(
                platform=Platform.QUORA,
                url=link,
                author_name=None,
                author_handle=None,
                text=text[:3000],
                posted_at=posted_at,
                metadata={"source": "google_news_rss", "site": "quora.com", "window": "24h"},
            )
        )
        if len(posts) >= limit:
            break
    posts.sort(key=lambda p: p.posted_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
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
    max_age_hours: float = MAX_LIVE_POST_AGE_HOURS,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> list[RawPost]:
    """Fetch public LinkedIn posts published within the last `max_age_hours` (24h)."""
    if limit <= 0:
        return []

    owns = http_client is None
    if owns:
        li_batches = await asyncio.gather(
            _fetch_google_news_rss(
                '(site:linkedin.com/posts OR site:linkedin.com/feed/update) ("AWS credits" OR "AWS Activate" OR "Azure credits" OR "Google Cloud credits" OR "GCP credits" OR "cloud credits" OR "Founders Hub") when:7d',
                limit=max(limit, 80),
                user_agent=user_agent,
                allow_cache=True,
            ),
            _fetch_google_news_rss(
                '(site:linkedin.com/posts OR site:linkedin.com/feed/update) ("looking for" OR "need" OR "seeking" OR "anyone know" OR "apply" OR "eligible") ("AWS" OR "Azure" OR "Google Cloud" OR "GCP") ("credits" OR "Activate" OR "Founders Hub" OR "startup") when:3d',
                limit=max(limit, 80),
                user_agent=user_agent,
                allow_cache=True,
            ),
            _fetch_google_news_rss(
                '(site:linkedin.com/posts OR site:linkedin.com/feed/update) ("AWS" OR "Azure" OR "Google Cloud" OR "cloud") ("credits" OR "Activate" OR "Founders Hub" OR "startup program" OR "GPU") when:1d',
                limit=max(limit, 80),
                user_agent=user_agent,
                allow_cache=True,
            ),
        )
        rss_items = [item for batch in li_batches for item in batch]
    else:
        query = f'(site:linkedin.com/posts OR site:linkedin.com/feed/update OR site:linkedin.com/pulse) "{keyword.strip()}" when:1d'
        rss_items = await _fetch_google_news_rss(
            query, limit=limit, user_agent=user_agent, http_client=http_client, allow_cache=False
        )
        if not rss_items:
            rss_items = await _fetch_google_news_rss(
                f"(site:linkedin.com/posts OR site:linkedin.com/feed/update OR site:linkedin.com/pulse) {keyword.strip()} when:1d",
                limit=limit,
                user_agent=user_agent,
                http_client=http_client,
                allow_cache=False,
            )

    posts: list[RawPost] = []
    seen_urls: set[str] = set()
    for item in rss_items:
        posted_at = _parse_rss_pubdate(item["pub_date"])
        if not _is_within_last_hours(posted_at, max_age_hours):
            continue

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
        if not text or link in seen_urls or is_profile_or_non_post(link, text):
            continue
        if owns and not _matches_live_keyword(text, keyword):
            continue
        if owns and not _matches_live_keyword(text, keyword):
            continue

        seen_urls.add(link)
        posts.append(
            RawPost(
                platform=Platform.LINKEDIN,
                url=link,
                author_name=author_name,
                author_handle=None,
                text=text[:3000],
                posted_at=posted_at,
                metadata={"source": "google_news_rss", "site": "linkedin.com", "window": "24h"},
            )
        )
        if len(posts) >= limit:
            break
    posts.sort(key=lambda p: p.posted_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return posts
