"""Deterministic mock crawler generating realistic cloud-credit posts for demo & seeding."""

from datetime import datetime, timedelta, timezone
import random
import re

from app.crawlers.base import BaseCrawler, RawPost
from app.models.enums import LeadStatus, Platform

_AUTHORS: tuple[tuple[str | None, str | None, str | None], ...] = (
    ("Aarav Mehta", "aarav-mehta", "TensorPulse AI"),
    ("Sophia Chen", "sophia-chen-cto", "VeloceML"),
    ("Marcus Vance", "mvance", "FinLedger Labs"),
    ("Elena Rostova", "erostova", "KubePilot"),
    ("Devon Brooks", "dbrooks_dev", "ScaleCraft"),
    ("Priya Nair", "priyanair", "BioCompute IO"),
    ("Liam O'Connor", "liamoc", "NeuralDock"),
    ("Hannah Kim", "hannahkim", "SynthWave Robotics"),
    (None, "u/bootstrapped_saas", None),
    (None, "u/indie_ml_founder", None),
    (None, "u/devops_throwaway42", None),
    (None, "anonymous-founder", None),
)

_WORKLOADS: tuple[str, ...] = (
    "distributed PyTorch GPU training",
    "multi-region Kubernetes production migration",
    "LLM inference API hosting",
    "real-time fintech ETL pipelines",
    "HIPAA-compliant healthtech data lake",
    "computer vision model fine-tuning",
    "SaaS staging and CI/CD clusters",
    "vector database and RAG indexing",
)

_CLOUD_SCENARIOS: tuple[tuple[str, str], ...] = (
    ("AWS", "AWS credits via AWS Activate"),
    ("AWS", "AWS startup credits for EC2 GPU workloads"),
    ("GCP", "Google Cloud credits via Google for Startups"),
    ("GCP", "GCP credits for Vertex AI and GKE"),
    ("AZURE", "Azure credits via Microsoft for Startups Founders Hub"),
    ("AZURE", "Azure startup credits for Azure OpenAI workloads"),
    ("AWS,GCP", "AWS Activate and Google Cloud credits for multi-cloud failover"),
    ("AWS,AZURE", "AWS credits and Azure credits while benchmarking GPU pricing"),
    ("GCP,AZURE", "GCP credits or Azure credits for our seed-stage SaaS"),
)

_HOT_TEMPLATES: tuple[str, ...] = (
    "Our startup {company_phrase}is running out of credits and our current {cloud_ask} will expire in 10 days. We need $25k urgently for {workload}. Anyone know how to apply fast?",
    "Burning through $9k/month on {workload} and desperately need {cloud_ask} ASAP. Can an accelerator partner help our seed-stage team qualify this week?",
    "Our {cloud_ask} expire next Friday and our production cloud bill just spiked. Looking for urgent cloud infrastructure support and $50k in startup credits for {workload}.",
    "Urgent: we are migrating {workload} immediately and need {cloud_ask}. Which startup program gets approved fastest for a funded seed team?",
)

_WARM_TEMPLATES: tuple[str, ...] = (
    "Hi folks{company_phrase} — looking for advice on how to get {cloud_ask} for our upcoming {workload} launch. Are pre-seed teams eligible without a VC intro?",
    "Does anyone know how to apply for {cloud_ask}? Our SaaS team is planning {workload} next quarter and wants to reduce initial infrastructure spend.",
    "We are evaluating {cloud_ask} before scaling {workload}. Anyone here recently approved for the startup program and willing to share eligibility tips?",
    "Searching for free cloud credits and {cloud_ask} to support {workload}. Would appreciate guidance on whether bootstrapped founders qualify.",
)

_COLD_TEMPLATES: tuple[str, ...] = (
    "Just wondering in general if solo builders ever qualify for {cloud_ask} someday while exploring {workload}.",
    "Curious in general about whether early prototypes for {workload} are eligible under a {cloud_ask} startup program.",
    "Thinking hypothetically about looking for {cloud_ask} someday later this year for side-project {workload} experiments.",
)

_NOISE_POSTS: tuple[str, ...] = (
    "Here is my guide explaining how does AWS Activate work and how startup programs issue free cloud credits.",
    "Writing an article comparing cloud pricing—no need for credits right now.",
    "We sell AWS accounts and promo code giveaway links—click my referral link to buy cheap credits!",
)


def _build_platform_url(platform: Platform, slug: str, idx: int) -> str:
    if platform == Platform.LINKEDIN:
        return f"https://www.linkedin.com/posts/{slug}-cloud-credits-{idx}"
    if platform == Platform.QUORA:
        return f"https://www.quora.com/How-can-startups-apply-for-{slug}-{idx}"
    return f"https://www.reddit.com/r/startups/comments/cc{idx:04d}/{slug}/"


class MockCrawler(BaseCrawler):
    """Deterministic mock crawler returning synthetic cloud-credit leads."""

    def __init__(self, platform: Platform = Platform.REDDIT, *, seed: int = 42) -> None:
        self.platform = platform
        self._rng = random.Random(seed)

    async def search(self, keyword: str, limit: int = 50) -> list[RawPost]:
        now = datetime.now(timezone.utc)
        posts: list[RawPost] = []
        total = max(1, min(limit, 25))
        for i in range(total):
            author_name, handle, company = _AUTHORS[i % len(_AUTHORS)]
            workload = _WORKLOADS[i % len(_WORKLOADS)]
            company_phrase = f" at {company} " if company else " "
            tier = i % 3
            if tier == 0:
                template = _HOT_TEMPLATES[i % len(_HOT_TEMPLATES)]
                days_ago = (i * 2) % 14 + 1
            elif tier == 1:
                template = _WARM_TEMPLATES[i % len(_WARM_TEMPLATES)]
                days_ago = 10 + ((i * 3) % 20)
            else:
                template = _COLD_TEMPLATES[i % len(_COLD_TEMPLATES)]
                days_ago = 36 + ((i * 3) % 22)

            text = template.format(
                company_phrase=company_phrase,
                cloud_ask=keyword,
                workload=workload,
            )
            posted_at = now - timedelta(days=days_ago, hours=(i * 5) % 24)
            slug = re.sub(r"[^a-z0-9]+", "-", keyword.lower()).strip("-") or "cloud-credits"
            posts.append(
                RawPost(
                    platform=self.platform,
                    url=_build_platform_url(self.platform, slug, i + 1),
                    author_name=author_name,
                    author_handle=handle,
                    text=text,
                    posted_at=posted_at,
                )
            )
        return posts


def generate_seed_dataset(
    *,
    leads_per_platform: int = 55,
    seed: int = 2026,
) -> dict[Platform, list[RawPost]]:
    """Generate 165+ realistic posts across LinkedIn, Quora, and Reddit plus duplicates & noise."""
    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    platforms = (Platform.LINKEDIN, Platform.QUORA, Platform.REDDIT)
    statuses = (
        LeadStatus.NEW.value,
        LeadStatus.NEW.value,
        LeadStatus.CONTACTED.value,
        LeadStatus.QUALIFIED.value,
        LeadStatus.DISCARDED.value,
    )

    dataset: dict[Platform, list[RawPost]] = {p: [] for p in platforms}
    global_idx = 1

    for platform in platforms:
        for i in range(leads_per_platform):
            author_name, base_handle, company = _AUTHORS[(i + global_idx) % len(_AUTHORS)]
            workload = _WORKLOADS[(i * 3 + global_idx) % len(_WORKLOADS)]
            _, cloud_ask = _CLOUD_SCENARIOS[(i + global_idx) % len(_CLOUD_SCENARIOS)]

            # Distribute across HOT (~32%), WARM (~38%), COLD (~30%)
            bucket = i % 10
            if bucket in (0, 1, 2):
                template = _HOT_TEMPLATES[i % len(_HOT_TEMPLATES)]
                days_ago = rng.randint(0, 16)
            elif bucket in (3, 4, 5, 6):
                template = _WARM_TEMPLATES[i % len(_WARM_TEMPLATES)]
                days_ago = rng.randint(4, 30)
            else:
                template = _COLD_TEMPLATES[i % len(_COLD_TEMPLATES)]
                days_ago = rng.randint(36, 59)

            company_phrase = f" at {company} " if company else " "
            # Make every post text unique so non-duplicate leads don't collide on content_hash
            text = (
                template.format(
                    company_phrase=company_phrase,
                    cloud_ask=cloud_ask,
                    workload=workload,
                )
                + f" (team ref #{global_idx})"
            )

            posted_at = now - timedelta(days=days_ago, hours=rng.randint(0, 23))
            found_at = min(now, posted_at + timedelta(hours=rng.randint(1, 12)))
            handle = (
                f"{base_handle}_{global_idx}"
                if base_handle and not base_handle.startswith("u/")
                else (f"{base_handle}_{global_idx}" if base_handle else None)
            )
            url = _build_platform_url(platform, "startup-credits", global_idx)

            dataset[platform].append(
                RawPost(
                    platform=platform,
                    url=url,
                    author_name=author_name,
                    author_handle=handle,
                    text=text,
                    posted_at=posted_at,
                    metadata={
                        "seed_status": statuses[i % len(statuses)],
                        "seed_date_found": found_at,
                    },
                )
            )
            global_idx += 1

        # Add intentional duplicates (both same-URL with tracking query and different-URL same-text)
        first_post = dataset[platform][0]
        second_post = dataset[platform][1]
        third_post = dataset[platform][2]
        dataset[platform].append(
            RawPost(
                platform=platform,
                url=f"{first_post.url}/?utm_source=feed&utm_medium=social",
                author_name=first_post.author_name,
                author_handle=first_post.author_handle,
                text=first_post.text,
                posted_at=first_post.posted_at,
            )
        )
        dataset[platform].append(
            RawPost(
                platform=platform,
                url=f"{second_post.url}-repost-mirror",
                author_name=second_post.author_name,
                author_handle=second_post.author_handle,
                text=f"   {second_post.text.upper()}  ",
                posted_at=second_post.posted_at,
            )
        )
        dataset[platform].append(
            RawPost(
                platform=platform,
                url=third_post.url,
                author_name=third_post.author_name,
                author_handle=third_post.author_handle,
                text=third_post.text + " updated",
                posted_at=third_post.posted_at,
            )
        )

        # Add intentional Stage 1 / Stage 2 noise posts to demonstrate filtering
        for noise_idx, noise_text in enumerate(_NOISE_POSTS, start=1):
            dataset[platform].append(
                RawPost(
                    platform=platform,
                    url=_build_platform_url(platform, f"noise-{noise_idx}", global_idx),
                    author_name="Noise Author",
                    author_handle="noise_user",
                    text=noise_text,
                    posted_at=now - timedelta(days=2),
                )
            )
            global_idx += 1

    return dataset
