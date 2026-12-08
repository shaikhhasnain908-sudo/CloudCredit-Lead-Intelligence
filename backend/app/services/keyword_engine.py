"""Database-backed keyword management and variation-aware matching engine."""

from collections.abc import Sequence
import logging
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.enums import Platform
from app.models.keyword import Keyword
from app.schemas.keyword import KeywordCreate, KeywordUpdate

logger = logging.getLogger(__name__)

DEFAULT_SEED_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("AWS credits", "AWS"),
    ("AWS startup credits", "AWS"),
    ("AWS Activate program", "AWS"),
    ("AWS Activate", "AWS"),
    ("need AWS credits", "AWS"),
    ("AWS credits rejected", "AWS"),
    ("free cloud credits", "GENERAL"),
    ("how to get free cloud credits", "GENERAL"),
    ("looking for cloud credits", "GENERAL"),
    ("Google Cloud credits", "GCP"),
    ("GCP credits", "GCP"),
    ("startup credits GCP", "GCP"),
    ("Microsoft Azure credits", "AZURE"),
    ("Azure credits", "AZURE"),
    ("Microsoft for Startups credits", "AZURE"),
    ("Azure Founders Hub credits", "AZURE"),
    ("cloud infrastructure support", "GENERAL"),
    ("cloud credits startup", "GENERAL"),
)

EXTRA_QUERY_VARIATIONS: tuple[str, ...] = (
    "need AWS credits",
    "looking for AWS credits",
    "AWS Activate application",
    "AWS credits rejected",
    "startup credits GCP",
    "need GCP credits",
    "Azure Founders Hub credits",
    "looking for Azure credits",
    "looking for cloud credits",
    "running out of AWS credits",
)

_TOKEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "credit": ("credit", "credits"),
    "credits": ("credit", "credits"),
    "startup": ("startup", "startups", "start-up", "start-ups"),
    "startups": ("startup", "startups", "start-up", "start-ups"),
    "aws": ("aws", "amazon web services"),
    "gcp": ("gcp", "google cloud", "google cloud platform"),
    "azure": ("azure", "microsoft azure"),
    "free": ("free", "complimentary", "no-cost"),
}


def _normalize_text(text: str) -> str:
    """Normalize punctuation/hyphens into single spaces while preserving alphanumeric tokens."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _build_keyword_regex(term: str) -> re.Pattern[str]:
    """Build a boundary-safe regex allowing separators, pluralization, and common variations."""
    tokens = [t for t in _normalize_text(term).split() if t]
    if not tokens:
        return re.compile(r"a^")

    parts: list[str] = []
    for token in tokens:
        options = _TOKEN_SYNONYMS.get(token)
        if options:
            alt = "|".join(re.escape(opt) for opt in options)
            parts.append(f"(?:{alt})")
        elif len(token) > 3 and token.endswith("s"):
            stem = re.escape(token[:-1])
            parts.append(f"{stem}s?")
        else:
            parts.append(f"{re.escape(token)}s?")

    # Allow 0-2 filler words between keyword tokens (e.g. "GCP startup credits" matches "GCP credits")
    gap = r"(?:\s+(?:\w+\s+){0,2})?"
    if len(parts) == 1:
        pattern = rf"\b{parts[0]}\b"
    else:
        joined = r"\b" + gap.join(parts) + r"\b"
        pattern = joined
    return re.compile(pattern, flags=re.IGNORECASE)


class KeywordEngine:
    """Manages persisted keywords and matches posts against active terms."""

    @staticmethod
    def seed_defaults(db: Session) -> int:
        """Seed default cloud-credit keywords on first run when table is empty."""
        existing_count = db.scalar(select(func.count()).select_from(Keyword)) or 0
        if existing_count > 0:
            return 0

        created = 0
        for term, cloud_tag in DEFAULT_SEED_KEYWORDS:
            db.add(
                Keyword(
                    term=term,
                    platform_scope=["ALL"],
                    cloud_tag=cloud_tag,
                    is_active=True,
                )
            )
            created += 1
        db.commit()
        logger.info("Seeded default keywords", extra={"count": created})
        return created

    @staticmethod
    def ensure_prd_keywords(db: Session) -> int:
        """Idempotently add any missing PRD default keywords into an existing database."""
        existing_lower = {
            t.strip().lower() for t in db.scalars(select(Keyword.term)).all()
        }
        created = 0
        for term, cloud_tag in DEFAULT_SEED_KEYWORDS:
            if term.lower() in existing_lower:
                continue
            db.add(
                Keyword(
                    term=term,
                    platform_scope=["ALL"],
                    cloud_tag=cloud_tag,
                    is_active=True,
                )
            )
            existing_lower.add(term.lower())
            created += 1
        if created:
            db.commit()
            logger.info("Added missing PRD keywords", extra={"count": created})
        return created

    @staticmethod
    def list_keywords(
        db: Session,
        *,
        platform: Platform | None = None,
        active_only: bool = False,
    ) -> list[Keyword]:
        """List keywords from DB with optional active and platform scope filtering."""
        stmt = select(Keyword).order_by(Keyword.id.asc())
        if active_only:
            stmt = stmt.where(Keyword.is_active.is_(True))
        rows = list(db.scalars(stmt).all())
        if platform is None:
            return rows
        target = platform.value
        return [
            kw
            for kw in rows
            if "ALL" in (kw.platform_scope or ["ALL"]) or target in (kw.platform_scope or [])
        ]

    @staticmethod
    def get_active_keywords(db: Session, platform: Platform | None = None) -> list[Keyword]:
        """Read active keywords fresh from the DB for a crawler run."""
        return KeywordEngine.list_keywords(db, platform=platform, active_only=True)

    @staticmethod
    def create_keyword(db: Session, payload: KeywordCreate) -> Keyword:
        existing = db.scalar(
            select(Keyword).where(func.lower(Keyword.term) == payload.term.lower())
        )
        if existing is not None:
            raise ConflictError(f"Keyword '{payload.term}' already exists")

        keyword = Keyword(
            term=payload.term,
            platform_scope=payload.platform_scope,
            cloud_tag=payload.cloud_tag,
            is_active=payload.is_active,
        )
        db.add(keyword)
        db.commit()
        db.refresh(keyword)
        return keyword

    @staticmethod
    def update_keyword(db: Session, keyword_id: int, payload: KeywordUpdate) -> Keyword:
        keyword = db.get(Keyword, keyword_id)
        if keyword is None:
            raise NotFoundError(f"Keyword {keyword_id} not found")

        if payload.term is not None and payload.term.lower() != keyword.term.lower():
            duplicate = db.scalar(
                select(Keyword).where(
                    func.lower(Keyword.term) == payload.term.lower(),
                    Keyword.id != keyword_id,
                )
            )
            if duplicate is not None:
                raise ConflictError(f"Keyword '{payload.term}' already exists")
            keyword.term = payload.term

        if payload.platform_scope is not None:
            keyword.platform_scope = payload.platform_scope
        if payload.cloud_tag is not None:
            keyword.cloud_tag = payload.cloud_tag
        if payload.is_active is not None:
            keyword.is_active = payload.is_active

        db.commit()
        db.refresh(keyword)
        return keyword

    @staticmethod
    def delete_keyword(db: Session, keyword_id: int) -> None:
        keyword = db.get(Keyword, keyword_id)
        if keyword is None:
            raise NotFoundError(f"Keyword {keyword_id} not found")
        db.delete(keyword)
        db.commit()

    def match(self, text: str, keywords: Sequence[Keyword | str]) -> str | None:
        """Return the first matching keyword term (case-insensitive with variations)."""
        if not text or not text.strip():
            return None

        normalized_text = _normalize_text(text)
        # Prefer more specific (longer) keyword phrases before shorter ones
        ordered = sorted(
            keywords,
            key=lambda kw: len(kw.term if isinstance(kw, Keyword) else kw),
            reverse=True,
        )
        for item in ordered:
            if isinstance(item, Keyword):
                if not item.is_active:
                    continue
                term = item.term
            else:
                term = item

            if term.lower() in text.lower():
                return term

            norm_term = _normalize_text(term)
            if norm_term and re.search(rf"\b{re.escape(norm_term)}\b", normalized_text):
                return term

            if _build_keyword_regex(term).search(normalized_text):
                return term

            # Allow proximity matching (e.g., "credits on AWS", "Amazon Web Services (AWS) credits", "Google ... startups")
            tokens = [t for t in _normalize_text(term).split() if t]
            if len(tokens) == 2:
                first_opts = "|".join(re.escape(o) for o in _TOKEN_SYNONYMS.get(tokens[0], (tokens[0] + "s?", tokens[0])))
                second_opts = "|".join(re.escape(o) for o in _TOKEN_SYNONYMS.get(tokens[1], (tokens[1] + "s?", tokens[1])))
                forward_rx = re.compile(
                    rf"\b(?:{first_opts})\s+(?:\w+\s+){{0,8}}(?:{second_opts})\b",
                    flags=re.IGNORECASE,
                )
                reversed_rx = re.compile(
                    rf"\b(?:{second_opts})\s+(?:\w+\s+){{0,8}}(?:{first_opts})\b",
                    flags=re.IGNORECASE,
                )
                if forward_rx.search(normalized_text) or reversed_rx.search(normalized_text):
                    return term
            elif len(tokens) == 3:
                p0 = "|".join(re.escape(o) for o in _TOKEN_SYNONYMS.get(tokens[0], (tokens[0] + "s?", tokens[0])))
                p1 = "|".join(re.escape(o) for o in _TOKEN_SYNONYMS.get(tokens[1], (tokens[1] + "s?", tokens[1])))
                p2 = "|".join(re.escape(o) for o in _TOKEN_SYNONYMS.get(tokens[2], (tokens[2] + "s?", tokens[2])))
                words = normalized_text.split()
                rx0 = re.compile(rf"^(?:{p0})$", re.IGNORECASE)
                rx1 = re.compile(rf"^(?:{p1})$", re.IGNORECASE)
                rx2 = re.compile(rf"^(?:{p2})$", re.IGNORECASE)
                win_size = 16
                if len(words) <= win_size:
                    if (
                        re.search(rf"\b(?:{p0})\b", normalized_text, re.IGNORECASE)
                        and re.search(rf"\b(?:{p1})\b", normalized_text, re.IGNORECASE)
                        and re.search(rf"\b(?:{p2})\b", normalized_text, re.IGNORECASE)
                    ):
                        return term
                else:
                    for start in range(len(words) - win_size + 1):
                        window = words[start : start + win_size]
                        if (
                            any(rx0.match(w) for w in window)
                            and any(rx1.match(w) for w in window)
                            and any(rx2.match(w) for w in window)
                        ):
                            return term
        return None

    @staticmethod
    def expand_search_queries(base_terms: Sequence[str]) -> list[str]:
        """Combine active DB terms with high-intent buyer query variations without duplicates."""
        ordered: list[str] = []
        seen: set[str] = set()
        for raw in [*base_terms, *EXTRA_QUERY_VARIATIONS]:
            cleaned = raw.strip()
            key = cleaned.lower()
            if cleaned and key not in seen:
                seen.add(key)
                ordered.append(cleaned)
        return ordered

    @staticmethod
    def group_serp_queries(base_terms: Sequence[str]) -> list[str]:
        """Bundle active keywords into high-yield boolean OR queries to conserve SerpAPI quota."""
        default_terms_lower = {term.lower() for term, _ in DEFAULT_SEED_KEYWORDS} | {
            t.lower() for t in EXTRA_QUERY_VARIATIONS
        }
        custom_terms: list[str] = []
        seen_custom: set[str] = set()
        for term in base_terms:
            cleaned = term.strip()
            low = cleaned.lower()
            if cleaned and low not in default_terms_lower and low not in seen_custom:
                seen_custom.add(low)
                custom_terms.append(cleaned)

        grouped: list[str] = [
            '("AWS credits" OR "AWS startup credits" OR "AWS Activate" OR "need AWS credits" OR "AWS credits rejected")',
            '("Google Cloud credits" OR "GCP credits" OR "Azure credits" OR "Founders Hub" OR "Microsoft for Startups")',
            '("looking for" OR "need" OR "anyone know" OR "seeking" OR "rejected") ("AWS credits" OR "Azure credits" OR "GCP credits" OR "cloud credits" OR "AWS Activate")',
        ]
        # Append any user-created custom keywords (in chunks of 4) so custom terms always run too
        for i in range(0, len(custom_terms), 4):
            chunk = custom_terms[i : i + 4]
            grouped.append("(" + " OR ".join(f'"{t}"' for t in chunk) + ")")
        return grouped
