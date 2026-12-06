"""Two-stage intent detection: Stage 1 rule-based pre-filter + Stage 2 LLM confirmation."""

from collections.abc import Sequence
import re

from pydantic import BaseModel, Field

from app.models.keyword import Keyword
from app.services.keyword_engine import KeywordEngine

INTENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("need", re.compile(r"\b(?:need|needing|needs)\b", re.IGNORECASE)),
    ("looking for", re.compile(r"\blooking\s+for\b", re.IGNORECASE)),
    ("how to get", re.compile(r"\bhow\s+(?:to|do\s+(?:i|we)|can\s+(?:i|we))\s+(?:get|obtain|secure|receive)\b", re.IGNORECASE)),
    ("anyone know", re.compile(r"\b(?:anyone|anybody|does\s+anyone)\s+know\b", re.IGNORECASE)),
    ("apply", re.compile(r"\b(?:apply|applying|application)\b", re.IGNORECASE)),
    ("eligible", re.compile(r"\b(?:eligible|eligibility|qualify|qualifying)\b", re.IGNORECASE)),
    ("credits expire", re.compile(r"\bcredits?\s+(?:expire|expiring|expired|about\s+to\s+expire)\b", re.IGNORECASE)),
    ("out of credits", re.compile(r"\bout\s+of\s+(?:free\s+|cloud\s+|aws\s+|gcp\s+|azure\s+)?credits?\b", re.IGNORECASE)),
    ("running out of credits", re.compile(r"\b(?:running\s+out\s+of\s+(?:free\s+|cloud\s+|aws\s+|gcp\s+|azure\s+)?credits?|credits?\s+(?:running\s+out|low|ending|exhausted|depleted))\b", re.IGNORECASE)),
    ("free credits", re.compile(r"\bfree\s+(?:cloud\s+|aws\s+|gcp\s+|azure\s+)?credits?\b", re.IGNORECASE)),
    ("startup program", re.compile(r"\bstartup\s+program\b", re.IGNORECASE)),
    ("seeking", re.compile(r"\b(?:seeking|searching\s+for|trying\s+to\s+get|help\s+getting|where\s+can\s+(?:i|we))\b", re.IGNORECASE)),
    ("cloud bill", re.compile(r"\b(?:cloud\s+bill|aws\s+bill|burning\s+through|gpu\s+(?:cost|costs|training))\b", re.IGNORECASE)),
    ("acquire or manage credits", re.compile(r"\b(?:acquire|govern|redeem|claim|upgrade|upgrading|unlock|maximize|secure)\b", re.IGNORECASE)),
    ("startup or accelerator", re.compile(r"\b(?:opened\s+applications|applications?\s+open|accelerator|raised?|raising|bootstrapped|founders?\s+hub|moved\s+from|starting\s+your\s+own|indie\s+hacker)\b", re.IGNORECASE)),
    ("account or quota or billing", re.compile(r"\b(?:free[\s-]tier|new\s+account|spend\s+limit|quotas?|billing|pay-as-you-go|payment\s+threshold|support\s+case|account\s+suspended)\b", re.IGNORECASE)),
    ("credit incentive amount", re.compile(r"\$\s?\d+[kKmM]?(?:,\d{3})*\s+(?:in\s+)?(?:aws|gcp|google\s+cloud|azure|cloud)?\s*credits?\b", re.IGNORECASE)),
    ("buyer question", re.compile(r"\b(?:what\s+can\s+(?:a|we|i)|should\s+(?:i|we)|any\s+(?:tips|advice|suggestions?|recommendations?)|feedback\s+on)\b", re.IGNORECASE)),
    ("help or troubleshooting", re.compile(r"\b(?:need\s+help|please\s+help|can'?t\s+verify|not\s+approved|wasn'?t\s+approved|appeal\s+filed|suspended|unassigned|safe\s+to\s+host|collaborate|colloborate)\b", re.IGNORECASE)),
)

_NON_POST_URL_RE = re.compile(
    r"(?:"
    r"linkedin\.com/(?:in|pub|company|jobs|school)/|"
    r"quora\.com/(?:profile|topic)/|"
    r"reddit\.com/(?:user|u)/[^/]+/?$"
    r")",
    re.IGNORECASE,
)

_PROFILE_BIO_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:professional\s+profile|open\s+to\s+work|ex[-\s]+intern|final\s+year.*student)\b", re.IGNORECASE),
    re.compile(r"\b(?:analyst|engineer|developer|consultant|intern|manager|architect|specialist|student|graduate)\b[^.\n]{0,70}@\s*[A-Z]", re.IGNORECASE),
)


def is_profile_or_non_post(url: str | None, text: str | None) -> bool:
    """Return True if URL or snippet represents a user/company profile rather than an actual post."""
    raw_url = (url or "").strip()
    if raw_url and _NON_POST_URL_RE.search(raw_url):
        return True
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    for pat in _PROFILE_BIO_PATTERNS:
        if pat.search(cleaned):
            return True
    first_line = cleaned.splitlines()[0].strip()
    if re.match(r"^.{2,90}\s+[-–]\s+.{2,100}\s*\|\s*.+\|", first_line) and first_line.count("|") >= 2:
        return True
    return False


_SPAM_EXCLUSIONS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:we\s+sell|selling\s+(?:aws|gcp|azure|cloud)\s+(?:accounts?|credits?|vouchers?))\b", re.IGNORECASE),
    re.compile(r"\b(?:buy\s+(?:aws|gcp|azure|cloud)\s+(?:accounts?|credits?)|get\s+instant\s+access)\b", re.IGNORECASE),
    re.compile(r"\b(?:click\s+my\s+referral\s+link|use\s+my\s+promo\s+code\s+to\s+buy)\b", re.IGNORECASE),
    re.compile(r"\b(?:coupon\s+code|voucher\s+generator|cracked\s+account|account\s+for\s+sale)\b", re.IGNORECASE),
)


class Stage1FilterResult(BaseModel):
    passed: bool
    keyword_matched: str | None = None
    matched_patterns: list[str] = Field(default_factory=list)
    rejection_reason: str | None = None


class IntentFilter:
    """Two-stage intent filter that discards irrelevant posts before invoking the LLM."""

    def __init__(self, keyword_engine: KeywordEngine | None = None) -> None:
        self.keyword_engine = keyword_engine or KeywordEngine()

    def match_intent_patterns(self, text: str) -> list[str]:
        """Return all buyer-intent pattern labels matched in the given post text."""
        if not text:
            return []
        return [label for label, pattern in INTENT_PATTERNS if pattern.search(text)]

    def evaluate_stage1(
        self, text: str, active_keywords: Sequence[Keyword | str]
    ) -> Stage1FilterResult:
        """Stage 1 cheap rule-based pre-filter: keyword match + intent pattern match."""
        if not text or not text.strip():
            return Stage1FilterResult(passed=False, rejection_reason="empty_post")

        if is_profile_or_non_post(None, text):
            return Stage1FilterResult(passed=False, rejection_reason="profile_not_post")

        for spam_pattern in _SPAM_EXCLUSIONS:
            if spam_pattern.search(text):
                return Stage1FilterResult(passed=False, rejection_reason="promotional_spam")

        keyword_matched = self.keyword_engine.match(text, active_keywords)
        if not keyword_matched:
            return Stage1FilterResult(passed=False, rejection_reason="no_keyword_match")

        matched_patterns = self.match_intent_patterns(text)
        if not matched_patterns:
            return Stage1FilterResult(
                passed=False,
                keyword_matched=keyword_matched,
                rejection_reason="no_intent_pattern_match",
            )

        return Stage1FilterResult(
            passed=True,
            keyword_matched=keyword_matched,
            matched_patterns=matched_patterns,
        )

    def has_candidate_intent(self, text: str, active_keywords: Sequence[Keyword | str] = ()) -> bool:
        """Convenience boolean check for Stage 1 rule-based intent."""
        if not active_keywords:
            return bool(self.match_intent_patterns(text))
        return self.evaluate_stage1(text, active_keywords).passed

    @staticmethod
    def confirm_stage2(is_relevant_lead: bool) -> bool:
        """Stage 2 confirmation based on structured LLM classification."""
        return bool(is_relevant_lead)
