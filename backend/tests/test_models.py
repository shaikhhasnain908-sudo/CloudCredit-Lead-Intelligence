"""Database schema, constraints, and index verification tests."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.db.session import get_engine, get_session_factory
from app.models.enums import CloudProvider, LeadScore, Platform
from app.models.lead import Lead
from app.services.dedupe import compute_content_hash


def test_leads_table_indexes_and_constraints(client: TestClient) -> None:
    engine = get_engine()
    inspector = inspect(engine)
    index_names = {idx["name"] for idx in inspector.get_indexes("leads")}

    expected_indexes = {
        "ix_leads_platform",
        "ix_leads_score",
        "ix_leads_cloud_provider",
        "ix_leads_date_found",
        "ix_leads_keyword_matched",
        "ix_leads_status",
    }
    assert expected_indexes.issubset(index_names)

    session_factory = get_session_factory()
    with session_factory() as db:
        post_text = "Looking for AWS Activate startup credits for our seed-stage AI SaaS."
        lead = Lead(
            platform=Platform.REDDIT.value,
            source_url="https://reddit.com/r/startups/comments/abc123",
            content_hash=compute_content_hash(Platform.REDDIT.value, post_text),
            author_name="Founder One",
            author_handle="u/founderone",
            company="Acme AI",
            post_text=post_text,
            cloud_provider="AWS,GCP",
            cloud_providers=[CloudProvider.AWS.value, CloudProvider.GCP.value],
            score=LeadScore.HOT.value,
            confidence=92,
            keyword_matched="AWS Activate",
        )
        db.add(lead)
        db.commit()
        db.refresh(lead)
        assert lead.id is not None
        assert lead.cloud_providers == ["AWS", "GCP"]

        # Duplicate source_url must be rejected by UNIQUE constraint
        duplicate_url = Lead(
            platform=Platform.REDDIT.value,
            source_url="https://reddit.com/r/startups/comments/abc123",
            content_hash=compute_content_hash(Platform.REDDIT.value, post_text + " variant"),
            post_text=post_text + " variant",
            cloud_provider="AWS",
            cloud_providers=["AWS"],
            score=LeadScore.WARM.value,
            confidence=75,
        )
        db.add(duplicate_url)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Duplicate content_hash must be rejected by UNIQUE constraint
        duplicate_hash = Lead(
            platform=Platform.REDDIT.value,
            source_url="https://reddit.com/r/startups/comments/xyz999",
            content_hash=compute_content_hash(Platform.REDDIT.value, post_text),
            post_text=post_text,
            cloud_provider="AWS",
            cloud_providers=["AWS"],
            score=LeadScore.WARM.value,
            confidence=75,
        )
        db.add(duplicate_hash)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
