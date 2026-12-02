"""Unit tests for URL normalization, content hashing, and LeadDeduplicator."""

from fastapi.testclient import TestClient

from app.db.session import get_session_factory
from app.models.enums import CloudProvider, LeadScore, Platform
from app.models.lead import Lead
from app.services.dedupe import LeadDeduplicator, compute_content_hash, normalize_source_url


def test_url_normalization_and_content_hash() -> None:
    url_a = "https://WWW.Reddit.com/r/startups/comments/123/?utm_source=share&utm_medium=web#top"
    url_b = "https://www.reddit.com/r/startups/comments/123"
    assert normalize_source_url(url_a) == normalize_source_url(url_b)

    h1 = compute_content_hash("REDDIT", "  Need   AWS credits ASAP! \n")
    h2 = compute_content_hash("reddit", "need aws credits asap!")
    assert h1 == h2


def test_deduplicator_detects_batch_and_db_duplicates(client: TestClient) -> None:
    deduper = LeadDeduplicator()
    seen_urls: set[str] = set()
    seen_hashes: set[str] = set()
    session_factory = get_session_factory()

    with session_factory() as db:
        text = "Looking for AWS Activate startup credits for our ML pipeline."
        url = "https://www.linkedin.com/posts/founder-aws-credits-1"
        norm_url, c_hash = deduper.prepare_keys(Platform.LINKEDIN.value, url, text)

        assert (
            deduper.is_duplicate(
                db,
                source_url=norm_url,
                content_hash=c_hash,
                seen_urls=seen_urls,
                seen_hashes=seen_hashes,
            )
            is False
        )

        # In-batch duplicate via tracking URL
        seen_urls.add(norm_url)
        seen_hashes.add(c_hash)
        assert (
            deduper.is_duplicate(
                db,
                source_url=f"{url}/?utm_source=feed",
                content_hash="different_hash",
                seen_urls=seen_urls,
                seen_hashes=seen_hashes,
            )
            is True
        )

        # Persist lead, then verify DB-level duplicate detection on fresh seen sets
        db.add(
            Lead(
                platform=Platform.LINKEDIN.value,
                source_url=norm_url,
                content_hash=c_hash,
                post_text=text,
                cloud_provider="AWS",
                cloud_providers=[CloudProvider.AWS.value],
                score=LeadScore.WARM.value,
                confidence=80,
            )
        )
        db.commit()

        assert (
            deduper.is_duplicate(
                db,
                source_url="https://www.linkedin.com/posts/repost-different-url",
                content_hash=c_hash,
            )
            is True
        )
