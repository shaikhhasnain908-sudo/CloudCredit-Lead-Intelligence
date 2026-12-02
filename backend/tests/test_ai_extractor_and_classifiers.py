"""Unit tests for AI JSON parsing/retry, no-hallucination rules, scoring rubric, and cloud classifier."""

from datetime import datetime, timedelta, timezone
import json

import pytest

from app.core.config import LLMProvider, Settings
from app.crawlers.base import RawPost
from app.models.enums import CloudProvider, LeadScore, Platform
from app.services.ai_extractor import AIExtractionError, AILeadExtractor
from app.services.cloud_classifier import CloudClassifier
from app.services.llm_provider import (
    AnthropicAdapter,
    BaseLLMProvider,
    GeminiAdapter,
    MockLLMAdapter,
    OpenAIAdapter,
    get_llm_adapter,
)
from app.services.scorer import LeadScorer


class SequenceLLMStub(BaseLLMProvider):
    provider_name = "stub"

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls = 0

    async def complete_json_text(
        self, system_prompt: str, user_prompt: str, *, temperature: float = 0.1
    ) -> str:
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        return self._responses[idx]


async def test_ai_extractor_retries_up_to_3_times_and_succeeds() -> None:
    valid_payload = json.dumps(
        {
            "is_relevant_lead": True,
            "name": "Unknown",  # Must be normalized to null
            "company": "N/A",   # Must be normalized to null
            "post_summary": "Founder seeking AWS credits for AI inference.",
            "requirement": "Needs $10k AWS credits.",
            "cloud_providers": ["AWS"],
            "score": "HOT",
            "score_reason": "Urgent GPU training demand.",
            "confidence": 90,
        }
    )
    stub = SequenceLLMStub(
        [
            "not valid json at all",
            '{"is_relevant_lead": true, "confidence": 999}',  # invalid schema (confidence > 100)
            f"```json\n{valid_payload}\n```",
        ]
    )
    extractor = AILeadExtractor(llm=stub, max_retries=3)
    post = RawPost(
        platform=Platform.REDDIT,
        url="https://reddit.com/r/startups/comments/test1",
        author_name=None,
        author_handle="u/anon_dev",
        text="Our team urgently needs $10k AWS credits for GPU training ASAP.",
    )
    result = await extractor.extract(post, keyword_matched="AWS credits")

    assert stub.calls == 3
    assert result.output.is_relevant_lead is True
    assert result.output.name is None
    assert result.output.company is None
    assert result.output.cloud_providers == [CloudProvider.AWS]
    assert result.raw_llm_output["attempt"] == 3


async def test_ai_extractor_raises_after_max_3_invalid_json_attempts() -> None:
    stub = SequenceLLMStub(["{bad", "still bad", "nope"])
    extractor = AILeadExtractor(llm=stub, max_retries=3)
    post = RawPost(
        platform=Platform.QUORA,
        url="https://quora.com/test-fail",
        text="Looking for free cloud credits for our SaaS.",
    )
    with pytest.raises(AIExtractionError):
        await extractor.extract(post, keyword_matched="free cloud credits")
    assert stub.calls == 3


def test_scoring_rubric_hot_warm_cold() -> None:
    scorer = LeadScorer()
    now = datetime.now(timezone.utc)

    hot = scorer.score_post(
        "Urgent: our seed startup is running out of credits on AWS and needs $25k for GPU training ASAP.",
        posted_at=now - timedelta(days=2),
        reference_time=now,
    )
    assert hot.score == LeadScore.HOT
    assert hot.confidence >= 80

    warm = scorer.score_post(
        "Does anyone know how to apply for Microsoft for Startups Azure credits for a SaaS team?",
        posted_at=now - timedelta(days=12),
        reference_time=now,
    )
    assert warm.score == LeadScore.WARM

    cold_old = scorer.score_post(
        "Looking for general info on AWS Activate.",
        posted_at=now - timedelta(days=45),
        reference_time=now,
    )
    assert cold_old.score == LeadScore.COLD

    cold_vague = scorer.score_post(
        "Just wondering in general if GCP credits might help someday.",
        posted_at=now - timedelta(days=3),
        reference_time=now,
    )
    assert cold_vague.score == LeadScore.COLD


def test_cloud_classifier_multi_cloud_and_fallback() -> None:
    classifier = CloudClassifier()

    detected = classifier.detect(
        "Comparing AWS Activate, Google Cloud for Startups, and Azure Founders Hub credits."
    )
    assert detected == [CloudProvider.AWS, CloudProvider.GCP, CloudProvider.AZURE]
    assert classifier.format_canonical(detected) == "AWS,AZURE,GCP"

    # Cross-check: LLM missed GCP explicitly mentioned in text -> reconciled adds GCP
    reconciled = classifier.reconcile(
        [CloudProvider.AWS],
        "Can we stack AWS credits and GCP credits for our ML cluster?",
    )
    assert reconciled == [CloudProvider.AWS, CloudProvider.GCP]

    # Fallback when LLM returns empty
    fallback = classifier.reconcile([], "Applying for Microsoft for Startups soon.")
    assert fallback == [CloudProvider.AZURE]


def test_llm_provider_selection_by_env() -> None:
    base_kwargs = dict(
        JWT_SECRET_KEY="test-only-jwt-secret-key-at-least-32-chars",
        ADMIN_EMAIL="admin@test.cloudcredit.io",
        ADMIN_PASSWORD="TestAdminPass123!",
    )
    demo_cfg = Settings(DEMO_MODE=True, LLM_PROVIDER=LLMProvider.ANTHROPIC, **base_kwargs)
    assert isinstance(get_llm_adapter(demo_cfg), MockLLMAdapter)

    gem_cfg = Settings(DEMO_MODE=False, LLM_PROVIDER=LLMProvider.GEMINI, **base_kwargs)
    ant_cfg = Settings(DEMO_MODE=False, LLM_PROVIDER=LLMProvider.ANTHROPIC, **base_kwargs)
    oai_cfg = Settings(DEMO_MODE=False, LLM_PROVIDER=LLMProvider.OPENAI, **base_kwargs)
    assert isinstance(get_llm_adapter(gem_cfg), GeminiAdapter)
    assert isinstance(get_llm_adapter(ant_cfg), AnthropicAdapter)
    assert isinstance(get_llm_adapter(oai_cfg), OpenAIAdapter)
