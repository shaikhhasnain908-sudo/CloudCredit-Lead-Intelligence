"""Lead deduplication utilities using normalized source URLs and SHA-256 content hashes."""

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.lead import Lead

_TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "ref",
        "ref_src",
    }
)


def normalize_source_url(url: str) -> str:
    """Normalize a source URL by stripping fragments, tracking params, and trailing slashes."""
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/") or "/"
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_QUERY_PARAMS
    ]
    query_str = urlencode(filtered_query)
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", query_str, ""))


def compute_content_hash(platform: str, post_text: str) -> str:
    """Compute deterministic SHA-256 hash over platform + normalized post text."""
    normalized_text = re.sub(r"\s+", " ", post_text.strip().lower())
    payload = f"{platform.strip().upper()}::{normalized_text}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class LeadDeduplicator:
    """Checks for duplicate leads across both database state and an in-flight batch."""

    def prepare_keys(self, platform: str, source_url: str, post_text: str) -> tuple[str, str]:
        return normalize_source_url(source_url), compute_content_hash(platform, post_text)

    def is_duplicate(
        self,
        db: Session,
        *,
        source_url: str,
        content_hash: str,
        seen_urls: set[str] | None = None,
        seen_hashes: set[str] | None = None,
    ) -> bool:
        """Return True if either source_url or content_hash already exists in batch or DB."""
        norm_url = normalize_source_url(source_url)
        if seen_urls is not None and norm_url in seen_urls:
            return True
        if seen_hashes is not None and content_hash in seen_hashes:
            return True

        existing_id = db.scalar(
            select(Lead.id)
            .where(or_(Lead.source_url == norm_url, Lead.content_hash == content_hash))
            .limit(1)
        )
        return existing_id is not None
