"""Two-stage intent detection: Stage 1 rule-based pre-filter + Stage 2 LLM confirmation."""

from collections.abc import Sequence
import re

from pydantic import BaseModel, Field

from app.crawlers.base import is_profile_or_non_post
from app.models.keyword import Keyword
from app.services.keyword_engine import KeywordEngine

INTENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("need", re.compile(r"\b(?:need|needing|needs|in\s+need\s+of|desperately\s+need)\b", re.IGNORECASE)),
    ("looking for", re.compile(r"\b(?:looking\s+for|looking\s+to\s+(?:get|apply|find|secure)|trying\s+to\s+find|in\s+search\s+of)\b", re.IGNORECASE)),
    ("how to get", re.compile(r"\b(?:how\s+(?:to|do\s+(?:i|we)|can\s+(?:i|we)|could\s+(?:i|we)|would\s+(?:i|we))\s+(?:get|obtain|secure|receive|apply|qualify|find)|(?:any\s+way|is\s+there\s+a\s+way)\s+to\s+(?:get|obtain|apply))\b", re.IGNORECASE)),
    ("anyone know", re.compile(r"\b(?:anyone|anybody|does\s+anyone)\s+know\b", re.IGNORECASE)),
    ("apply", re.compile(r"\b(?:apply|applying|application|reapply)\b", re.IGNORECASE)),
    ("eligible", re.compile(r"\b(?:eligible|eligibility|qualify|qualifying)\b", re.IGNORECASE)),
    ("credits expire", re.compile(r"\bcredits?\s+(?:expire|expiring|expired|about\s+to\s+expire|running\s+low)\b", re.IGNORECASE)),
    ("out of credits", re.compile(r"\bout\s+of\s+(?:free\s+|cloud\s+|aws\s+|gcp\s+|azure\s+)?credits?\b", re.IGNORECASE)),
    ("running out of credits", re.compile(r"\b(?:running\s+out\s+of\s+(?:free\s+|cloud\s+|aws\s+|gcp\s+|azure\s+)?credits?|credits?\s+(?:running\s+out|low|ending|exhausted|depleted))\b", re.IGNORECASE)),
    ("free credits", re.compile(r"\bfree\s+(?:cloud\s+|aws\s+|gcp\s+|azure\s+)?credits?\b", re.IGNORECASE)),
    ("startup program", re.compile(r"\bstartup\s+program\b", re.IGNORECASE)),
    ("seeking", re.compile(r"\b(?:seeking|searching\s+for|trying\s+to\s+get|trying\s+to\s+apply|help\s+getting|where\s+(?:can|do)\s+(?:i|we)|want(?:ing)?\s+to\s+get|hoping\s+to\s+get)\b", re.IGNORECASE)),
    ("cloud bill", re.compile(r"\b(?:(?:our|my)\s+(?:cloud|aws|gcp|azure)\s+bill|burning\s+through|gpu\s+(?:cost|costs|training))\b", re.IGNORECASE)),
    ("buyer question", re.compile(r"\b(?:what\s+can\s+(?:we|i)|should\s+(?:i|we)|where\s+(?:can|should)\s+(?:i|we)|any\s+(?:tips|advice|suggestions?|recommendations?)\s+(?:on|for)\s+(?:getting|applying|finding))\b", re.IGNORECASE)),
    ("asking or requesting", re.compile(r"\b(?:spare|unused|extra|requesting|want(?:ing)?\s+to\s+(?:apply|claim|request)|is\s+it\s+possible\s+to\s+(?:get|apply)|where\s+(?:to|do\s+(?:i|we))\s+(?:apply|get|find)|how\s+(?:to|do\s+(?:i|we)|can\s+(?:i|we))\s+apply|anyone\s+(?:have|has|got)\s+(?:extra|spare|unused)?\s*credits?)\b", re.IGNORECASE)),
    ("help or troubleshooting", re.compile(r"\b(?:need\s+help|please\s+help|can'?t\s+verify|not\s+approved|wasn'?t\s+approved|rejected|declined|denied|appeal\s+filed)\b", re.IGNORECASE)),
)

_SPAM_EXCLUSIONS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:we\s+sell|selling\s+(?:a\s+|an\s+|up\s+to\s+)?\$?\d*[.,]?\d*[kKmM]?\s*(?:aws|gcp|azure|cloud)\s+(?:accounts?|credits?|vouchers?)|"
        r"selling\s+\$\d+[kKmM]?\b|at\s+negotiable\s+rate)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:buy\s+(?:aws|gcp|azure|cloud)\s+(?:accounts?|credits?)|get\s+instant\s+access)\b", re.IGNORECASE),
    re.compile(r"\b(?:click\s+my\s+referral\s+link|use\s+my\s+promo\s+code\s+to\s+buy)\b", re.IGNORECASE),
    re.compile(r"\b(?:coupon\s+code|voucher\s+generator|cracked\s+account|account\s+for\s+sale|dm\s+(?:me\s+)?for\s+(?:cheap|discounted)\s+credits?)\b", re.IGNORECASE),
    re.compile(r"\b(?:we\s+(?:are|re)\s+hiring|#hiring|apply\s+now\s+for\s+(?:job|role|internship))\b", re.IGNORECASE),
)

# Reject posts where the author is suggesting, advising, explaining, offering,
# announcing, or telling OTHERS how to get cloud credits rather than seeking them.
_ADVICE_OR_OFFER_EXCLUSIONS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:you\s+(?:should|can|could|might\s+want\s+to|ought\s+to|may\s+be\s+able\s+to)\s+"
        r"(?:apply|try|use|get|claim|redeem|check\s+out|sign\s+up|reach\s+out|look\s+into))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:i\s+(?:would\s+)?(?:recommend|suggest|advise)|would\s+(?:recommend|suggest)|"
        r"my\s+(?:recommendation|suggestion|advice)\s+(?:is|would\s+be))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:have\s+you\s+(?:tried|looked\s+into|applied|considered|checked)|"
        r"try\s+applying\s+(?:to|for)|"
        r"try\s+(?:aws\s+activate|google\s+for\s+startups|azure\s+founders?\s+hub|microsoft\s+for\s+startups)|"
        r"check\s+out\s+(?:aws\s+activate|founders?\s+hub|google\s+for\s+startups|microsoft\s+for\s+startups)|"
        r"best\s+(?:way|option|place)\s+to\s+get\s+(?:free\s+)?(?:cloud|aws|gcp|azure)?\s*credits?\s+(?:is|are))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:if\s+(?:you|your\s+(?:startup|team|company))\s+(?:need|needs|want|wants|are\s+looking\s+for)\s+"
        r"(?:free\s+|startup\s+)?(?:cloud|aws|gcp|azure)?\s*credits?|"
        r"for\s+(?:startups|founders|teams|those)\s+(?:looking\s+for|needing|seeking)\s+"
        r"(?:free\s+|startup\s+)?(?:cloud|aws|gcp|azure)?\s*credits?|"
        r"(?:startups|founders|teams|builders|developers)\s+(?:can|could|should)\s+"
        r"(?:get|apply|claim|receive|obtain|unlock|qualify)|"
        r"they\s+(?:give|offer|provide)\s+(?:up\s+to\s+)?\$?\d+)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:here(?:'s|\s+is)\s+(?:a|my|the)\s+(?:guide|article|blog|tutorial|breakdown|list|walkthrough|playbook|post\s+on)|"
        r"here(?:'s|\s+is)\s+how\s+(?:to|you\s+can|startups\s+can)\s+(?:get|apply|claim|qualify|unlock)|"
        r"step[\s-]by[\s-]step\s+guide|complete\s+guide\s+to|ultimate\s+guide\s+to|"
        r"\d+\s+(?:ways|tips|steps|programs)\s+(?:to|for)\s+(?:get|getting|claim|unlock|secure)|"
        r"how\s+(?:it|aws\s+activate|founders?\s+hub|google\s+for\s+startups)\s+works\b|"
        r"pro\s+tip\s*:|quick\s+tip\s*:|tip\s+for\s+(?:startups|founders)\b|"
        r"to\s+get\s+(?:free\s+)?(?:cloud|aws|gcp|azure)?\s*credits?,?\s+(?:you\s+(?:need|should|must|can)|first|start\s+by|visit|sign\s+up|apply))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:we\s+(?:offer|provide|give|issue|help\s+(?:you|startups)\s+(?:get|apply|secure))|"
        r"our\s+(?:accelerator|incubator|program|fund|vc)\s+(?:offers|provides|gives)|"
        r"apply\s+(?:now|today|here)\s+(?:to|for)|applications?\s+(?:are\s+)?open|opened\s+applications|"
        r"dm\s+me\s+(?:if\s+you|for\s+(?:aws|gcp|azure|cloud|free)?\s*credits?)|"
        r"comment\s+(?:below|interested)\b|grab\s+your\s+credits?|"
        r"(?:we\s+)?just\s+(?:got(?!\s+(?:rejected|denied|declined)\b)|received|secured|unlocked|won|were\s+approved\s+for)\s+\$?\d|"
        r"(?:thrilled|excited|proud|happy)\s+to\s+(?:share|announce)\b)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:apply|get|claim|unlock|grab|redeem|check\s+out|sign\s+up|try)\s+"
        r"(?:for\s+)?(?:up\s+to\s+)?(?:\$\d|free\s+|aws\s+|gcp\s+|azure\s+|cloud\s+).*credits?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:\d+\+?\s+free\s+credits|software\s+perks\s+for|so\s+you\s+don'?t\s+have\s+to|"
        r"i\s+(?:collected|compiled|curated|gathered)\s+\$?\d+(?:[.,]\d+)?[kKmMbB]?\+?|what\s+it\s+is,\s+what\s+it'?s|"
        r"what\s+to\s+know\s+before\s+you\s+try|i'?d\s+(?:actually\s+)?recommend\s+to\s+people|"
        r"list\s+of\s+(?:free\s+|startup\s+)?(?:cloud\s+)?credits|ways\s+startups\s+can\s+get|"
        r"steps\s+to\s+apply|tutorial\s+(?:on|for)\s+(?:getting|applying)|"
        r"i\s+(?:made|created|launched|built)\s+(?:a|an)\s+(?:free\s+|open[\s-]source\s+)?(?:resource|directory|list|tool|database)|"
        r"i\s+built\s+(?:a|an)\s+(?:free|open[\s-]source)|"
        r"if\s+you(?:'re|\s+are)\s+a\s+university\s+student|microsoft\s+offers\s+\$?\d+|official\s+offer\s*:|"
        r"(?:thanks\s+to\s+aws\s+startups|selected\s+for\s+the\s+aws\s+activate\s+program))\b",
        re.IGNORECASE,
    ),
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

        for advice_pattern in _ADVICE_OR_OFFER_EXCLUSIONS:
            if advice_pattern.search(text):
                return Stage1FilterResult(
                    passed=False,
                    keyword_matched=keyword_matched,
                    rejection_reason="suggestion_or_advice_not_buyer",
                )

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

    @staticmethod
    def is_advice_or_offer(text: str | None) -> bool:
        """Return True if text advises, promotes, offers, or shares a resource rather than seeking credits."""
        if not text:
            return False
        return any(p.search(text) for p in (*_SPAM_EXCLUSIONS, *_ADVICE_OR_OFFER_EXCLUSIONS))

    def has_candidate_intent(self, text: str, active_keywords: Sequence[Keyword | str] = ()) -> bool:
        """Convenience boolean check for Stage 1 rule-based intent."""
        if not active_keywords:
            if self.is_advice_or_offer(text):
                return False
            return bool(self.match_intent_patterns(text))
        return self.evaluate_stage1(text, active_keywords).passed

    @staticmethod
    def confirm_stage2(is_relevant_lead: bool) -> bool:
        """Stage 2 confirmation based on structured LLM classification."""
        return bool(is_relevant_lead)
