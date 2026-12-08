"""Provider-agnostic LLM adapters (Gemini, Anthropic Claude, OpenAI, and Demo Mock)."""

from abc import ABC, abstractmethod
from datetime import datetime
import json
import re
from typing import Any

import httpx

from app.core.config import LLMProvider, Settings, get_settings
from app.crawlers.live_public import use_proxy_env
from app.services.cloud_classifier import CloudClassifier
from app.services.scorer import LeadScorer

_NON_LEAD_PATTERN = re.compile(
    r"\b(?:here\s+is\s+(?:my|a)\s+(?:guide|blog|article|tutorial)|how\s+does\s+aws\s+activate\s+work\s*\?|"
    r"writing\s+a\s+(?:comparison\s+)?(?:blog|article)|comparison\s+article|industry\s+report|"
    r"you\s+(?:should|can)\s+(?:apply|try|get|claim)\s+(?:for\s+)?(?:aws|gcp|azure|cloud)|"
    r"i\s+(?:recommend|suggest)\s+(?:applying|aws\s+activate|founders?\s+hub|google\s+for\s+startups)|"
    r"tip\s+for\s+(?:startups|founders)|"
    r"we\s+(?:are|re)\s+hiring|#hiring|open\s+roles|b\.?tech\s+graduate|fresher|"
    r"aspiring\s+(?:software|ai|ml|data)|professional\s+profile|promo\s+code\s+giveaway)\b",
    re.IGNORECASE,
)


class BaseLLMProvider(ABC):
    """Common interface for structured completions across LLM vendors."""

    provider_name: str

    @abstractmethod
    async def complete_json_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> str:
        """Execute one completion request and return raw text expected to contain JSON."""

    async def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        raw = await self.complete_json_text(system_prompt, user_prompt, temperature=temperature)
        return json.loads(raw)


class GeminiAdapter(BaseLLMProvider):
    provider_name = LLMProvider.GEMINI.value

    def __init__(self, api_key: str | None, model: str | None = None) -> None:
        self.api_key = api_key
        self._explicit_model = bool(model and model.strip())
        self.model = model.strip() if self._explicit_model else "gemini-2.5-flash"

    async def complete_json_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> str:
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        }
        candidates_order = (
            [self.model]
            if self._explicit_model
            else [self.model, "gemini-2.5-flash-lite", "gemini-2.0-flash"]
        )
        data: dict[str, Any] = {}
        async with httpx.AsyncClient(timeout=30.0, trust_env=use_proxy_env()) as client:
            for idx, candidate_model in enumerate(candidates_order):
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent"
                )
                response = await client.post(url, params={"key": self.api_key}, json=payload)
                if response.status_code == 404 and idx + 1 < len(candidates_order):
                    continue
                response.raise_for_status()
                data = response.json()
                break
        candidates = data.get("candidates") or []
        parts = ((candidates[0] if candidates else {}).get("content") or {}).get("parts") or []
        return str((parts[0] if parts else {}).get("text") or "")


class AnthropicAdapter(BaseLLMProvider):
    provider_name = LLMProvider.ANTHROPIC.value

    def __init__(self, api_key: str | None, model: str | None = None) -> None:
        self.api_key = api_key
        self._explicit_model = bool(model and model.strip())
        self.model = model.strip() if self._explicit_model else "claude-sonnet-4-6"

    async def complete_json_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> str:
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic")
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        candidates_order = (
            [self.model]
            if self._explicit_model
            else [self.model, "claude-haiku-4-5", "claude-sonnet-4-5"]
        )
        data: dict[str, Any] = {}
        async with httpx.AsyncClient(timeout=30.0, trust_env=use_proxy_env()) as client:
            for idx, candidate_model in enumerate(candidates_order):
                payload = {
                    "model": candidate_model,
                    "max_tokens": 1024,
                    "temperature": temperature,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                }
                response = await client.post(
                    "https://api.anthropic.com/v1/messages", headers=headers, json=payload
                )
                if response.status_code == 404 and idx + 1 < len(candidates_order):
                    continue
                response.raise_for_status()
                data = response.json()
                break
        content = data.get("content") or []
        return str((content[0] if content else {}).get("text") or "")


class OpenAIAdapter(BaseLLMProvider):
    provider_name = LLMProvider.OPENAI.value

    def __init__(self, api_key: str | None, model: str | None = None) -> None:
        self.api_key = api_key
        self.model = model.strip() if model and model.strip() else "gpt-4o-mini"

    async def complete_json_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> str:
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=30.0, trust_env=use_proxy_env()) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions", headers=headers, json=payload
            )
            response.raise_for_status()
            data = response.json()
        choices = data.get("choices") or []
        message = (choices[0] if choices else {}).get("message") or {}
        return str(message.get("content") or "")


class MockLLMAdapter(BaseLLMProvider):
    """Deterministic local LLM adapter for DEMO_MODE=true without external API keys."""

    provider_name = "mock"

    def __init__(self) -> None:
        self._classifier = CloudClassifier()
        self._scorer = LeadScorer()

    @staticmethod
    def _extract_field(prompt: str, label: str) -> str | None:
        match = re.search(rf"^{re.escape(label)}:\s*(.+)$", prompt, flags=re.MULTILINE)
        if not match:
            return None
        val = match.group(1).strip()
        return None if val.lower() == "null" else val

    @staticmethod
    def _extract_post_text(prompt: str) -> str:
        match = re.search(r'PostText:\n"""\n(.*?)\n"""', prompt, flags=re.DOTALL)
        return match.group(1).strip() if match else prompt.strip()

    @staticmethod
    def _extract_company_from_text(text: str) -> str | None:
        patterns = (
            r"\b(?:at|from|building|founder\s+of|cto\s+at|ceo\s+at)\s+([A-Z][A-Za-z0-9&-]{2,}(?:\s+[A-Z][A-Za-z0-9&-]{1,}){0,2})",
            r"\b(?:my|our)\s+(?:startup|company|saas|platform)\s+([A-Z][A-Za-z0-9&-]{2,}(?:\s+[A-Z][A-Za-z0-9&-]{1,}){0,2})",
        )
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                candidate = match.group(1).strip(" .,;:")
                if candidate.lower() not in {"aws", "gcp", "azure", "google", "microsoft", "amazon"}:
                    return candidate
        return None

    async def complete_json_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> str:
        post_text = self._extract_post_text(user_prompt)
        author_name = self._extract_field(user_prompt, "AuthorNameMetadata")
        keyword_matched = self._extract_field(user_prompt, "KeywordMatched")
        posted_at_raw = self._extract_field(user_prompt, "PostedAt")

        posted_at: datetime | None = None
        if posted_at_raw and posted_at_raw != "unknown":
            try:
                posted_at = datetime.fromisoformat(posted_at_raw)
            except ValueError:
                posted_at = None

        is_relevant = not bool(_NON_LEAD_PATTERN.search(post_text))
        providers = self._classifier.reconcile(None, post_text, keyword_matched=keyword_matched)
        assessment = self._scorer.score_post(post_text, posted_at=posted_at)
        company = self._extract_company_from_text(post_text)

        first_sentence = re.split(r"(?<=[.!?])\s+", post_text.strip())[0][:220]
        provider_label = "/".join(p.value for p in providers)

        amount_match = re.search(r"(\$\s?\d+[kKmM]?|\d+[kKmM]\s+credits?)", post_text, re.IGNORECASE)
        ask_detail = f" ({amount_match.group(1)})" if amount_match else ""
        requirement = (
            f"Seeking {provider_label} cloud credits{ask_detail} / startup infrastructure support."
            if is_relevant
            else "Informational or non-buyer post."
        )

        payload = {
            "is_relevant_lead": is_relevant,
            "name": author_name,
            "company": company,
            "post_summary": first_sentence,
            "requirement": requirement,
            "cloud_providers": [p.value for p in providers] if is_relevant else [],
            "score": assessment.score.value if is_relevant else "COLD",
            "score_reason": (
                assessment.reason
                if is_relevant
                else "Informational content without an active request for cloud credits."
            ),
            "confidence": assessment.confidence if is_relevant else 88,
        }
        return json.dumps(payload)


class HeuristicLeadExtractor(BaseLLMProvider):
    """Zero-key deterministic NLP extractor & scorer used only in live fallback mode without LLM API keys."""

    provider_name = "heuristic_nlp"

    def __init__(self) -> None:
        self._delegate = MockLLMAdapter()

    async def complete_json_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> str:
        from app.services.intent_filter import IntentFilter

        post_text = MockLLMAdapter._extract_post_text(user_prompt)
        raw = await self._delegate.complete_json_text(
            system_prompt, user_prompt, temperature=temperature
        )
        parsed = json.loads(raw)
        if parsed.get("is_relevant_lead") and not IntentFilter().has_candidate_intent(post_text):
            parsed["is_relevant_lead"] = False
            parsed["requirement"] = "Non-buyer or advisory/promotional post."
            parsed["cloud_providers"] = []
            parsed["score"] = "COLD"
            parsed["score_reason"] = "Excluded by deterministic seeker-only buyer intent filter."
        return json.dumps(parsed)


def get_provider_adapter(provider: LLMProvider, settings: Settings | None = None) -> BaseLLMProvider:
    """Instantiate a real vendor LLM adapter explicitly by provider enum."""
    cfg = settings or get_settings()
    if provider == LLMProvider.GEMINI:
        return GeminiAdapter(api_key=cfg.GEMINI_API_KEY, model=cfg.LLM_MODEL)
    if provider == LLMProvider.ANTHROPIC:
        return AnthropicAdapter(api_key=cfg.ANTHROPIC_API_KEY, model=cfg.LLM_MODEL)
    return OpenAIAdapter(api_key=cfg.OPENAI_API_KEY, model=cfg.LLM_MODEL)


def get_llm_adapter(
    settings: Settings | None = None,
    *,
    allow_mock: bool = True,
) -> BaseLLMProvider:
    """Instantiate MockLLMAdapter in DEMO_MODE or the configured LLM provider adapter."""
    cfg = settings or get_settings()
    if allow_mock and cfg.DEMO_MODE:
        return MockLLMAdapter()
    return get_provider_adapter(cfg.LLM_PROVIDER, settings=cfg)
