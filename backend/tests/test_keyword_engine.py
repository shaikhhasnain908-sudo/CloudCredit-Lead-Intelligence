"""Unit and API tests for KeywordEngine seeding, CRUD, scope, and matching variations."""

import os

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import get_session_factory
from app.models.enums import Platform
from app.models.keyword import Keyword
from app.services.keyword_engine import DEFAULT_SEED_KEYWORDS, KeywordEngine


def _admin_headers(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/auth/login",
        json={
            "email": os.environ["ADMIN_EMAIL"],
            "password": os.environ["ADMIN_PASSWORD"],
        },
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_seed_default_keywords_on_first_run(client: TestClient) -> None:
    session_factory = get_session_factory()
    with session_factory() as db:
        rows = list(db.scalars(select(Keyword)).all())
        terms = {r.term for r in rows}
        for expected_term, _ in DEFAULT_SEED_KEYWORDS:
            assert expected_term in terms
        assert KeywordEngine.seed_defaults(db) == 0  # idempotent when non-empty


def test_keyword_crud_and_immediate_active_reload(client: TestClient) -> None:
    headers = _admin_headers(client)

    # Create platform-scoped keyword
    create_res = client.post(
        "/api/keywords",
        headers=headers,
        json={
            "term": "Bedrock startup credits",
            "platform_scope": ["REDDIT"],
            "cloud_tag": "AWS",
            "is_active": True,
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    kw_id = created["id"]
    assert created["platform_scope"] == ["REDDIT"]

    session_factory = get_session_factory()
    with session_factory() as db:
        reddit_active = {
            k.term for k in KeywordEngine.get_active_keywords(db, platform=Platform.REDDIT)
        }
        linkedin_active = {
            k.term for k in KeywordEngine.get_active_keywords(db, platform=Platform.LINKEDIN)
        }
        assert "Bedrock startup credits" in reddit_active
        assert "Bedrock startup credits" not in linkedin_active

    # Disable keyword -> immediately excluded from active keywords
    patch_res = client.patch(
        f"/api/keywords/{kw_id}",
        headers=headers,
        json={"is_active": False},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["is_active"] is False

    with session_factory() as db:
        reddit_active = {
            k.term for k in KeywordEngine.get_active_keywords(db, platform=Platform.REDDIT)
        }
        assert "Bedrock startup credits" not in reddit_active

    # Delete keyword
    del_res = client.delete(f"/api/keywords/{kw_id}", headers=headers)
    assert del_res.status_code == 204


def test_keyword_case_insensitive_and_variation_matching() -> None:
    engine = KeywordEngine()
    terms = ["AWS credits", "Google Cloud credits", "Microsoft for Startups credits", "GCP credits"]

    assert engine.match("We need aws-credits for EC2!", terms) == "AWS credits"
    assert engine.match("Any tips on Google Cloud credit for founders?", terms) == "Google Cloud credits"
    assert engine.match("How to get GCP startup credits?", terms) == "GCP credits"
    assert (
        engine.match("Applying to Microsoft for Startup credits soon.", terms)
        == "Microsoft for Startups credits"
    )
    assert engine.match("Looking for AWS pricing calculator tips.", terms) is None
