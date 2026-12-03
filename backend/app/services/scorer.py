"""Lead scoring rubric evaluator and confidence normalizer (HOT / WARM / COLD)."""

from dataclasses import dataclass
from datetime import datetime, timezone
import re

from app.models.enums import LeadScore

_URGENT_PATTERN = re.compile(
    r"\b(?:urgent|asap|immediately|this\s+week|expire|expiring|expired|out\s+of\s+credits|"
    r"running\s+out|burning|burn\s+rate|high\s+bill|skyrocketing|deadline)\b",
    re.IGNORECASE,
)
_SPECIFIC_ASK_PATTERN = re.compile(
    r"(?:\$\s?[\d,]+[kKmM]?|\b[\d,]+\s?\$|\b\d+[kKmM]\s+(?:in\s+)?credits?\b|\bgpu\b|\btraining\b|"
    r"\bproduction\b|\bmigration\b|\bmigrating\b|\bactivate\b|\bfounders\s+hub\b|\bseries\s+[abc]\b|\bseed\b)",
    re.IGNORECASE,
)
_STARTUP_CONTEXT_PATTERN = re.compile(
    r"\b(?:startup|saas|founder|co-founder|cto|ceo|team|company|bootstrapped|pre-seed|seed|vc|incubator|accelerator)\b",
    re.IGNORECASE,
)
_WARM_INQUIRY_PATTERN = re.compile(
    r"\b(?:looking\s+for|how\s+(?:to|do\s+i|can\s+we)\s+(?:get|apply)|anyone\s+know|eligible|qualify|"
    r"apply|applying|interested\s+in|recommend|guidance)\b",
    re.IGNORECASE,
)
_VAGUE_OR_INFO_PATTERN = re.compile(
    r"\b(?:just\s+wondering|curious\s+in\s+general|hypothetically|someday|for\s+a\s+blog|writing\s+an\s+article)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ScoreAssessment:
    score: LeadScore
    reason: str
    confidence: int


class LeadScorer:
    """Applies the HOT / WARM / COLD rubric consistently across LLM and fallback paths."""

    DEFAULT_SCORE = LeadScore.WARM

    def score_post(
        self,
        text: str,
        *,
        posted_at: datetime | None = None,
        reference_time: datetime | None = None,
    ) -> ScoreAssessment:
        """Deterministically evaluate a post against the HOT / WARM / COLD rubric."""
        now = reference_time or datetime.now(timezone.utc)
        age_days: int | None = None
        if posted_at is not None:
            aware_posted = (
                posted_at if posted_at.tzinfo is not None else posted_at.replace(tzinfo=timezone.utc)
            )
            age_days = max(0, (now - aware_posted).days)

        has_urgency = bool(_URGENT_PATTERN.search(text))
        has_specific_ask = bool(_SPECIFIC_ASK_PATTERN.search(text))
        has_startup_ctx = bool(_STARTUP_CONTEXT_PATTERN.search(text))
        has_warm_inquiry = bool(_WARM_INQUIRY_PATTERN.search(text))
        is_vague = bool(_VAGUE_OR_INFO_PATTERN.search(text))
        is_old = age_days is not None and age_days > 35
        is_archived = age_days is not None and age_days > 120
        is_recent = age_days is None or age_days <= 21

        # High-signal startup posts up to 120 days remain WARM unless vague or stale >120d
        if is_vague or is_archived or (is_old and not has_urgency and not (has_startup_ctx and has_specific_ask)):
            reasons = []
            if is_vague:
                reasons.append("vague or informational tone")
            if is_old:
                reasons.append(f"older post ({age_days} days ago)")
            if not reasons:
                reasons.append("low urgency and no concrete timeline")
            return ScoreAssessment(
                score=LeadScore.COLD,
                reason="Classified COLD due to " + " and ".join(reasons) + ".",
                confidence=62 if is_old else 58,
            )

        if is_recent and (has_urgency or (has_specific_ask and has_startup_ctx)):
            signals: list[str] = []
            if has_urgency:
                signals.append("urgent credit need or expiry")
            if has_specific_ask:
                signals.append("specific workload/credit ask")
            if has_startup_ctx:
                signals.append("active startup/business context")
            if age_days is not None:
                signals.append(f"recent post ({age_days}d ago)")
            conf = 86 + (6 if has_urgency and has_specific_ask else 0)
            return ScoreAssessment(
                score=LeadScore.HOT,
                reason="Classified HOT: " + ", ".join(signals) + ".",
                confidence=min(98, conf),
            )

        if has_warm_inquiry or has_startup_ctx or has_specific_ask:
            signals = []
            if has_warm_inquiry:
                signals.append("active inquiry about cloud credit programs")
            if has_startup_ctx:
                signals.append("startup context")
            if has_specific_ask:
                signals.append("workload mention without urgent deadline")
            return ScoreAssessment(
                score=LeadScore.WARM,
                reason="Classified WARM: " + ", ".join(signals) + ".",
                confidence=78,
            )

        return ScoreAssessment(
            score=LeadScore.COLD,
            reason="Classified COLD: loosely related mention with no concrete credit ask.",
            confidence=55,
        )

    def normalize_assessment(
        self,
        *,
        score: LeadScore,
        confidence: int,
        reason: str | None,
        text: str,
        posted_at: datetime | None = None,
    ) -> ScoreAssessment:
        """Clamp confidence and ensure score rationale is always populated."""
        clamped_conf = max(0, min(100, int(confidence)))
        cleaned_reason = (reason or "").strip()
        if not cleaned_reason:
            cleaned_reason = self.score_post(text, posted_at=posted_at).reason
        return ScoreAssessment(score=score, reason=cleaned_reason, confidence=clamped_conf)
