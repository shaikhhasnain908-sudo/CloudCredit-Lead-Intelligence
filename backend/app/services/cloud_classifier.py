"""Cloud provider classification service (AWS, GCP, Azure) with rule-based cross-check."""

import re

from app.models.enums import CloudProvider

_PROVIDER_PATTERNS: tuple[tuple[CloudProvider, re.Pattern[str]], ...] = (
    (
        CloudProvider.AWS,
        re.compile(
            r"\b(?:aws|amazon\s+web\s+services|aws\s+activate|ec2|sagemaker|bedrock|eks|rds|lambda)\b",
            re.IGNORECASE,
        ),
    ),
    (
        CloudProvider.GCP,
        re.compile(
            r"\b(?:gcp|google\s+cloud(?:\s+platform)?|google\s+for\s+startups|vertex\s+ai|bigquery|gke|cloud\s+run)\b",
            re.IGNORECASE,
        ),
    ),
    (
        CloudProvider.AZURE,
        re.compile(
            r"\b(?:azure|microsoft\s+for\s+startups|founders\s+hub|aks|azure\s+openai)\b",
            re.IGNORECASE,
        ),
    ),
)

_CANONICAL_ORDER = (CloudProvider.AWS, CloudProvider.GCP, CloudProvider.AZURE)


class CloudClassifier:
    """Detects and normalizes requested cloud providers (AWS, GCP, Azure)."""

    def detect(self, text: str, keyword_matched: str | None = None) -> list[CloudProvider]:
        """Rule-based detection of explicit AWS, GCP, and Azure mentions."""
        combined = f"{text or ''} {keyword_matched or ''}"
        detected: list[CloudProvider] = []
        for provider, pattern in _PROVIDER_PATTERNS:
            if pattern.search(combined) and provider not in detected:
                detected.append(provider)
        return detected

    def reconcile(
        self,
        llm_providers: list[CloudProvider] | None,
        text: str,
        keyword_matched: str | None = None,
    ) -> list[CloudProvider]:
        """Cross-check LLM provider output against deterministic rule-based detections."""
        rule_detected = self.detect(text, keyword_matched=keyword_matched)
        merged: list[CloudProvider] = []

        for provider in llm_providers or []:
            if provider not in merged:
                merged.append(provider)
        for provider in rule_detected:
            if provider not in merged:
                merged.append(provider)

        if not merged:
            # Generic "free cloud credits" / "cloud infrastructure support" fallback
            return [CloudProvider.AWS]

        return [p for p in _CANONICAL_ORDER if p in merged]

    def format_canonical(self, providers: list[CloudProvider]) -> str:
        """Format multi-cloud providers into a deterministic sorted string for indexed storage."""
        unique_sorted = sorted({provider.value for provider in providers})
        return ",".join(unique_sorted)
