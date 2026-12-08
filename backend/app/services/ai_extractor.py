"""AI lead extraction service with Pydantic validation and 3x retry on invalid JSON."""

from dataclasses import dataclass
import json
import logging
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.config import get_settings
from app.crawlers.base import RawPost
from app.models.enums import CloudProvider, LeadScore
from app.services.cloud_classifier import CloudClassifier
from app.services.llm_provider import (
    BaseLLMProvider,
    HeuristicLeadExtractor,
    MockLLMAdapter,
    get_llm_adapter,
)
from app.services.prompts import (
    LEAD_EXTRACTION_SYSTEM_PROMPT,
    PROMPT_VERSION,
    build_extraction_user_prompt,
)
from app.services.scorer import LeadScorer

logger = logging.getLogger(__name__)

_PLACEHOLDER_STRINGS = frozenset(
    {"", "null", "none", "n/a", "na", "unknown", "not stated", "not specified", "anonymous"}
)


class AIExtractionError(RuntimeError):
    """Raised when the LLM fails to return valid structured JSON after max retries."""


def _clean_optional_entity(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if stripped.lower() in _PLACEHOLDER_STRINGS:
        return None
    return stripped


def _strip_markdown_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


class AILeadExtractionOutput(BaseModel):
    """Strict schema validated against every LLM extraction response."""

    is_relevant_lead: bool
    name: str | None = None
    company: str | None = None
    post_summary: str = Field(..., min_length=1)
    requirement: str = Field(..., min_length=1)
    cloud_providers: list[CloudProvider] = Field(default_factory=list)
    score: LeadScore
    score_reason: str = Field(..., min_length=1)
    confidence: int = Field(..., ge=0, le=100)

    @field_validator("name", "company", mode="before")
    @classmethod
    def normalize_nullable_entity(cls, value: Any) -> str | None:
        if value is None:
            return None
        return _clean_optional_entity(str(value))


@dataclass
class ExtractedLeadResult:
    output: AILeadExtractionOutput
    canonical_cloud_provider: str
    raw_llm_output: dict[str, Any]


class AILeadExtractor:
    """Extracts structured lead intelligence using a provider-agnostic LLM adapter."""

    def __init__(
        self,
        llm: BaseLLMProvider | None = None,
        *,
        cloud_classifier: CloudClassifier | None = None,
        scorer: LeadScorer | None = None,
        max_retries: int = 3,
    ) -> None:
        self._explicit_llm = llm is not None
        if llm is not None:
            self.llm = llm
            self._extraction_engine = llm.provider_name
            self._missing_key_provider = None
            self._allow_public_fallback = False
        else:
            cfg = get_settings()
            self._allow_public_fallback = bool(cfg.PUBLIC_LIVE_FALLBACK)
            if cfg.DEMO_MODE:
                self.llm = get_llm_adapter(cfg)
                self._extraction_engine = self.llm.provider_name
                self._missing_key_provider = None
            elif not (cfg.active_llm_api_key and cfg.active_llm_api_key.strip()):
                if cfg.PUBLIC_LIVE_FALLBACK:
                    logger.info(
                        "LLM API key not set; using deterministic HeuristicLeadExtractor (PUBLIC_LIVE_FALLBACK=true)"
                    )
                    self.llm = HeuristicLeadExtractor()
                    self._extraction_engine = self.llm.provider_name
                    self._missing_key_provider = None
                else:
                    self.llm = None
                    self._extraction_engine = cfg.LLM_PROVIDER.value
                    self._missing_key_provider = cfg.LLM_PROVIDER.value
            else:
                self.llm = get_llm_adapter(cfg, allow_mock=False)
                self._extraction_engine = self.llm.provider_name
                self._missing_key_provider = None
        self.cloud_classifier = cloud_classifier or CloudClassifier()
        self.scorer = scorer or LeadScorer()
        self.max_retries = max(1, max_retries)

    async def extract(
        self,
        post: RawPost,
        *,
        keyword_matched: str | None = None,
    ) -> ExtractedLeadResult:
        """Call the configured real LLM (or HeuristicLeadExtractor when PUBLIC_LIVE_FALLBACK=true)."""
        if getattr(self, "_missing_key_provider", None):
            raise AIExtractionError(
                f"LLM API key not configured for provider '{self._missing_key_provider}' while DEMO_MODE=false."
            )
        assert self.llm is not None
        base_prompt = build_extraction_user_prompt(
            platform=post.platform.value,
            post_text=post.text,
            author_name=post.author_name,
            author_handle=post.author_handle,
            posted_at=post.posted_at,
            keyword_matched=keyword_matched,
        )

        last_error: Exception | None = None
        parsed_dict: dict[str, Any] | None = None
        validated: AILeadExtractionOutput | None = None
        attempt_used = 0
        prompt_to_send = base_prompt
        active_provider_label = self._extraction_engine

        for attempt in range(1, self.max_retries + 1):
            attempt_used = attempt
            try:
                raw_text = await self.llm.complete_json_text(
                    LEAD_EXTRACTION_SYSTEM_PROMPT,
                    prompt_to_send,
                    temperature=0.1,
                )
            except Exception as exc:
                last_error = exc
                if not self._explicit_llm and self._allow_public_fallback and self._extraction_engine != "heuristic_nlp":
                    logger.warning(
                        "LLM API call failed; falling back to HeuristicLeadExtractor",
                        extra={"provider": self._extraction_engine, "error": str(exc)},
                    )
                    fallback_raw = await HeuristicLeadExtractor().complete_json_text(
                        LEAD_EXTRACTION_SYSTEM_PROMPT,
                        base_prompt,
                        temperature=0.1,
                    )
                    parsed_raw = json.loads(_strip_markdown_fences(fallback_raw))
                    validated = AILeadExtractionOutput.model_validate(parsed_raw)
                    parsed_dict = parsed_raw
                    active_provider_label = f"{self._extraction_engine}_fallback_heuristic"
                    break
                raise
            cleaned_text = _strip_markdown_fences(raw_text)
            try:
                parsed_raw = json.loads(cleaned_text)
                if not isinstance(parsed_raw, dict):
                    raise ValueError("LLM output JSON root must be an object")
                validated = AILeadExtractionOutput.model_validate(parsed_raw)
                parsed_dict = parsed_raw
                break
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "Invalid LLM JSON output on extraction attempt",
                    extra={
                        "attempt": attempt,
                        "max_retries": self.max_retries,
                        "provider": self.llm.provider_name,
                        "error": str(exc),
                    },
                )
                prompt_to_send = (
                    f"{base_prompt}\n\n"
                    f"PREVIOUS RESPONSE WAS INVALID JSON/SCHEMA ({exc}). "
                    "Return ONLY a valid raw JSON object matching the schema."
                )

        if validated is None or parsed_dict is None:
            if not self._explicit_llm and self._allow_public_fallback and self._extraction_engine not in {"mock", "heuristic_nlp"}:
                fallback_raw = await HeuristicLeadExtractor().complete_json_text(
                    LEAD_EXTRACTION_SYSTEM_PROMPT,
                    base_prompt,
                    temperature=0.1,
                )
                parsed_dict = json.loads(_strip_markdown_fences(fallback_raw))
                validated = AILeadExtractionOutput.model_validate(parsed_dict)
                active_provider_label = f"{self._extraction_engine}_fallback_heuristic"
            else:
                raise AIExtractionError(
                    f"LLM failed to produce valid JSON after {self.max_retries} attempts: {last_error}"
                ) from last_error

        # Never invent name or company; fall back to crawler author_name metadata only if explicitly present
        resolved_name = validated.name or _clean_optional_entity(post.author_name)
        resolved_company = validated.company

        if validated.is_relevant_lead:
            reconciled_providers = self.cloud_classifier.reconcile(
                validated.cloud_providers,
                post.text,
                keyword_matched=keyword_matched,
            )
            assessment = self.scorer.normalize_assessment(
                score=validated.score,
                confidence=validated.confidence,
                reason=validated.score_reason,
                text=post.text,
                posted_at=post.posted_at,
            )
        else:
            reconciled_providers = validated.cloud_providers
            assessment = self.scorer.normalize_assessment(
                score=validated.score,
                confidence=validated.confidence,
                reason=validated.score_reason,
                text=post.text,
                posted_at=post.posted_at,
            )

        final_output = validated.model_copy(
            update={
                "name": resolved_name,
                "company": resolved_company,
                "cloud_providers": reconciled_providers,
                "score": assessment.score,
                "score_reason": assessment.reason,
                "confidence": assessment.confidence,
            }
        )
        canonical_provider = (
            self.cloud_classifier.format_canonical(reconciled_providers)
            if reconciled_providers
            else "AWS"
        )

        audit_payload: dict[str, Any] = {
            "prompt_version": PROMPT_VERSION,
            "provider": active_provider_label,
            "attempt": attempt_used,
            "raw_response": parsed_dict,
            "rule_cloud_crosscheck": [p.value for p in reconciled_providers],
        }
        return ExtractedLeadResult(
            output=final_output,
            canonical_cloud_provider=canonical_provider,
            raw_llm_output=audit_payload,
        )
