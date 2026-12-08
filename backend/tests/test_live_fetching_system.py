"""Tests for zero-key live public fetching, heuristic extraction, fetch_mode toggle, and SSE stream."""

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from fastapi.testclient import TestClient
import httpx

from app.core.config import Settings
from app.crawlers import get_crawler
from app.crawlers.live_public import (
    fetch_linkedin_public_posts,
    fetch_quora_public_posts,
    fetch_reddit_public_posts,
)
from app.models.enums import LLMProvider, Platform
from app.services.ai_extractor import AILeadExtractor
from app.services.intent_filter import IntentFilter
from app.services.keyword_engine import DEFAULT_SEED_KEYWORDS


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


def test_prd_seed_keywords_include_all_seven_objectives() -> None:
    terms_lower = {term.lower() for term, _ in DEFAULT_SEED_KEYWORDS}
    required_prd_objectives = [
        "aws credits",
        "aws startup credits",
        "aws activate program",
        "free cloud credits",
        "google cloud credits",
        "microsoft azure credits",
        "cloud infrastructure support",
    ]
    for obj in required_prd_objectives:
        assert obj in terms_lower, f"Missing PRD search objective: {obj}"


async def test_live_reddit_arctic_shift_and_pullpush_fetchers() -> None:
    now = datetime.now(timezone.utc)
    recent_ts = int((now - timedelta(hours=2)).timestamp())
    stale_ts = int((now - timedelta(days=8)).timestamp())

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "arctic-shift.photon-reddit.com/api/posts/search" in url:
            if request.url.params.get("subreddit") == "startups":
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "id": "abc123",
                                "subreddit": "startups",
                                "author": "founder_r",
                                "title": "Need AWS Activate program credits for our AI SaaS",
                                "selftext": "We are burning $4k/mo on EC2 GPUs and looking for AWS startup credits.",
                                "permalink": "/r/startups/comments/abc123/aws_activate/",
                                "created_utc": recent_ts,
                            },
                            {
                                "id": "old888",
                                "subreddit": "startups",
                                "author": "old_user",
                                "title": "Old 8-day AWS startup credits question",
                                "selftext": "Should be rejected by strict 24h filter.",
                                "permalink": "/r/startups/comments/old888/old_post/",
                                "created_utc": stale_ts,
                            },
                        ]
                    },
                )
            return httpx.Response(200, json={"data": []})

        if "api.pullpush.io/reddit/search/submission" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "xyz999",
                            "subreddit": "aws",
                            "author": "devops_builder",
                            "title": "How to get Google Cloud credits or AWS credits bootstrapped?",
                            "selftext": "Running out of credits next week.",
                            "permalink": "/r/aws/comments/xyz999/gcp_aws_credits/",
                            "created_utc": recent_ts,
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"data": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        posts = await fetch_reddit_public_posts("AWS credits", limit=10, http_client=client)

    assert len(posts) == 2
    assert all(p.platform == Platform.REDDIT for p in posts)
    assert posts[0].author_handle == "u/founder_r"
    assert "arctic_shift" == posts[0].metadata["source"]
    assert "pullpush" == posts[1].metadata["source"]
    assert all("old888" not in p.url for p in posts)


async def test_live_quora_and_linkedin_google_news_rss_and_spam_filter() -> None:
    now = datetime.now(timezone.utc)
    recent_pub = format_datetime(now - timedelta(hours=3))
    stale_pub = format_datetime(now - timedelta(days=14))

    quora_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>How can our startup apply for AWS Activate program credits? - Quora</title>
        <link>https://news.google.com/rss/articles/quora-legit-1</link>
        <pubDate>{recent_pub}</pubDate>
        <description>Looking for AWS credits for early-stage SaaS founders - Quora</description>
        <source url="https://www.quora.com">Quora</source>
      </item>
      <item>
        <title>Buy AWS Account – Get Instant Access to Cloud Computing - Quora</title>
        <link>https://news.google.com/rss/articles/quora-spam-2</link>
        <pubDate>{recent_pub}</pubDate>
        <description>Buy AWS Account cheap - Quora</description>
        <source url="https://www.quora.com">Quora</source>
      </item>
      <item>
        <title>Stale 14-day Quora AWS credits thread - Quora</title>
        <link>https://news.google.com/rss/articles/quora-stale-3</link>
        <pubDate>{stale_pub}</pubDate>
        <description>Looking for AWS credits two weeks ago - Quora</description>
        <source url="https://www.quora.com">Quora</source>
      </item>
    </channel></rss>"""

    linkedin_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Priya Nair posted on LinkedIn: Seeking Microsoft Azure credits for AI startup</title>
        <link>https://news.google.com/rss/articles/li-legit-1</link>
        <pubDate>{recent_pub}</pubDate>
        <description>We need Microsoft Azure credits for GPU training cluster.</description>
        <source url="https://www.linkedin.com">LinkedIn</source>
      </item>
      <item>
        <title>Old LinkedIn post from 2 weeks ago</title>
        <link>https://news.google.com/rss/articles/li-stale-2</link>
        <pubDate>{stale_pub}</pubDate>
        <description>Seeking Azure credits long ago.</description>
        <source url="https://www.linkedin.com">LinkedIn</source>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        if "quora.com" in q:
            return httpx.Response(200, text=quora_rss)
        return httpx.Response(200, text=linkedin_rss)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        q_posts = await fetch_quora_public_posts("AWS credits", limit=10, http_client=client)
        li_posts = await fetch_linkedin_public_posts("Microsoft Azure credits", limit=10, http_client=client)

    assert len(q_posts) == 2
    assert q_posts[0].metadata["source"] == "google_news_rss"
    assert len(li_posts) == 1
    assert li_posts[0].author_name == "Priya Nair"
    assert isinstance(li_posts[0].posted_at, datetime)

    intent = IntentFilter()
    legit_stage1 = intent.evaluate_stage1(q_posts[0].text, ["AWS Activate program", "AWS credits"])
    spam_stage1 = intent.evaluate_stage1(q_posts[1].text, ["AWS credits"])
    assert legit_stage1.passed is True
    assert spam_stage1.passed is False
    assert spam_stage1.rejection_reason == "promotional_spam"


async def test_demo_mode_false_never_uses_mock_crawler_or_mock_llm(
    client: TestClient, monkeypatch
) -> None:
    import pytest
    from app.crawlers.mock import MockCrawler
    from app.db.seed_leads import run_seed
    from app.db.session import get_session_factory
    from app.services.ai_extractor import AIExtractionError

    live_no_llm = Settings(
        DEMO_MODE=False,
        PUBLIC_LIVE_FALLBACK=False,
        LLM_PROVIDER=LLMProvider.GEMINI,
        GEMINI_API_KEY=None,
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
    )
    monkeypatch.setattr("app.services.ai_extractor.get_settings", lambda: live_no_llm)
    monkeypatch.setattr("app.db.seed_leads.get_settings", lambda: live_no_llm)

    # get_crawler must NEVER return MockCrawler when DEMO_MODE=false, even if force_mode="demo"
    for platform in (Platform.REDDIT, Platform.LINKEDIN, Platform.QUORA):
        crawler = get_crawler(platform, settings=live_no_llm, force_mode="demo")
        assert not isinstance(crawler, MockCrawler)

    # Seeding demo leads is strictly skipped when DEMO_MODE=false
    with get_session_factory()() as db:
        seed_res = await run_seed(db=db, if_empty=False)
        assert seed_res["skipped"] is True

    # AILeadExtractor with missing key in DEMO_MODE=false raises AIExtractionError instead of using MockLLMAdapter
    extractor = AILeadExtractor()
    sample_post = (
        await get_crawler(Platform.REDDIT, settings=Settings(DEMO_MODE=True)).search(
            "AWS credits", limit=1
        )
    )[0]
    with pytest.raises(AIExtractionError, match="not configured"):
        await extractor.extract(sample_post, keyword_matched="AWS credits")


async def test_public_live_fallback_uses_heuristic_nlp_when_llm_key_missing(monkeypatch) -> None:
    from app.crawlers.base import RawPost
    from app.services.llm_provider import HeuristicLeadExtractor, MockLLMAdapter

    fallback_no_llm = Settings(
        DEMO_MODE=False,
        PUBLIC_LIVE_FALLBACK=True,
        LLM_PROVIDER=LLMProvider.GEMINI,
        GEMINI_API_KEY=None,
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
    )
    monkeypatch.setattr("app.services.ai_extractor.get_settings", lambda: fallback_no_llm)

    extractor = AILeadExtractor()
    assert isinstance(extractor.llm, HeuristicLeadExtractor)
    assert not isinstance(extractor.llm, MockLLMAdapter)

    seeker_post = RawPost(
        platform=Platform.REDDIT,
        url="https://www.reddit.com/r/startups/comments/real123/need_aws_credits/",
        author_handle="u/real_founder",
        text="Our startup needs $25k in AWS credits urgently for GPU training.",
        posted_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    res = await extractor.extract(seeker_post, keyword_matched="AWS credits")
    assert res.output.is_relevant_lead is True
    assert res.raw_llm_output["provider"] == "heuristic_nlp"
    assert res.output.name is None


def test_settings_fetch_mode_toggle_and_sse_stream_and_async_run(
    client: TestClient, monkeypatch
) -> None:
    headers = _admin_headers(client)

    # Toggle fetch_mode to "live" via API -> platform capabilities reflect zero-key public engines
    put_live = client.put(
        "/settings/crawler",
        headers=headers,
        json={"fetch_mode": "live"},
    )
    assert put_live.status_code == 200
    body = put_live.json()
    assert body["fetch_mode"] == "live"
    assert body["effective_fetch_mode"] == "live"
    assert body["demo_mode"] is False
    assert body["platform_status"]["REDDIT"]["mode"] == "live"
    assert body["platform_status"]["REDDIT"]["source_engine"] in {
        "serpapi_primary",
        "serpapi_primary+praw",
        "praw",
        "arctic_shift_pullpush",
    }
    assert body["platform_status"]["QUORA"]["mode"] == "live"
    assert body["platform_status"]["LINKEDIN"]["mode"] == "live"

    # Toggle back to "demo" -> runs cleanly with MockCrawler & emits SSE stream snapshot
    put_demo = client.put(
        "/settings/crawler",
        headers=headers,
        json={"fetch_mode": "demo"},
    )
    assert put_demo.status_code == 200
    assert put_demo.json()["effective_fetch_mode"] == "demo"
    assert put_demo.json()["demo_mode"] is True

    # Trigger async background crawl in demo mode (fast, deterministic)
    async_res = client.post(
        "/crawler/run-async",
        headers=headers,
        json={"platforms": ["REDDIT"], "mode": "demo"},
    )
    assert async_res.status_code == 202
    async_data = async_res.json()
    assert async_data["started"] is True
    assert async_data["mode"] == "demo"
    assert async_data["active_platforms"] == ["REDDIT"]

    # Wait briefly for background demo task to complete cleanly
    from app.services.scheduler import get_crawler_scheduler

    scheduler = get_crawler_scheduler()
    import time

    deadline = time.monotonic() + 5.0
    while scheduler.is_running and time.monotonic() < deadline:
        time.sleep(0.05)

    # Probe SSE stream endpoint with once=true
    stream_res = client.get("/crawler/stream?once=true", headers=headers)
    assert stream_res.status_code == 200
    assert "text/event-stream" in stream_res.headers["content-type"]
    assert "event: snapshot" in stream_res.text
    data_line = [line for line in stream_res.text.splitlines() if line.startswith("data: ")][0]
    snapshot_json = json.loads(data_line.removeprefix("data: "))
    assert "recent_events" in snapshot_json
    assert any(ev.get("event") == "run_completed" for ev in snapshot_json["recent_events"])

    # Restore auto mode for subsequent tests
    restore = client.put("/settings/crawler", headers=headers, json={"fetch_mode": "auto"})
    assert restore.status_code == 200


def test_connectors_health_endpoint(client: TestClient) -> None:
    headers = _admin_headers(client)
    res = client.get("/settings/connectors-health", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["overall_status"] == "ready"
    names = {c["name"] for c in body["connectors"]}
    assert "Database Storage" in names
    assert "Admin Auth & JWT" in names
    assert any(n.startswith("AI Extractor") for n in names)
    assert "Reddit Crawler" in names
    assert "Quora Crawler" in names
    assert "LinkedIn Crawler" in names
    assert "Background Scheduler" in names


def test_scorer_detects_dollar_ask_and_startup_context() -> None:
    from app.services.scorer import LeadScorer
    from app.models.enums import LeadScore

    scorer = LeadScorer()
    now = datetime.now(timezone.utc)
    # Real-time question with specific dollar ask and startup context at 50d stays WARM
    warm_dollar = scorer.score_post(
        "How can I get 100,000$ credit on Amazon AWS for my startup?",
        posted_at=now - timedelta(days=50),
        reference_time=now,
    )
    assert warm_dollar.score in {LeadScore.WARM, LeadScore.HOT}


async def test_serpapi_passes_24h_tbs_qdr_d_and_parses_hourly_timestamps() -> None:
    from app.crawlers.linkedin import LinkedInCrawler
    from app.crawlers.quora import QuoraCrawler
    from app.crawlers.serp_client import extract_serp_item_date

    captured_params: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_params.append(dict(request.url.params))
        q = request.url.params.get("q", "")
        if "quora.com" in q:
            return httpx.Response(
                200,
                json={
                    "organic_results": [
                        {
                            "link": "https://www.quora.com/How-do-startups-get-AWS-Activate-credits",
                            "title": "How do startups get AWS Activate credits? - Quora",
                            "snippet": "4 hours ago — Looking for AWS Activate credits for our seed stage team.",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "organic_results": [
                    {
                        "link": "https://www.linkedin.com/posts/founder-xyz_aws-credits-activity-123",
                        "title": "Founder X posted on LinkedIn: Need GCP credits urgently",
                        "snippet": "Seeking Google Cloud startup credits.",
                        "date": "2 hours ago",
                    }
                ]
            },
        )

    cfg = Settings(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
        DEMO_MODE=False,
        SERP_API_KEY="test-serp-key",
        CRAWLER_RATE_LIMIT_DELAY_SECONDS=0.0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        li = LinkedInCrawler(settings=cfg, http_client=client, rate_limit_delay=0.0, backoff_base_seconds=0.0)
        qu = QuoraCrawler(settings=cfg, http_client=client, rate_limit_delay=0.0, backoff_base_seconds=0.0)
        li_posts = await li.search("GCP credits", limit=5)
        qu_posts = await qu.search("AWS Activate", limit=5)

    assert len(captured_params) == 2
    assert all(p.get("tbs") == "qdr:d" for p in captured_params)
    assert len(li_posts) == 1 and li_posts[0].posted_at is not None
    assert len(qu_posts) == 1 and qu_posts[0].posted_at is not None
    assert extract_serp_item_date({"date": "just now"}) is not None


async def test_live_linkedin_owns_client_batch_flattening(monkeypatch) -> None:
    from app.crawlers import live_public

    now_pub = format_datetime(datetime.now(timezone.utc) - timedelta(hours=1))

    async def fake_rss(query: str, **kwargs):
        return [
            {
                "title": "Founder Demo posted on LinkedIn: Looking for AWS credits",
                "link": "https://news.google.com/rss/articles/li-batch-test",
                "description": "Seeking AWS startup credits for our seed team.",
                "pub_date": now_pub,
                "source_name": "LinkedIn",
                "source_url": "https://www.linkedin.com",
            }
        ]

    monkeypatch.setattr(live_public, "_fetch_google_news_rss", fake_rss)
    posts = await live_public.fetch_linkedin_public_posts("AWS credits", limit=5)
    assert len(posts) == 1
    assert posts[0].platform == Platform.LINKEDIN


def test_profile_urls_and_bio_headlines_are_strictly_rejected() -> None:
    from app.services.intent_filter import is_profile_or_non_post

    assert is_profile_or_non_post("https://www.linkedin.com/in/jane-doe-123/", "Jane Doe seeking AWS credits") is True
    assert is_profile_or_non_post("https://www.quora.com/profile/John-Doe", "John Doe asking about GCP") is True
    assert (
        is_profile_or_non_post(
            "https://news.google.com/rss/articles/abc",
            "T. Nishitha Reddy - Analyst II Infrastructure Services @ DXC Technology | SaaS Application Support | Cloud Monitoring |",
        )
        is True
    )
    assert (
        is_profile_or_non_post(
            "https://www.linkedin.com/posts/founder_aws-credits-activity-999",
            "Looking for AWS Activate startup credits for our seed AI app.",
        )
        is False
    )


async def test_pipeline_strict_24h_window_23h_kept_25h_and_missing_dropped_and_posts_only(
    client: TestClient,
) -> None:
    from app.crawlers.base import RawPost
    from app.db.session import get_session_factory
    from app.services.llm_provider import MockLLMAdapter
    from app.services.pipeline import process_raw_posts

    now = datetime.now(timezone.utc)
    extractor = AILeadExtractor(llm=MockLLMAdapter())

    posts = [
        # 23h old -> KEPT
        RawPost(
            platform=Platform.REDDIT,
            url="https://www.reddit.com/r/startups/comments/keep23/need_aws_credits/",
            author_handle="u/builder23",
            text="Our seed startup needs AWS credits for GPU training ASAP.",
            posted_at=now - timedelta(hours=23),
            metadata={"kind": "submission"},
        ),
        # 25h old -> DROPPED (dropped_old)
        RawPost(
            platform=Platform.REDDIT,
            url="https://www.reddit.com/r/startups/comments/drop25/old_aws_credits/",
            author_handle="u/builder25",
            text="Our seed startup needs AWS credits for GPU training.",
            posted_at=now - timedelta(hours=25),
            metadata={"kind": "submission"},
        ),
        # Missing date -> DROPPED (dropped_old)
        RawPost(
            platform=Platform.REDDIT,
            url="https://www.reddit.com/r/startups/comments/dropnone/missing_date/",
            author_handle="u/buildernone",
            text="Our seed startup needs AWS credits for GPU training.",
            posted_at=None,
            metadata={"kind": "submission"},
        ),
        # Comment / reply -> DROPPED (posts-only)
        RawPost(
            platform=Platform.REDDIT,
            url="https://www.reddit.com/r/startups/comments/keep23/need_aws_credits/c9xyz12/",
            author_handle="u/commenter",
            text="We also need AWS credits ASAP.",
            posted_at=now - timedelta(hours=2),
            metadata={"kind": "comment"},
        ),
        # LinkedIn profile URL -> DROPPED
        RawPost(
            platform=Platform.LINKEDIN,
            url="https://www.linkedin.com/in/founder-profile-url",
            text="Looking for AWS credits.",
            posted_at=now - timedelta(hours=1),
        ),
        # Quora company/topic URL -> DROPPED
        RawPost(
            platform=Platform.QUORA,
            url="https://www.quora.com/topic/Amazon-Web-Services",
            text="How to get AWS credits for startups?",
            posted_at=now - timedelta(hours=1),
        ),
    ]

    with get_session_factory()() as db:
        res = await process_raw_posts(posts, Platform.REDDIT, db=db, extractor=extractor, enforce_window=True)

    assert res.fetched == 6
    assert res.created == 1
    assert res.dropped_old == 2
    assert res.filtered_out == 5


async def test_serpapi_pagination_and_html_date_fallback_and_drop_unknown() -> None:
    from app.crawlers.quora import QuoraCrawler

    seen_starts: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "serpapi.com" in url:
            seen_starts.append(request.url.params.get("start"))
            assert request.url.params.get("tbs") == "qdr:d"
            start = int(request.url.params.get("start") or "0")
            if start == 0:
                items = [
                    {
                        "link": f"https://www.quora.com/How-do-startups-get-AWS-credits-{i}",
                        "title": f"How do startups get AWS credits {i}? - Quora",
                        "snippet": "Need AWS Activate startup credits.",
                        "date": "3 hours ago",
                    }
                    for i in range(20)
                ]
                return httpx.Response(200, json={"organic_results": items})
            return httpx.Response(
                200,
                json={
                    "organic_results": [
                        {
                            "link": "https://www.quora.com/Need-GCP-credits-meta-date-question",
                            "title": "Need GCP credits meta date question - Quora",
                            "snippet": "Looking for Google Cloud startup credits.",
                        },
                        {
                            "link": "https://www.quora.com/Undated-page-must-be-dropped",
                            "title": "Undated page must be dropped - Quora",
                            "snippet": "Looking for Azure startup credits.",
                        },
                    ]
                },
            )
        if "Need-GCP-credits-meta-date-question" in url:
            recent_iso = (datetime.now(timezone.utc) - timedelta(hours=4)).isoformat()
            return httpx.Response(
                200,
                text=f'<html><head><meta property="article:published_time" content="{recent_iso}"></head></html>',
            )
        return httpx.Response(200, text="<html><head><title>No date</title></head></html>")

    cfg = Settings(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
        DEMO_MODE=False,
        SERP_API_KEY="serp-test-key",
        SERP_MAX_PAGES=3,
        CRAWLER_RATE_LIMIT_DELAY_SECONDS=0.0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        qu = QuoraCrawler(settings=cfg, http_client=client, rate_limit_delay=0.0, backoff_base_seconds=0.0)
        results = await qu.search("AWS credits", limit=25)

    assert seen_starts == [None, "20"]
    assert len(results) == 21
    urls = {r.url for r in results}
    assert "https://www.quora.com/Need-GCP-credits-meta-date-question" in urls
    assert "https://www.quora.com/Undated-page-must-be-dropped" not in urls


def test_check_keys_endpoint_and_keyword_expansion(client: TestClient) -> None:
    from app.services.keyword_engine import KeywordEngine

    expanded = KeywordEngine.expand_search_queries(["AWS credits"])
    assert "AWS credits" in expanded
    assert "need AWS credits" in expanded
    assert "Azure Founders Hub credits" in expanded

    headers = _admin_headers(client)
    for path in ("/crawler/check-keys", "/api/crawler/check-keys"):
        res = client.get(path, headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert "results" in body and len(body["results"]) == 3
        services = {item["service"] for item in body["results"]}
        assert "reddit" in services and "serpapi" in services
        assert any(s.startswith("llm:") for s in services)


async def test_linkedin_snowflake_timestamp_and_serp_grouping_and_reddit_id_hydration() -> None:
    from app.crawlers.reddit import RedditCrawler
    from app.crawlers.serp_client import extract_serp_item_date
    from app.services.keyword_engine import KeywordEngine

    # 1. LinkedIn Snowflake ID timestamp decoding when SERP `date` is missing
    now = datetime.now(timezone.utc)
    recent_ms = int((now - timedelta(hours=3)).timestamp() * 1000)
    snowflake_id = recent_ms << 22
    li_item = {
        "link": f"https://www.linkedin.com/posts/founder_aws-credits-activity-{snowflake_id}-abcd",
        "title": "Founder's Post",
        "snippet": "Looking for AWS credits.",
    }
    parsed_li = extract_serp_item_date(li_item)
    assert parsed_li is not None
    assert abs((now - parsed_li).total_seconds() - 10800) < 5

    # 2. Grouped SERP queries conserve quota while retaining custom user keywords
    grouped = KeywordEngine.group_serp_queries(["AWS credits", "Vertex AI custom tier"])
    assert len(grouped) == 4
    assert any("Vertex AI custom tier" in q for q in grouped)

    # 3. SerpAPI Reddit fallback hydrates exact timestamps and full text via Arctic Shift /ids
    recent_ts = int((now - timedelta(hours=4)).timestamp())
    old_ts = int((now - timedelta(hours=30)).timestamp())

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "serpapi.com" in url:
            assert request.url.params.get("tbs") == "qdr:d"
            return httpx.Response(
                200,
                json={
                    "organic_results": [
                        {
                            "link": "https://www.reddit.com/r/startups/comments/abc111/need_aws/",
                            "title": "Need AWS credits",
                            "snippet": "Snippet...",
                        },
                        {
                            "link": "https://www.reddit.com/r/startups/comments/old222/old_post/",
                            "title": "Old AWS credits",
                            "snippet": "Old...",
                        },
                    ]
                },
            )
        if "arctic-shift.photon-reddit.com/api/posts/ids" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "abc111",
                            "title": "Need AWS credits urgently",
                            "selftext": "Our seed SaaS needs AWS Activate credits ASAP.",
                            "author": "real_founder",
                            "created_utc": recent_ts,
                        },
                        {
                            "id": "old222",
                            "title": "Old AWS post",
                            "selftext": "Too old.",
                            "author": "old_user",
                            "created_utc": old_ts,
                        },
                    ]
                },
            )
        return httpx.Response(404)

    cfg = Settings(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
        DEMO_MODE=False,
        PUBLIC_LIVE_FALLBACK=True,
        SERP_API_KEY="serp-test-key",
        CRAWLER_RATE_LIMIT_DELAY_SECONDS=0.0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        rd = RedditCrawler(
            settings=cfg,
            http_client=client,
            public_fallback=True,
            rate_limit_delay=0.0,
            backoff_base_seconds=0.0,
        )
        posts = await rd._search_reddit_via_serpapi("AWS credits", window_hours=24, limit=10)

    assert len(posts) == 1
    assert posts[0].author_handle == "u/real_founder"
    assert "AWS Activate credits ASAP" in posts[0].text
    assert posts[0].metadata.get("kind") == "submission"


async def test_reddit_serpapi_primary_pagination_posts_only_and_24h_cutoff() -> None:
    from app.crawlers.reddit import RedditCrawler

    seen_starts: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "serpapi.com" in url:
            seen_starts.append(request.url.params.get("start"))
            assert request.url.params.get("tbs") == "qdr:d"
            assert "site:reddit.com" in request.url.params.get("q", "")
            start = int(request.url.params.get("start") or "0")
            if start == 0:
                return httpx.Response(
                    200,
                    json={
                        "organic_results": [
                            {
                                "link": f"https://www.reddit.com/r/startups/comments/p{i:03d}/need_aws_credits/",
                                "title": f"Need AWS credits {i}",
                                "snippet": "Looking for AWS Activate startup credits.",
                                "date": "3 hours ago",
                            }
                            for i in range(20)
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "organic_results": [
                        {
                            "link": "https://www.reddit.com/r/aws/comments/keep99/need_aws_credits/",
                            "title": "Need AWS credits urgently",
                            "snippet": "Startup running out of AWS credits.",
                            "date": "5 hours ago",
                        },
                        {
                            "link": "https://www.reddit.com/r/aws/",
                            "title": "r/aws subreddit listing page",
                            "snippet": "Should be dropped: not /r/*/comments/*",
                            "date": "2 hours ago",
                        },
                        {
                            "link": "https://www.reddit.com/r/aws/comments/keep99/need_aws_credits/c9xyz12/",
                            "title": "Comment permalink",
                            "snippet": "Should be dropped: comment reply, not submission",
                            "date": "2 hours ago",
                        },
                        {
                            "link": "https://www.reddit.com/r/aws/comments/old25/old_post/",
                            "title": "Old 25h post",
                            "snippet": "Should be dropped by 24h cutoff",
                            "date": "25 hours ago",
                        },
                        {
                            "link": "https://www.reddit.com/r/aws/comments/nodate/undated/",
                            "title": "Undated post",
                            "snippet": "No date metadata anywhere",
                        },
                    ]
                },
            )
        if "arctic-shift.photon-reddit.com/api/posts/ids" in url:
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404)

    cfg = Settings(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
        DEMO_MODE=False,
        PUBLIC_LIVE_FALLBACK=False,
        SERP_API_KEY="serp-test-key",
        REDDIT_CLIENT_ID=None,
        REDDIT_CLIENT_SECRET=None,
        SERP_MAX_PAGES=3,
        CRAWLER_RATE_LIMIT_DELAY_SECONDS=0.0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        rd = RedditCrawler(
            settings=cfg,
            http_client=client,
            public_fallback=False,
            rate_limit_delay=0.0,
            backoff_base_seconds=0.0,
        )
        assert rd.is_configured() is True
        results = await rd.search("AWS credits", limit=25)

    assert seen_starts == [None, "20"]
    assert len(results) == 21
    urls = {r.url for r in results}
    assert "https://www.reddit.com/r/aws/comments/keep99/need_aws_credits/" in urls
    assert "https://www.reddit.com/r/aws/" not in urls
    assert "https://www.reddit.com/r/aws/comments/keep99/need_aws_credits/c9xyz12/" not in urls
    assert "https://www.reddit.com/r/aws/comments/old25/old_post/" not in urls
    assert "https://www.reddit.com/r/aws/comments/nodate/undated/" not in urls


async def test_check_keys_reports_reddit_active_mode() -> None:
    from app.services.key_checker import check_reddit_credentials

    def _mock_client(praw_status: int) -> httpx.AsyncClient:
        def handler(request: httpx.Request) -> httpx.Response:
            if "reddit.com/api/v1/access_token" in str(request.url):
                if praw_status == 200:
                    return httpx.Response(200, json={"access_token": "tok"})
                return httpx.Response(praw_status, text="unauthorized")
            return httpx.Response(404)

        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    base_kwargs = dict(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
        DEMO_MODE=False,
    )

    async with _mock_client(401) as c1:
        res_serp_only = await check_reddit_credentials(
            Settings(**base_kwargs, SERP_API_KEY="serp-ok"),
            c1,
            serp_result={"service": "serpapi", "status": "PASS"},
        )
    assert res_serp_only["status"] == "PASS"
    assert res_serp_only["active_mode"] == "serpapi_primary"

    async with _mock_client(200) as c2:
        res_both = await check_reddit_credentials(
            Settings(**base_kwargs, SERP_API_KEY="serp-ok", REDDIT_CLIENT_ID="id", REDDIT_CLIENT_SECRET="sec"),
            c2,
            serp_result={"service": "serpapi", "status": "PASS"},
        )
    assert res_both["status"] == "PASS"
    assert res_both["active_mode"] == "serpapi_primary+praw_oauth"

    async with _mock_client(200) as c3:
        res_praw_only = await check_reddit_credentials(
            Settings(**base_kwargs, REDDIT_CLIENT_ID="id", REDDIT_CLIENT_SECRET="sec"),
            c3,
            serp_result={"service": "serpapi", "status": "FAIL"},
        )
    assert res_praw_only["status"] == "PASS"
    assert res_praw_only["active_mode"] == "praw_oauth"

    async with _mock_client(401) as c4:
        res_none = await check_reddit_credentials(
            Settings(**base_kwargs, PUBLIC_LIVE_FALLBACK=False),
            c4,
            serp_result={"service": "serpapi", "status": "FAIL"},
        )
    assert res_none["status"] == "FAIL"
    assert res_none["active_mode"] == "unconfigured"


async def test_serpapi_empty_results_message_and_capped_page_advance() -> None:
    from app.crawlers.reddit import RedditCrawler

    seen_starts: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "serpapi.com" in url:
            start = request.url.params.get("start")
            seen_starts.append(start)
            if start is None:
                # Google often caps num=20 at 10 results; pagination should still advance to start=10
                return httpx.Response(
                    200,
                    json={
                        "organic_results": [
                            {
                                "link": f"https://www.reddit.com/r/aws/comments/cap{i:03d}/need_aws/",
                                "title": f"Need AWS credits {i}",
                                "snippet": "Looking for AWS Activate startup credits.",
                                "date": "2 hours ago",
                            }
                            for i in range(10)
                        ]
                    },
                )
            # Subsequent page returns SerpAPI's normal empty-results payload instead of organic_results
            return httpx.Response(
                200,
                json={"error": "Google hasn't returned any results for this query."},
            )
        if "arctic-shift.photon-reddit.com/api/posts/ids" in url:
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404)

    cfg = Settings(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
        DEMO_MODE=False,
        PUBLIC_LIVE_FALLBACK=False,
        SERP_API_KEY="serp-test-key",
        SERP_MAX_PAGES=3,
        CRAWLER_RATE_LIMIT_DELAY_SECONDS=0.0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        rd = RedditCrawler(
            settings=cfg,
            http_client=client,
            public_fallback=False,
            rate_limit_delay=0.0,
            backoff_base_seconds=0.0,
        )
        results = await rd.search("AWS credits", limit=50)

    assert seen_starts == [None, "10"]
    assert len(results) == 10


def test_serp_tbs_for_window_scales_cleanly() -> None:
    from app.crawlers.serp_client import serp_tbs_for_window

    assert serp_tbs_for_window(24) == "qdr:d"
    assert serp_tbs_for_window(12) == "qdr:d"
    assert serp_tbs_for_window(168) == "qdr:w"
    assert serp_tbs_for_window(72) == "qdr:w"
    assert serp_tbs_for_window(720) == "qdr:m"





