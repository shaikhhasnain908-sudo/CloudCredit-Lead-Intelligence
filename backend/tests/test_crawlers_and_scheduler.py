"""Tests for Reddit/LinkedIn/Quora crawlers, missing-creds handling, and APScheduler locking/rescheduling."""

from datetime import datetime, timedelta, timezone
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


async def test_reddit_crawler_searches_all_and_target_subreddits_posts_only_24h() -> None:
    searched_subreddits: list[str] = []
    recorded_params: list[tuple[str, str, str]] = []
    now = datetime.now(timezone.utc)
    ts_23h = int((now - timedelta(hours=23)).timestamp())
    ts_25h = int((now - timedelta(hours=25)).timestamp())

    class FakeComments(list):
        def replace_more(self, limit: int = 0) -> None:
            return None

    class FakeSubreddit:
        def __init__(self, name: str) -> None:
            self.name = name

        def search(self, keyword: str, sort: str = "new", time_filter: str = "day", limit: int = 200):
            searched_subreddits.append(self.name)
            recorded_params.append((self.name, sort, time_filter))
            if self.name == "startups":
                comment = SimpleNamespace(
                    body="We also need AWS credits urgently for our seed startup!",
                    permalink="/r/startups/comments/abc/need_credits/c1/",
                    author="comment_dev",
                    created_utc=ts_23h,
                )
                return [
                    SimpleNamespace(
                        title="Looking for AWS Activate startup credits",
                        selftext="Running out of credits on AWS for GPU training.",
                        permalink="/r/startups/comments/abc/need_credits/",
                        author="founder_op",
                        created_utc=ts_23h,
                        subreddit="startups",
                        comments=FakeComments([comment]),
                    ),
                    SimpleNamespace(
                        title="Old 25h AWS startup credits post",
                        selftext="Should be excluded by strict 24h cutoff.",
                        permalink="/r/startups/comments/old25/old_post/",
                        author="old_op",
                        created_utc=ts_25h,
                        subreddit="startups",
                        comments=FakeComments([]),
                    ),
                    SimpleNamespace(
                        title="Undated AWS credits post",
                        selftext="Missing created_utc should be dropped.",
                        permalink="/r/startups/comments/nodate/no_date/",
                        author="nodate_op",
                        created_utc=None,
                        subreddit="startups",
                        comments=FakeComments([]),
                    ),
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
    posts = await crawler.search("AWS credits", limit=200)

    assert "all" in searched_subreddits
    for sub in TARGET_SUBREDDITS:
        assert sub in searched_subreddits
    assert all(sort == "new" and tf == "day" for _, sort, tf in recorded_params)
    assert len(posts) == 1
    assert posts[0].metadata.get("kind") == "submission"
    assert all(p.metadata.get("kind") != "comment" for p in posts)
    assert "old25" not in posts[0].url and "nodate" not in posts[0].url


async def test_linkedin_and_quora_crawlers_serpapi_and_backoff() -> None:
    calls = {"count": 0}
    seen_tbs: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        seen_tbs.append(request.url.params.get("tbs"))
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
                        "date": "2 hours ago",
                    },
                    {
                        "link": "https://www.linkedin.com/in/jane-doe-profile",
                        "title": "Jane Doe - Software Engineer - LinkedIn",
                        "snippet": "Profile page should never pass posts-only check.",
                        "date": "2 hours ago",
                    },
                    {
                        "link": "https://www.linkedin.com/posts/old-founder_aws-credits-456",
                        "title": "Old Founder on LinkedIn: Need AWS credits",
                        "snippet": "Older than 24h window.",
                        "date": "25 hours ago",
                    },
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
    assert all(t == "qdr:d" for t in seen_tbs)
    assert len(results) == 1
    assert results[0].platform == Platform.LINKEDIN
    assert results[0].author_name == "Jane Doe"
    assert "/posts/" in results[0].url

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
