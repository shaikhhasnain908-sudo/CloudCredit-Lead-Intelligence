"""Integration tests for process_raw_posts pipeline, MockCrawler, and 150+ lead seeder."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.crawlers.base import RawPost
from app.crawlers.mock import MockCrawler
from app.db.seed_leads import run_seed
from app.db.session import get_session_factory
from app.models.enums import Platform
from app.models.lead import Lead
from app.services.ai_extractor import AILeadExtractor
from app.services.llm_provider import BaseLLMProvider, MockLLMAdapter
from app.services.pipeline import process_raw_posts


class CountingLLM(BaseLLMProvider):
    provider_name = "counting-mock"

    def __init__(self) -> None:
        self.delegate = MockLLMAdapter()
        self.calls = 0

    async def complete_json_text(
        self, system_prompt: str, user_prompt: str, *, temperature: float = 0.1
    ) -> str:
        self.calls += 1
        return await self.delegate.complete_json_text(
            system_prompt, user_prompt, temperature=temperature
        )


async def test_process_raw_posts_skips_llm_for_filtered_and_duplicates(client: TestClient) -> None:
    counting_llm = CountingLLM()
    extractor = AILeadExtractor(llm=counting_llm)
    now = datetime.now(timezone.utc)

    posts = [
        # 1. Valid candidate lead
        RawPost(
            platform=Platform.REDDIT,
            url="https://reddit.com/r/startups/comments/p1",
            author_name=None,
            author_handle="u/founder_one",
            text="Our seed team urgently needs AWS credits for GPU training ASAP.",
            posted_at=now - timedelta(hours=12),
        ),
        # 2. Duplicate by tracking URL
        RawPost(
            platform=Platform.REDDIT,
            url="https://reddit.com/r/startups/comments/p1/?utm_source=share",
            author_name=None,
            author_handle="u/founder_one",
            text="Our seed team urgently needs AWS credits for GPU training ASAP.",
            posted_at=now - timedelta(hours=12),
        ),
        # 3. Duplicate by content_hash (different URL, same normalized text)
        RawPost(
            platform=Platform.REDDIT,
            url="https://reddit.com/r/MachineLearning/comments/p1_crosspost",
            author_name=None,
            author_handle="u/founder_one",
            text="  our seed team urgently needs aws credits for gpu training asap. ",
            posted_at=now - timedelta(hours=12),
        ),
        # 4. Stage 1 filtered out (advisor suggesting credits to others, NOT seeking)
        RawPost(
            platform=Platform.REDDIT,
            url="https://reddit.com/r/startups/comments/p_advisor",
            text="If you need AWS credits, I recommend applying to AWS Activate — startups can get $5k easily.",
            posted_at=now - timedelta(hours=6),
        ),
        # 5. Stage 2 filtered out by LLM (passes Stage 1 keyword+intent pattern, LLM says article/not buyer)
        RawPost(
            platform=Platform.REDDIT,
            url="https://reddit.com/r/startups/comments/p_article",
            text="Does anyone know how AWS Activate eligibility changed this year? Writing a comparison article on free cloud credits.",
            posted_at=now - timedelta(hours=12),
        ),
    ]

    session_factory = get_session_factory()
    with session_factory() as db:
        result = await process_raw_posts(posts, Platform.REDDIT, db=db, extractor=extractor)

        assert result.fetched == 5
        assert result.created == 1
        assert result.duplicates == 2
        assert result.filtered_out == 2
        # LLM called ONLY for post #1 and post #5 (NOT for #2/#3 duplicates or #4 Stage-1 noise!)
        assert counting_llm.calls == 2

        saved = db.scalar(select(Lead))
        assert saved is not None
        assert saved.keyword_matched in {"AWS credits", "need AWS credits"}
        assert saved.raw_llm_output is not None
        assert saved.author_name is None
        assert saved.company is None


async def test_mock_crawler_and_seed_script_150_plus_leads(client: TestClient) -> None:
    crawler = MockCrawler(platform=Platform.LINKEDIN)
    sample = await crawler.search("AWS credits", limit=5)
    assert len(sample) == 5
    assert all(p.platform == Platform.LINKEDIN for p in sample)

    session_factory = get_session_factory()
    with session_factory() as db:
        summary = await run_seed(db=db)

    assert summary["total_leads"] >= 150
    assert summary["cross_run_duplicates_skipped"] == 15

    by_platform = summary["by_platform"]
    assert set(by_platform.keys()) == {"LINKEDIN", "QUORA", "REDDIT"}  # type: ignore[arg-type]

    by_score = summary["by_score"]
    assert set(by_score.keys()) == {"HOT", "WARM", "COLD"}  # type: ignore[arg-type]

    by_cloud = summary["by_cloud"]
    assert by_cloud["AWS"] > 0 and by_cloud["GCP"] > 0 and by_cloud["AZURE"] > 0  # type: ignore[index]

    by_status = summary["by_status"]
    assert len(by_status) >= 3  # type: ignore[arg-type]
