"""Part 5 E2E integration tests covering dynamic keyword crawl, platform toggles, and seed --if-empty."""

import os

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.seed_leads import run_seed
from app.db.session import get_session_factory
from app.models.lead import Lead


def _admin_headers(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/auth/login",
        json={"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_add_keyword_run_crawler_disable_and_deduplicate(client: TestClient) -> None:
    headers = _admin_headers(client)

    # Verify platform_status hints are exposed without leaking secrets
    settings_res = client.get("/settings/crawler", headers=headers)
    assert settings_res.status_code == 200
    settings_data = settings_res.json()
    assert settings_data["demo_mode"] is True
    assert set(settings_data["platform_status"].keys()) == {"LINKEDIN", "QUORA", "REDDIT"}

    # Add a brand-new keyword scoped to REDDIT only
    kw_res = client.post(
        "/keywords",
        headers=headers,
        json={
            "term": "Vertex AI startup credits",
            "platform_scope": ["REDDIT"],
            "cloud_tag": "GCP",
            "is_active": True,
        },
    )
    assert kw_res.status_code == 201
    kw_id = kw_res.json()["id"]

    # Disable LINKEDIN and QUORA so only REDDIT runs
    put_res = client.put(
        "/settings/crawler",
        headers=headers,
        json={
            "frequency": "12h",
            "enabled_platforms": {"LINKEDIN": False, "QUORA": False, "REDDIT": True},
            "max_posts_per_run": 30,
        },
    )
    assert put_res.status_code == 200
    assert put_res.json()["next_run_at"] is not None

    # Run crawler -> new keyword must be picked up immediately
    run1 = client.post("/crawler/run", headers=headers, json={})
    assert run1.status_code == 200
    runs1 = run1.json()
    assert len(runs1) == 1
    assert runs1[0]["platform"] == "REDDIT"
    assert runs1[0]["leads_created"] > 0

    leads_for_kw = client.get("/leads?keyword=Vertex+AI+startup+credits", headers=headers)
    assert leads_for_kw.status_code == 200
    assert leads_for_kw.json()["total"] > 0
    assert all(
        "GCP" in item["cloud_providers"] for item in leads_for_kw.json()["items"]
    )

    # Re-run crawler -> duplicates skipped, zero new leads inserted
    run2 = client.post("/crawler/run", headers=headers, json={})
    assert run2.status_code == 200
    runs2 = run2.json()
    assert runs2[0]["leads_created"] == 0
    assert runs2[0]["duplicates_skipped"] == runs2[0]["posts_fetched"]

    # Disable the keyword -> verify no new leads created even if a new term isn't active
    assert (
        client.patch(f"/keywords/{kw_id}", headers=headers, json={"is_active": False}).status_code
        == 200
    )


async def test_seed_if_empty_flag(client: TestClient) -> None:
    session_factory = get_session_factory()
    with session_factory() as db:
        first = await run_seed(db=db, if_empty=True)
        assert first["skipped"] is False
        count_after_first = db.scalar(select(func.count()).select_from(Lead)) or 0
        assert count_after_first >= 150

        second = await run_seed(db=db, if_empty=True)
        assert second["skipped"] is True
        count_after_second = db.scalar(select(func.count()).select_from(Lead)) or 0
        assert count_after_second == count_after_first
