"""Shared SerpAPI search helper used by public-web crawlers (LinkedIn and Quora)."""

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
import re
from typing import Any

import httpx

from app.crawlers.base import BaseCrawler, CrawlerCredentialsMissingError

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


def parse_relative_or_iso_date(raw_date: str | None) -> datetime | None:
    """Best-effort parser for SERP organic date strings (e.g. '3 hours ago', 'Nov 12, 2026')."""
    if not raw_date:
        return None
    cleaned = raw_date.strip()
    now = datetime.now(timezone.utc)
    lowered = cleaned.lower()

    if lowered in {"just now", "moments ago", "today"}:
        return now
    if lowered == "yesterday":
        return now - timedelta(days=1)

    rel_match = re.match(
        r"^(\d+)\s*(?:second|sec|s|minute|min|m|hour|hr|h|day|d|week|wk|w|month|mo|year|yr)s?\s+ago\b",
        cleaned,
        re.IGNORECASE,
    )
    if rel_match:
        qty = int(rel_match.group(1))
        unit_token = rel_match.group(0).lower()
        if any(k in unit_token for k in ("second", "sec")):
            return now - timedelta(seconds=qty)
        if any(k in unit_token for k in ("minute", "min")) or re.match(r"^\d+\s*m\s+ago", unit_token):
            return now - timedelta(minutes=qty)
        if any(k in unit_token for k in ("hour", "hr")) or re.match(r"^\d+\s*h\s+ago", unit_token):
            return now - timedelta(hours=qty)
        if "day" in unit_token or re.match(r"^\d+\s*d\s+ago", unit_token):
            return now - timedelta(days=qty)
        if "week" in unit_token or "wk" in unit_token or re.match(r"^\d+\s*w\s+ago", unit_token):
            return now - timedelta(days=qty * 7)
        if "month" in unit_token or "mo" in unit_token:
            return now - timedelta(days=qty * 30)
        if "year" in unit_token or "yr" in unit_token:
            return now - timedelta(days=qty * 365)

    try:
        iso_dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return iso_dt if iso_dt.tzinfo is not None else iso_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass

    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


_LINKEDIN_ACTIVITY_RE = re.compile(r"(?:activity|ugcPost)[-:](\d{18,20})")


def extract_linkedin_activity_timestamp(url: str | None) -> datetime | None:
    """Decode LinkedIn post creation UTC timestamp from 64-bit Snowflake activity/ugcPost ID."""
    if not url:
        return None
    match = _LINKEDIN_ACTIVITY_RE.search(url)
    if not match:
        return None
    try:
        snowflake_id = int(match.group(1))
        ts_seconds = (snowflake_id >> 22) / 1000.0
        dt = datetime.fromtimestamp(ts_seconds, tz=timezone.utc)
        now = datetime.now(timezone.utc)
        if datetime(2020, 1, 1, tzinfo=timezone.utc) <= dt <= now + timedelta(minutes=15):
            return dt
    except (ValueError, OSError, OverflowError):
        return None
    return None


def extract_serp_item_date(item: dict[str, Any]) -> datetime | None:
    """Parse SERP item date from `date`, snippet prefix, or LinkedIn Snowflake post URL ID."""
    parsed = parse_relative_or_iso_date(str(item.get("date") or ""))
    if parsed is not None:
        return parsed
    snippet = str(item.get("snippet") or "").strip()
    prefix = re.match(r"^(\d+\s+(?:second|sec|minute|min|hour|hr|day|week)s?\s+ago|just now|yesterday)\b", snippet, re.IGNORECASE)
    if prefix:
        parsed_snip = parse_relative_or_iso_date(prefix.group(1))
        if parsed_snip is not None:
            return parsed_snip
    return extract_linkedin_activity_timestamp(str(item.get("link") or ""))


_PUBLISHED_META_RE = re.compile(
    r'<meta[^>]+(?:property|name|itemprop)=["\'](?:article:published_time|og:updated_time|pubdate|publish-date|date|datePublished)["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_TIME_TAG_RE = re.compile(r'<time[^>]+datetime=["\']([^"\']+)["\']', re.IGNORECASE)
_JSONLD_DATE_RE = re.compile(r'"datePublished"\s*:\s*"([^"]+)"', re.IGNORECASE)


async def fetch_page_published_at(
    url: str,
    *,
    user_agent: str = "CloudCreditLeadIntelligence/0.1",
    http_client: httpx.AsyncClient | None = None,
) -> datetime | None:
    """Attempt best-effort lookup of published timestamp from target HTML meta/time/JSON-LD; never guess."""
    if not url or not url.startswith(("http://", "https://")):
        return None
    headers = {"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml"}
    try:
        if http_client is not None:
            resp = await http_client.get(url, headers=headers)
        else:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                resp = await client.get(url, headers=headers)
        if resp.status_code >= 400 or not resp.text:
            return None
        html_snippet = resp.text[:120000]
    except Exception:
        return None

    for rx in (_PUBLISHED_META_RE, _TIME_TAG_RE, _JSONLD_DATE_RE):
        match = rx.search(html_snippet)
        if match:
            parsed = parse_relative_or_iso_date(match.group(1))
            if parsed is not None:
                return parsed
    return None


def serp_tbs_for_window(window_hours: float) -> str:
    """Map the configured LEAD_WINDOW_HOURS to Google's `tbs` recency filter."""
    if window_hours <= 24:
        return "qdr:d"
    if window_hours <= 168:
        return "qdr:w"
    return "qdr:m"


def build_serp_query(site_expr: str, keyword: str) -> str:
    """Build a Google site-scoped query supporting both plain terms and grouped boolean OR expressions."""
    stripped = keyword.strip()
    kw_expr = stripped if stripped.startswith("(") or " OR " in stripped else f'"{stripped}"'
    return f"{site_expr} {kw_expr}".strip()


def should_advance_serp_page(
    organic: Sequence[dict[str, Any]],
    *,
    page_had_recent: bool,
    page_size: int,
) -> bool:
    """Return True when SerpAPI returned enough recent results to warrant fetching the next page."""
    if not organic or not page_had_recent:
        return False
    # Google often caps num=20 to 10 results/page; advance when >=8 items came back so page 2 is never skipped,
    # while still stopping immediately on small (<8) single-page result sets to conserve quota.
    return len(organic) >= min(8, page_size)


def _is_serpapi_empty_results_error(err_msg: str) -> bool:
    lowered = err_msg.lower()
    return (
        "hasn't returned any results" in lowered
        or "has not returned any results" in lowered
        or "did not match any documents" in lowered
        or "no results found" in lowered
    )


async def fetch_serpapi_results(
    crawler: BaseCrawler,
    *,
    api_key: str | None,
    query: str,
    num_results: int = 10,
    start: int = 0,
    tbs: str | None = "qdr:d",
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Execute a rate-limited, backoff-protected SerpAPI organic search query."""
    if not api_key or not api_key.strip():
        raise CrawlerCredentialsMissingError(
            f"SERP_API_KEY is not configured for {crawler.platform.value} public search."
        )

    params: dict[str, Any] = {
        "engine": "google",
        "q": query,
        "num": max(1, min(num_results, 20)),
        "api_key": api_key.strip(),
    }
    if start > 0:
        params["start"] = start
    if tbs and tbs.strip():
        params["tbs"] = tbs.strip()
    headers = {"User-Agent": crawler.user_agent}

    async def _do_request() -> list[dict[str, Any]]:
        if http_client is not None:
            response = await http_client.get(SERPAPI_ENDPOINT, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()
        else:
            async with httpx.AsyncClient(timeout=35.0) as client:
                response = await client.get(SERPAPI_ENDPOINT, params=params, headers=headers)
                response.raise_for_status()
                payload = response.json()
        if isinstance(payload, dict) and payload.get("error"):
            err_msg = str(payload["error"])
            if _is_serpapi_empty_results_error(err_msg):
                return []
            raise RuntimeError(f"SerpAPI error: {err_msg}")
        return list(payload.get("organic_results") or [])

    return await crawler._execute_with_backoff(f"serpapi_search:{query[:60]}:{start}", _do_request)
