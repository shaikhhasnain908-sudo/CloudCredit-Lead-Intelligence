"""CLI seed script populating 150+ realistic multi-platform cloud-credit leads in DEMO_MODE.

Usage:
    cd backend
    python -m app.db.seed_leads [--if-empty]
"""

import argparse
import asyncio
from datetime import datetime, timezone
import os

from sqlalchemy import func, select
from sqlalchemy.orm import Session

# Allow running standalone in demo mode even without external LLM API keys
os.environ.setdefault("DEMO_MODE", "true")

from app.core.config import get_settings
from app.crawlers.mock import generate_seed_dataset
from app.db.seed import seed_admin_user, seed_default_crawler_settings, seed_default_keywords
from app.db.session import get_session_factory
from app.models.crawler_run import CrawlerRun
from app.models.enums import CrawlerRunStatus, Platform
from app.models.lead import Lead
from app.services.ai_extractor import AILeadExtractor
from app.services.llm_provider import MockLLMAdapter
from app.services.pipeline import PipelineResult, process_raw_posts


async def run_seed(db: Session | None = None, *, if_empty: bool = False) -> dict[str, object]:
    """Run keyword seeding and process the deterministic mock seed dataset."""
    owns_session = db is None
    session = db if db is not None else get_session_factory()()

    try:
        seed_admin_user(session)
        seed_default_crawler_settings(session)
        seed_default_keywords(session)

        if not get_settings().DEMO_MODE:
            return {
                "skipped": True,
                "reason": "DEMO_MODE is false (real-only mode enabled; demo seeding blocked)",
                "total_leads": session.scalar(select(func.count()).select_from(Lead)) or 0,
            }

        existing_leads = session.scalar(select(func.count()).select_from(Lead)) or 0
        if if_empty and existing_leads > 0:
            return {
                "skipped": True,
                "reason": "leads already present",
                "total_leads": existing_leads,
            }

        dataset = generate_seed_dataset(leads_per_platform=55)
        extractor = AILeadExtractor(llm=MockLLMAdapter())
        results: list[PipelineResult] = []

        for platform in (Platform.LINKEDIN, Platform.QUORA, Platform.REDDIT):
            started_at = datetime.now(timezone.utc)
            result = await process_raw_posts(
                dataset[platform],
                platform,
                db=session,
                extractor=extractor,
                enforce_window=False,
            )
            results.append(result)
            session.add(
                CrawlerRun(
                    platform=platform.value,
                    started_at=started_at,
                    finished_at=datetime.now(timezone.utc),
                    status=CrawlerRunStatus.COMPLETED.value,
                    posts_fetched=result.fetched,
                    leads_created=result.created,
                    duplicates_skipped=result.duplicates_skipped,
                    filtered_out=result.filtered_out,
                    dropped_old=result.dropped_old,
                )
            )
        session.commit()

        # Re-run first 5 posts per platform to explicitly verify cross-run deduplication
        cross_run_dupes = 0
        for platform in (Platform.LINKEDIN, Platform.QUORA, Platform.REDDIT):
            rerun = await process_raw_posts(
                dataset[platform][:5],
                platform,
                db=session,
                extractor=extractor,
                enforce_window=False,
            )
            cross_run_dupes += rerun.duplicates_skipped

        total_leads = session.scalar(select(func.count()).select_from(Lead)) or 0
        by_platform = dict(
            session.execute(select(Lead.platform, func.count()).group_by(Lead.platform)).all()
        )
        by_score = dict(
            session.execute(select(Lead.score, func.count()).group_by(Lead.score)).all()
        )
        by_status = dict(
            session.execute(select(Lead.status, func.count()).group_by(Lead.status)).all()
        )

        all_leads = session.scalars(select(Lead)).all()
        by_cloud: dict[str, int] = {"AWS": 0, "GCP": 0, "AZURE": 0}
        for lead in all_leads:
            for provider in lead.cloud_providers or []:
                if provider in by_cloud:
                    by_cloud[provider] += 1

        return {
            "skipped": False,
            "pipeline_runs": [r.model_dump() for r in results],
            "cross_run_duplicates_skipped": cross_run_dupes,
            "total_leads": total_leads,
            "by_platform": by_platform,
            "by_score": by_score,
            "by_cloud": by_cloud,
            "by_status": by_status,
        }
    finally:
        if owns_session:
            session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed CloudCredit Lead Intelligence demo data")
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="Skip seeding leads when the database already has leads or DEMO_MODE=false",
    )
    args = parser.parse_args()

    summary = asyncio.run(run_seed(if_empty=args.if_empty))
    if summary.get("skipped"):
        print(
            f"Seed skipped ({summary.get('reason')}); existing leads={summary.get('total_leads')}"
        )
        return

    print("=== CloudCredit Lead Intelligence Seed Summary ===")
    for run in summary["pipeline_runs"]:  # type: ignore[index]
        print(
            f"  [{run['platform']}] fetched={run['fetched']} "
            f"filtered_out={run['filtered_out']} "
            f"duplicates_skipped={run['duplicates']} "
            f"created={run['created']}"
        )
    print(f"Cross-run duplicates skipped (re-crawl check): {summary['cross_run_duplicates_skipped']}")
    print(f"Total leads in database: {summary['total_leads']}")
    print(f"Leads by platform: {summary['by_platform']}")
    print(f"Leads by score:    {summary['by_score']}")
    print(f"Leads by cloud:    {summary['by_cloud']}")
    print(f"Leads by status:   {summary['by_status']}")


if __name__ == "__main__":
    main()
