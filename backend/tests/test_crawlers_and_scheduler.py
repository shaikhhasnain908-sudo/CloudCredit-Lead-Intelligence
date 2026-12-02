"""Tests for Reddit/LinkedIn/Quora crawlers, missing-creds handling, and APScheduler locking/rescheduling."""

from datetime import datetime, timezone
import os
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.crawlers.base import CrawlerCredentialsMissingError
from app.crawlers.linkedin import LinkedInCrawler
from app.crawlers.quora import QuoraCrawler
from app.crawlers.reddit import TARGET_SUBREDDITS, RedditCrawler
from app.db.session import get_session_factory
from app.models.crawler_run import CrawlerRun
from app.models.crawler_settings import CrawlerSettings
from app.models.enums import CrawlerRunStatus, Platform
from app.services.scheduler import get_crawler_scheduler


def _admin_headers(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/auth/login",
        json={"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _test_settings(**overrides: object) -> Settings:
    base = dict(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
        DEMO_MODE=False,
        CRAWLER_RATE_LIMIT_DELAY_SECONDS=0.0,
        CRAWLER_MAX_RETRIES=2,
    )
    base.update(overrides)
    return Settings(**base)


async def test_reddit_crawler_searches_all_and_target_subreddits_plus_comments() -> None:
    searched_subreddits: list[str] = []

    class FakeComments(list):
        def replace_more(self, limit: int = 0) -> None:
            return None

    class FakeSubreddit:
        def __init__(self, name: str) -> None:
            self.name = name

        def search(self, keyword: str, sort: str = "new", time_filter: str = "month", limit: int = 10):
            searched_subreddits.append(self.name)
            if self.name == "startups":
                comment = SimpleNamespace(
                    body="We also need AWS credits urgently for our seed startup!",
                    permalink="/r/startups/comments/abc/need_credits/c1/",
                    author="comment_dev",
                    created_utc=1733000100,
                )
                return [
                    SimpleNamespace(
                        title="Looking for AWS Activate startup credits",
                        selftext="Running out of credits on AWS for GPU training.",
                        permalink="/r/startups/comments/abc/need_credits/",
                        author="founder_op",
                        created_utc=1733000000,
                        subreddit="startups",
                        comments=FakeComments([comment]),
                    )
                ]
            return []

    class FakePrawClient:
        def subreddit(self, name: str) -> FakeSubreddit:
            return FakeSubreddit(name)

    crawler = RedditCrawler(
        settings=_test_settings(REDDIT_CLIENT_ID="id", REDDIT_CLIENT_SECRET="sec"),
        reddit_client=FakePrawClient(),
        rate_limit_delay=0.0,
    )
    posts = await crawler.search("AWS credits", limit=20)

    assert "all" in searched_subreddits
    for sub in TARGET_SUBREDDITS:
        assert sub in searched_subreddits
    assert len(posts) == 2
    assert any(p.metadata.get("kind") == "submission" for p in posts)
    assert any(p.metadata.get("kind") == "comment" for p in posts)


async def test_linkedin_and_quora_crawlers_serpapi_and_backoff() -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, text="rate limited")
        return httpx.Response(
            200,
            json={
                "organic_results": [
                    {
                        "link": "https://www.linkedin.com/posts/jane-doe_aws-credits-activity-123",
                        "title": "Jane Doe on LinkedIn: Need AWS Activate credits",
                        "snippet": "Looking for AWS startup credits for our seed team.",
                        "date": "2 days ago",
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        li = LinkedInCrawler(
            settings=_test_settings(SERP_API_KEY="serp-test-key"),
            http_client=http_client,
            rate_limit_delay=0.0,
            backoff_base_seconds=0.0,
        )
        results = await li.search("AWS credits", limit=5)

    assert calls["count"] == 2  # retried once after 429
    assert len(results) == 1
    assert results[0].platform == Platform.LINKEDIN
    assert results[0].author_name == "Jane Doe"

    # Missing SERP_API_KEY raises clean CrawlerCredentialsMissingError
    quora_missing = QuoraCrawler(settings=_test_settings(SERP_API_KEY=None))
    with pytest.raises(CrawlerCredentialsMissingError):
        await quora_missing.search("GCP credits")


def test_crawler_run_missing_credentials_graceful_skip_and_isolation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _admin_headers(client)

    # Switch to live crawlers with missing credentials for Reddit/LinkedIn, and verify Quora still runs or skips cleanly without crashing
    from app.core.config import get_settings

    real_settings = get_settings()
    live_no_creds = real_settings.model_copy(
        update={
            "DEMO_MODE": False,
            "REDDIT_CLIENT_ID": None,
            "REDDIT_CLIENT_SECRET": None,
            "SERP_API_KEY": None,
        }
    )
    monkeypatch.setattr("app.services.scheduler.get_settings", lambda: live_no_creds)

    res = client.post("/crawler/run", headers=headers, json={})
    assert res.status_code == 200
    runs = res.json()
    assert len(runs) == 3
    assert all(r["status"] == CrawlerRunStatus.SKIPPED.value for r in runs)
    assert all("not configured" in (r["error_message"] or "").lower() for r in runs)


def test_scheduler_reschedules_immediately_on_settings_update_and_lock(client: TestClient) -> None:
    headers = _admin_headers(client)

    update_res = client.put(
        "/settings/crawler",
        headers=headers,
        json={
            "frequency": "0 */4 * * *",
            "enabled_platforms": {"LINKEDIN": True, "QUORA": False, "REDDIT": True},
            "max_posts_per_run": 15,
        },
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["frequency"] == "0 */4 * * *"
    assert updated["max_posts_per_run"] == 15
    assert updated["enabled_platforms"]["QUORA"] is False
    assert updated["next_run_at"] is not None

    scheduler = get_crawler_scheduler()
    job = scheduler.scheduler.get_job(scheduler.JOB_ID)
    assert job is not None
    assert "cron" in str(job.trigger).lower()

    # Invalid cron returns 422
    bad_res = client.put(
        "/settings/crawler",
        headers=headers,
        json={"frequency": "not-a-valid-cron"},
    )
    assert bad_res.status_code == 422

    # Manual run respects enabled_platforms (only LINKEDIN and REDDIT) and max_posts_per_run
    run_res = client.post("/crawler/run", headers=headers, json={})
    assert run_res.status_code == 200
    runs = run_res.json()
    assert {r["platform"] for r in runs} == {"LINKEDIN", "REDDIT"}
    assert all(r["posts_fetched"] <= 15 for r in runs)
    assert all(r["status"] == "SUCCESS" for r in runs)

    status_res = client.get("/crawler/status", headers=headers)
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "idle"
    assert status_res.json()["last_run_at"] is not None


async def test_scheduler_prevents_overlapping_runs(client: TestClient) -> None:
    headers = _admin_headers(client)
    scheduler = get_crawler_scheduler()

    await scheduler._run_lock.acquire()
    try:
        conflict_res = client.post("/crawler/run", headers=headers, json={})
        assert conflict_res.status_code == 409
        scheduled_skip = await scheduler.run_crawl(triggered_by="scheduler")
        assert scheduled_skip == []
    finally:
        scheduler._run_lock.release()
