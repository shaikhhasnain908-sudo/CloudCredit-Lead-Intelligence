"""Shared SerpAPI search helper used by public-web crawlers (LinkedIn and Quora)."""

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


def extract_serp_item_date(item: dict[str, Any]) -> datetime | None:
    """Parse SERP item date from `date` metadata or snippet prefix (e.g. '4 hours ago — ...')."""
    parsed = parse_relative_or_iso_date(str(item.get("date") or ""))
    if parsed is not None:
        return parsed
    snippet = str(item.get("snippet") or "").strip()
    prefix = re.match(r"^(\d+\s+(?:second|sec|minute|min|hour|hr|day|week)s?\s+ago|just now|yesterday)\b", snippet, re.IGNORECASE)
    if prefix:
        return parse_relative_or_iso_date(prefix.group(1))
    return None


async def fetch_serpapi_results(
    crawler: BaseCrawler,
    *,
    api_key: str | None,
    query: str,
    num_results: int = 10,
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
    if tbs and tbs.strip():
        params["tbs"] = tbs.strip()
    headers = {"User-Agent": crawler.user_agent}

    async def _do_request() -> list[dict[str, Any]]:
        if http_client is not None:
            response = await http_client.get(SERPAPI_ENDPOINT, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()
        else:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.get(SERPAPI_ENDPOINT, params=params, headers=headers)
                response.raise_for_status()
                payload = response.json()
        return list(payload.get("organic_results") or [])

    return await crawler._execute_with_backoff(f"serpapi_search:{query[:60]}", _do_request)
