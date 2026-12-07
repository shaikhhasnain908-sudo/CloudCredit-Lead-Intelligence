"""Pipeline orchestrator: intent filter -> dedupe -> AI extraction/scoring -> DB persistence."""

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
import logging

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.crawlers.base import RawPost, is_profile_or_non_post, is_valid_post_url_for_platform
from app.db.session import get_session_factory
from app.models.enums import LeadStatus, Platform
from app.models.keyword import Keyword
from app.models.lead import Lead
from app.services.ai_extractor import AIExtractionError, AILeadExtractor
from app.services.dedupe import LeadDeduplicator
from app.services.intent_filter import IntentFilter
from app.services.keyword_engine import KeywordEngine

logger = logging.getLogger(__name__)


class PipelineResult(BaseModel):
    """Structured telemetry returned after processing a batch of raw posts."""

    platform: Platform
    fetched: int
    filtered_out: int
    duplicates: int
    created: int
    dropped_old: int = 0
    errors: int = 0
    last_error: str | None = None

    @property
    def duplicates_skipped(self) -> int:
        return self.duplicates


async def process_raw_posts(
    raw_posts: Sequence[RawPost],
    platform: Platform | str,
    *,
    db: Session | None = None,
    keywords: Sequence[Keyword] | None = None,
    intent_filter: IntentFilter | None = None,
    deduplicator: LeadDeduplicator | None = None,
    extractor: AILeadExtractor | None = None,
    max_post_age_hours: float | None = None,
    enforce_window: bool = True,
) -> PipelineResult:
    """Process raw social posts end-to-end and persist qualifying unique leads.

    Pipeline stages:
    1. Load active keywords for the target platform from DB.
    2. Posts-only & rolling 24h window guard (discards missing/old dates, comments, profiles).
    3. Stage 1 rule-based intent pre-filter (discards noise before LLM).
    4. Deduplication by normalized source_url and SHA-256 content_hash.
    5. Stage 2 AI extraction, scoring, and multi-cloud classification.
    6. Persist unique leads to the leads table.
    """
    target_platform = platform if isinstance(platform, Platform) else Platform(platform.upper())
    owns_session = db is None
    session = db if db is not None else get_session_factory()()

    filter_svc = intent_filter or IntentFilter()
    dedupe_svc = deduplicator or LeadDeduplicator()
    extractor_svc = extractor or AILeadExtractor()
    effective_window_hours = (
        max_post_age_hours
        if max_post_age_hours is not None
        else (float(get_settings().LEAD_WINDOW_HOURS) if enforce_window else None)
    )

    fetched = len(raw_posts)
    filtered_out = 0
    dropped_old = 0
    dropped_missing_date = 0
    dropped_expired = 0
    dropped_non_post = 0
    duplicates = 0
    created = 0
    errors = 0
    last_error: str | None = None

    seen_urls: set[str] = set()
    seen_hashes: set[str] = set()

    try:
        active_keywords = (
            list(keywords)
            if keywords is not None
            else KeywordEngine.get_active_keywords(session, platform=target_platform)
        )

        for post in raw_posts:
            post_platform = post.platform or target_platform

            if (
                post.metadata.get("kind") == "comment"
                or is_profile_or_non_post(post.url, post.text)
                or (
                    enforce_window
                    and not post.url.startswith("https://news.google.com/")
                    and not is_valid_post_url_for_platform(post_platform, post.url)
                )
            ):
                filtered_out += 1
                dropped_non_post += 1
                continue

            if effective_window_hours is not None:
                if post.posted_at is None:
                    filtered_out += 1
                    dropped_old += 1
                    dropped_missing_date += 1
                    continue
                aware_dt = (
                    post.posted_at
                    if post.posted_at.tzinfo is not None
                    else post.posted_at.replace(tzinfo=timezone.utc)
                )
                if (datetime.now(timezone.utc) - aware_dt) > timedelta(hours=effective_window_hours):
                    filtered_out += 1
                    dropped_old += 1
                    dropped_expired += 1
                    continue

            # Stage 1: rule-based keyword + buyer intent pre-filter
            stage1 = filter_svc.evaluate_stage1(post.text, active_keywords)
            if not stage1.passed:
                filtered_out += 1
                continue

            # Deduplicate before calling LLM to save API cost
            norm_url, content_hash = dedupe_svc.prepare_keys(
                post_platform.value, post.url, post.text
            )
            if dedupe_svc.is_duplicate(
                session,
                source_url=norm_url,
                content_hash=content_hash,
                seen_urls=seen_urls,
                seen_hashes=seen_hashes,
            ):
                duplicates += 1
                continue

            # Stage 2: AI extraction, scoring & cloud classification
            try:
                extracted = await extractor_svc.extract(
                    post, keyword_matched=stage1.keyword_matched
                )
            except AIExtractionError as exc:
                errors += 1
                last_error = str(exc)
                logger.error(
                    "AI extraction failed for post",
                    extra={"url": norm_url, "error": last_error},
                )
                continue

            if not filter_svc.confirm_stage2(extracted.output.is_relevant_lead):
                filtered_out += 1
                continue

            now = datetime.now(timezone.utc)
            seed_status = str(post.metadata.get("seed_status") or LeadStatus.NEW.value)
            if seed_status not in {s.value for s in LeadStatus}:
                seed_status = LeadStatus.NEW.value

            date_found = post.metadata.get("seed_date_found")
            if not isinstance(date_found, datetime):
                date_found = now

            lead = Lead(
                platform=post_platform.value,
                source_url=norm_url,
                content_hash=content_hash,
                author_name=extracted.output.name,
                author_handle=post.author_handle,
                company=extracted.output.company,
                post_text=post.text,
                post_summary=extracted.output.post_summary,
                requirement=extracted.output.requirement,
                cloud_provider=extracted.canonical_cloud_provider,
                cloud_providers=[p.value for p in extracted.output.cloud_providers],
                score=extracted.output.score.value,
                score_reason=extracted.output.score_reason,
                confidence=extracted.output.confidence,
                keyword_matched=stage1.keyword_matched,
                status=seed_status,
                raw_llm_output=extracted.raw_llm_output,
                date_posted=post.posted_at,
                date_found=date_found,
            )
            session.add(lead)
            session.flush()

            seen_urls.add(norm_url)
            seen_hashes.add(content_hash)
            created += 1

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()

    result = PipelineResult(
        platform=target_platform,
        fetched=fetched,
        filtered_out=filtered_out,
        duplicates=duplicates,
        created=created,
        dropped_old=dropped_old,
        errors=errors,
        last_error=last_error,
    )
    logger.info(
        "Processed raw posts batch",
        extra={
            "pipeline_result": result.model_dump(mode="json"),
            "dropped_missing_date": dropped_missing_date,
            "dropped_expired_window": dropped_expired,
            "dropped_non_post": dropped_non_post,
        },
    )
    return result
