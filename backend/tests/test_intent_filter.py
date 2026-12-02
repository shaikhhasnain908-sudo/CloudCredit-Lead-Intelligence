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


def test_stage2_llm_confirmation() -> None:
    assert IntentFilter.confirm_stage2(True) is True
    assert IntentFilter.confirm_stage2(False) is False
