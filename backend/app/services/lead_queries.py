"""Shared server-side filtering, sorting, and statistics queries for leads."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from fastapi import Query
from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.crawler_run import CrawlerRun
from app.models.enums import CloudProvider, LeadScore, LeadStatus, Platform
from app.models.lead import Lead


def parse_filter_datetime(raw: str | None, *, end_of_day: bool = False) -> datetime | None:
    """Parse ISO date ('YYYY-MM-DD') or ISO datetime into UTC-aware datetime."""
    if raw is None or not raw.strip():
        return None
    cleaned = raw.strip()
    if len(cleaned) == 10 and cleaned[4] == "-" and cleaned[7] == "-":
        try:
            parsed_date = date.fromisoformat(cleaned)
        except ValueError as exc:
            raise AppError(f"Invalid date format '{raw}'; expected YYYY-MM-DD or ISO-8601", status_code=422, code="validation_error") from exc
        target_time = time.max if end_of_day else time.min
        return datetime.combine(parsed_date, target_time, tzinfo=timezone.utc)

    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError(f"Invalid datetime format '{raw}'; expected ISO-8601", status_code=422, code="validation_error") from exc

    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class LeadFilterParams:
    q: str | None = None
    platform: Platform | None = None
    keyword: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    cloud_provider: CloudProvider | None = None
    score: LeadScore | None = None
    status: LeadStatus | None = None
    posted_within_hours: int | None = None


def get_lead_filter_params(
    q: str | None = Query(default=None, description="Free-text search across post, summary, requirement, author, company, and keyword"),
    search: str | None = Query(default=None, description="Alias for q"),
    platform: Platform | None = Query(default=None),
    keyword: str | None = Query(default=None),
    date_from: str | None = Query(default=None, description="Filter leads found on or after YYYY-MM-DD or ISO datetime"),
    date_to: str | None = Query(default=None, description="Filter leads found on or before YYYY-MM-DD or ISO datetime"),
    cloud_provider: CloudProvider | None = Query(default=None),
    score: LeadScore | None = Query(default=None),
    status: LeadStatus | None = Query(default=None),
    posted_within_hours: int | None = Query(
        default=None,
        ge=1,
        le=720,
        description="Restrict to posts published or discovered within the last N hours (e.g. 24)",
    ),
) -> LeadFilterParams:
    """FastAPI dependency parsing shared lead filter query parameters."""
    text_query = (q or search or "").strip() or None
    return LeadFilterParams(
        q=text_query,
        platform=platform,
        keyword=keyword.strip() if keyword and keyword.strip() else None,
        date_from=parse_filter_datetime(date_from, end_of_day=False),
        date_to=parse_filter_datetime(date_to, end_of_day=True),
        cloud_provider=cloud_provider,
        score=score,
        status=status,
        posted_within_hours=posted_within_hours,
    )


def apply_lead_filters(stmt: Select[Any], filters: LeadFilterParams) -> Select[Any]:
    """Apply active filters consistently across list, stats, and export queries."""
    if filters.platform is not None:
        stmt = stmt.where(Lead.platform == filters.platform.value)
    if filters.score is not None:
        stmt = stmt.where(Lead.score == filters.score.value)
    if filters.status is not None:
        stmt = stmt.where(Lead.status == filters.status.value)
    if filters.cloud_provider is not None:
        stmt = stmt.where(Lead.cloud_provider.contains(filters.cloud_provider.value))
    if filters.keyword is not None:
        stmt = stmt.where(Lead.keyword_matched.ilike(f"%{filters.keyword}%"))
    if filters.date_from is not None:
        stmt = stmt.where(Lead.date_found >= filters.date_from)
    if filters.date_to is not None:
        stmt = stmt.where(Lead.date_found <= filters.date_to)
    if filters.posted_within_hours is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=filters.posted_within_hours)
        stmt = stmt.where(
            or_(
                Lead.date_posted >= cutoff,
                (Lead.date_posted.is_(None)) & (Lead.date_found >= cutoff),
            )
        )
    if filters.q is not None:
        pattern = f"%{filters.q}%"
        stmt = stmt.where(
            or_(
                Lead.post_text.ilike(pattern),
                Lead.post_summary.ilike(pattern),
                Lead.requirement.ilike(pattern),
                Lead.author_name.ilike(pattern),
                Lead.author_handle.ilike(pattern),
                Lead.company.ilike(pattern),
                Lead.keyword_matched.ilike(pattern),
            )
        )
    return stmt


def apply_lead_sorting(
    stmt: Select[Any],
    *,
    sort_by: str = "date_found",
    sort_order: str = "desc",
) -> Select[Any]:
    """Apply validated column sorting to a Lead query."""
    score_rank = case(
        (Lead.score == LeadScore.HOT.value, 3),
        (Lead.score == LeadScore.WARM.value, 2),
        else_=1,
    )
    sort_columns: dict[str, Any] = {
        "date_found": Lead.date_found,
        "date_posted": Lead.date_posted,
        "created_at": Lead.created_at,
        "confidence": Lead.confidence,
        "platform": Lead.platform,
        "status": Lead.status,
        "score": score_rank,
    }
    col = sort_columns.get(sort_by)
    if col is None:
        raise AppError(
            f"Unsupported sort_by '{sort_by}'. Allowed: {sorted(sort_columns)}",
            status_code=422,
            code="validation_error",
        )
    direction = sort_order.lower()
    if direction == "asc":
        return stmt.order_by(col.asc(), Lead.id.asc())
    return stmt.order_by(col.desc(), Lead.id.desc())


def compute_lead_stats(db: Session, filters: LeadFilterParams) -> dict[str, Any]:
    """Aggregate summary metrics, distributions, daily trends, and top keywords."""
    filtered_stmt = apply_lead_filters(select(Lead), filters)
    leads = list(db.scalars(filtered_stmt).all())

    by_score = {LeadScore.HOT.value: 0, LeadScore.WARM.value: 0, LeadScore.COLD.value: 0}
    by_platform = {p.value: 0 for p in Platform}
    by_cloud = {c.value: 0 for c in CloudProvider}
    by_status = {s.value: 0 for s in LeadStatus}
    keyword_counts: dict[str, int] = {}
    daily_buckets: dict[str, dict[str, int]] = {}

    today_utc = datetime.now(timezone.utc).date()
    today_new_leads = 0

    for lead in leads:
        if lead.score in by_score:
            by_score[lead.score] += 1
        if lead.platform in by_platform:
            by_platform[lead.platform] += 1
        if lead.status in by_status:
            by_status[lead.status] += 1
        for provider in lead.cloud_providers or []:
            if provider in by_cloud:
                by_cloud[provider] += 1
        if lead.keyword_matched:
            keyword_counts[lead.keyword_matched] = keyword_counts.get(lead.keyword_matched, 0) + 1

        if lead.date_found is not None:
            found_dt = (
                lead.date_found
                if lead.date_found.tzinfo is not None
                else lead.date_found.replace(tzinfo=timezone.utc)
            )
            found_day = found_dt.astimezone(timezone.utc).date()
            if found_day == today_utc:
                today_new_leads += 1
            day_key = found_day.isoformat()
            bucket = daily_buckets.setdefault(
                day_key, {"count": 0, "hot": 0, "warm": 0, "cold": 0}
            )
            bucket["count"] += 1
            if lead.score == LeadScore.HOT.value:
                bucket["hot"] += 1
            elif lead.score == LeadScore.WARM.value:
                bucket["warm"] += 1
            elif lead.score == LeadScore.COLD.value:
                bucket["cold"] += 1

    trend_by_day = [
        {"date": day, **daily_buckets[day]} for day in sorted(daily_buckets.keys())
    ]
    top_keywords = [
        {"keyword": kw, "count": cnt}
        for kw, cnt in sorted(keyword_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]

    last_run_row = db.scalar(
        select(CrawlerRun).order_by(CrawlerRun.started_at.desc(), CrawlerRun.id.desc()).limit(1)
    )

    return {
        "total_leads": len(leads),
        "hot_leads": by_score[LeadScore.HOT.value],
        "warm_leads": by_score[LeadScore.WARM.value],
        "cold_leads": by_score[LeadScore.COLD.value],
        "by_platform": by_platform,
        "by_cloud_provider": by_cloud,
        "by_status": by_status,
        "trend_by_day": trend_by_day,
        "top_keywords": top_keywords,
        "today_new_leads": today_new_leads,
        "last_run": last_run_row,
    }
