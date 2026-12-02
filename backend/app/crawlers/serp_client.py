"""Shared SerpAPI search helper used by public-web crawlers (LinkedIn and Quora)."""

from datetime import datetime, timedelta, timezone
import re
from typing import Any

import httpx

from app.crawlers.base import BaseCrawler, CrawlerCredentialsMissingError

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


def parse_relative_or_iso_date(raw_date: str | None) -> datetime | None:
    """Best-effort parser for SERP organic date strings (e.g. '3 days ago', 'Nov 12, 2026')."""
    if not raw_date:
        return None
    cleaned = raw_date.strip()
    now = datetime.now(timezone.utc)

    rel_match = re.match(r"^(\d+)\s+(minute|hour|day|week|month)s?\s+ago$", cleaned, re.IGNORECASE)
    if rel_match:
        qty = int(rel_match.group(1))
        unit = rel_match.group(2).lower()
        days_map = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30}
        if unit == "minute":
            return now - timedelta(minutes=qty)
        if unit == "hour":
            return now - timedelta(hours=qty)
        return now - timedelta(days=qty * days_map[unit])

    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


async def fetch_serpapi_results(
    crawler: BaseCrawler,
    *,
    api_key: str | None,
    query: str,
    num_results: int = 10,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Execute a rate-limited, backoff-protected SerpAPI organic search query."""
    if not api_key or not api_key.strip():
        raise CrawlerCredentialsMissingError(
            f"SERP_API_KEY is not configured for {crawler.platform.value} public search."
        )

    params = {
        "engine": "google",
        "q": query,
        "num": max(1, min(num_results, 20)),
        "api_key": api_key.strip(),
    }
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
