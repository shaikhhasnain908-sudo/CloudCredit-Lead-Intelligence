"""Unit tests for Stage 1 rule-based and Stage 2 LLM intent detection."""

import pytest

from app.services.intent_filter import IntentFilter


@pytest.mark.parametrize(
    ("post_text", "expected_keyword", "expected_pattern"),
    [
        ("We need AWS credits for GPU training this month.", "AWS credits", "need"),
        ("Looking for AWS startup credits for our seed SaaS.", "AWS startup credits", "looking for"),
        ("How to get Google Cloud credits without a VC?", "Google Cloud credits", "how to get"),
        ("Anyone know if we qualify for AWS Activate?", "AWS Activate", "anyone know"),
        ("Can bootstrapped teams apply for Azure credits?", "Azure credits", "apply"),
        ("Are pre-seed startups eligible for GCP credits?", "GCP credits", "eligible"),
        ("Our AWS credits expire next week, help!", "AWS credits", "credits expire"),
        ("We are out of credits on GCP and need help.", "GCP credits", "out of credits"),
        ("Running out of credits on AWS, what next?", "AWS credits", "running out of credits"),
        ("Where can startups find free cloud credits?", "free cloud credits", "free credits"),
        ("Which startup program gives Microsoft for Startups credits?", "Microsoft for Startups credits", "startup program"),
    ],
)
def test_stage1_intent_patterns_and_keyword_recording(
    post_text: str, expected_keyword: str, expected_pattern: str
) -> None:
    filt = IntentFilter()
    terms = [
        "AWS credits",
        "AWS startup credits",
        "AWS Activate",
        "free cloud credits",
        "Google Cloud credits",
        "GCP credits",
        "Azure credits",
        "Microsoft for Startups credits",
    ]
    res = filt.evaluate_stage1(post_text, terms)
    assert res.passed is True
    assert res.keyword_matched == expected_keyword
    assert expected_pattern in res.matched_patterns


def test_stage1_discards_irrelevant_posts_before_llm() -> None:
    filt = IntentFilter()
    terms = ["AWS Activate", "AWS credits", "Azure credits"]

    # Keyword matches, but no buyer intent pattern (purely informational statement)
    no_intent = filt.evaluate_stage1(
        "AWS Activate is a program run by Amazon Web Services since 2013.", terms
    )
    assert no_intent.passed is False
    assert no_intent.rejection_reason == "no_intent_pattern_match"

    # Buyer intent matches, but no cloud-credit keyword
    no_kw = filt.evaluate_stage1("Looking for advice on how to get seed investors.", terms)
    assert no_kw.passed is False
    assert no_kw.rejection_reason == "no_keyword_match"

    # Promotional spam rejected
    spam = filt.evaluate_stage1(
        "We sell AWS accounts and AWS credits cheap—click my referral link!", terms
    )
    assert spam.passed is False
    assert spam.rejection_reason == "promotional_spam"

    seller = filt.evaluate_stage1(
        "Selling a $24k AWS Credits Account at negotiable rate. If anyone is looking for AWS credits, I have account.",
        terms,
    )
    assert seller.passed is False
    assert seller.rejection_reason == "promotional_spam"


@pytest.mark.parametrize(
    "advisor_or_promo_text",
    [
        "You should apply for AWS Activate if you need AWS credits.",
        "I recommend applying to Microsoft for Startups for Azure credits.",
        "Have you tried applying for AWS Activate? Startups can get $5,000 in AWS credits.",
        "If you need AWS credits, try AWS Activate or reach out to an accelerator.",
        "For founders looking for free cloud credits, here are 5 ways to get AWS Activate.",
        "Here is my guide explaining how startups apply for AWS credits.",
        "We offer up to $100k in AWS credits through our accelerator — applications open!",
        "Tip for founders: to get AWS credits, first apply through Founders Hub.",
        "Excited to share we just received $100k in AWS credits for our startup!",
        "570+ free credits and software perks for bootstrapped SaaS founders (AWS credits included).",
        "I collected $3.8M worth of AWS credits and startup free perks so you don't have to.",
        "I made a free resource for founders building without funding. Free cloud credits help, I collected 570+ startup programs from AWS and Google Cloud.",
        "If you're a university student interested in cloud computing, Microsoft offers $100 in Azure credits through Azure for Students. Official offer: https://azure.microsoft.com/free/students",
        "Thanks to AWS Startups for the AWS Activate program and $25k credits! Days 62 of building in public.",
    ],
)
def test_stage1_rejects_advisors_suggestions_guides_and_offers(advisor_or_promo_text: str) -> None:
    filt = IntentFilter()
    terms = ["AWS Activate", "AWS credits", "Azure credits", "free cloud credits"]
    res = filt.evaluate_stage1(advisor_or_promo_text, terms)
    assert res.passed is False
    assert res.rejection_reason == "suggestion_or_advice_not_buyer"


def test_stage1_allows_first_person_seeker_even_asking_for_recommendations() -> None:
    filt = IntentFilter()
    terms = ["AWS credits", "Azure credits", "AWS Activate", "GCP credits"]
    seeker = filt.evaluate_stage1(
        "Our AWS Activate application was rejected — any recommendations on where we can apply for AWS credits?",
        terms,
    )
    assert seeker.passed is True

    spare = filt.evaluate_stage1(
        "Does anyone have spare AWS credits or unused GCP credits for a student AI build?",
        terms,
    )
    assert spare.passed is True


def test_stage2_llm_confirmation() -> None:
    assert IntentFilter.confirm_stage2(True) is True
    assert IntentFilter.confirm_stage2(False) is False
