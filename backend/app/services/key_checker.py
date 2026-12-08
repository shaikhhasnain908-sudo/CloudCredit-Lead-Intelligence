"""Live verification service probing Reddit PRAW, SerpAPI, and configured LLM API keys."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import LLMProvider, Settings, get_settings
from app.crawlers.live_public import use_proxy_env


def _classify_http_status(status: int, body_text: str) -> str:
    lower = body_text.lower()
    if status in {401, 403}:
        return f"invalid key / unauthorized (HTTP {status})"
    if status == 429 or "quota" in lower or "rate limit" in lower or "insufficient_quota" in lower:
        return f"quota exceeded / rate limited (HTTP {status})"
    return f"provider error (HTTP {status}): {body_text[:140]}"


async def _probe_praw_oauth(cfg: Settings, client: httpx.AsyncClient) -> tuple[bool, str]:
    cid = (cfg.REDDIT_CLIENT_ID or "").strip()
    csec = (cfg.REDDIT_CLIENT_SECRET or "").strip()
    ua = (cfg.REDDIT_USER_AGENT or "CloudCreditLeadIntelligence/0.1").strip()
    if not cid or not csec:
        missing = [name for name, val in (("REDDIT_CLIENT_ID", cid), ("REDDIT_CLIENT_SECRET", csec)) if not val]
        return False, f"optional PRAW unset ({', '.join(missing)})"
    auth_raw = base64.b64encode(f"{cid}:{csec}".encode("utf-8")).decode("ascii")
    try:
        resp = await client.post(
            "https://www.reddit.com/api/v1/access_token",
            headers={
                "Authorization": f"Basic {auth_raw}",
                "User-Agent": ua,
            },
            data={"grant_type": "client_credentials"},
        )
        if resp.status_code == 200 and resp.json().get("access_token"):
            return True, f"PRAW OAuth token valid (User-Agent: {ua})"
        return False, f"PRAW OAuth failed ({_classify_http_status(resp.status_code, resp.text)})"
    except Exception as exc:
        return False, f"PRAW OAuth network error: {exc}"


async def check_reddit_credentials(
    cfg: Settings,
    client: httpx.AsyncClient,
    *,
    serp_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    serp_ok = serp_result is not None and serp_result.get("status") == "PASS"
    praw_ok, praw_note = await _probe_praw_oauth(cfg, client)
    public_suffix = " + public Arctic Shift fallback" if cfg.PUBLIC_LIVE_FALLBACK else ""

    if serp_ok and praw_ok:
        mode = "serpapi_primary+praw_oauth"
        return {
            "service": "reddit",
            "status": "PASS",
            "active_mode": mode,
            "reason": f"Active Reddit mode: {mode}{public_suffix}",
            "detail": f"SerpAPI primary (`site:reddit.com`, `tbs=qdr:d`, posts-only) + {praw_note}.",
        }
    if serp_ok:
        mode = "serpapi_primary"
        return {
            "service": "reddit",
            "status": "PASS",
            "active_mode": mode,
            "reason": f"Active Reddit mode: {mode}{public_suffix}",
            "detail": f"SerpAPI primary (`site:reddit.com`, `tbs=qdr:d`, posts-only); {praw_note}.",
        }
    if praw_ok:
        mode = "praw_oauth"
        return {
            "service": "reddit",
            "status": "PASS",
            "active_mode": mode,
            "reason": f"Active Reddit mode: {mode}{public_suffix}",
            "detail": f"SerpAPI inactive; falling back to {praw_note}.",
        }
    mode = "public_fallback_only" if cfg.PUBLIC_LIVE_FALLBACK else "unconfigured"
    return {
        "service": "reddit",
        "status": "FAIL",
        "active_mode": mode,
        "reason": (
            f"Active Reddit mode: {mode} — SERP_API_KEY missing/invalid and {praw_note}"
        ),
        "detail": "Set SERP_API_KEY (primary Reddit source) or optional valid REDDIT_CLIENT_ID/REDDIT_CLIENT_SECRET.",
    }


async def check_serpapi_credentials(cfg: Settings, client: httpx.AsyncClient) -> dict[str, Any]:
    key = (cfg.SERP_API_KEY or "").strip()
    if not key:
        return {
            "service": "serpapi",
            "status": "FAIL",
            "reason": "missing env: SERP_API_KEY",
            "detail": "Required for LinkedIn & Quora Google search (`tbs=qdr:d`).",
        }
    try:
        resp = await client.get("https://serpapi.com/account.json", params={"api_key": key})
        if resp.status_code != 200:
            return {
                "service": "serpapi",
                "status": "FAIL",
                "reason": _classify_http_status(resp.status_code, resp.text),
                "detail": "SerpAPI account verification failed.",
            }
        data = resp.json()
        if data.get("error"):
            return {
                "service": "serpapi",
                "status": "FAIL",
                "reason": f"invalid key: {data['error']}",
                "detail": "SerpAPI rejected the configured key.",
            }
        left = data.get("total_searches_left")
        if isinstance(left, (int, float)) and left <= 0:
            return {
                "service": "serpapi",
                "status": "FAIL",
                "reason": "quota exceeded (0 searches left)",
                "detail": "SerpAPI monthly quota exhausted.",
            }
        return {
            "service": "serpapi",
            "status": "PASS",
            "reason": f"Account valid ({left} searches remaining)" if left is not None else "Account valid",
            "detail": "LinkedIn & Quora SERP search ready (`tbs=qdr:d`).",
        }
    except Exception as exc:
        return {
            "service": "serpapi",
            "status": "FAIL",
            "reason": f"network error: {exc}",
            "detail": "Could not reach https://serpapi.com/account.json",
        }


async def check_llm_credentials(cfg: Settings, client: httpx.AsyncClient) -> dict[str, Any]:
    provider = cfg.LLM_PROVIDER
    key = (cfg.active_llm_api_key or "").strip()
    env_var = {
        LLMProvider.GEMINI: "GEMINI_API_KEY",
        LLMProvider.ANTHROPIC: "ANTHROPIC_API_KEY",
        LLMProvider.OPENAI: "OPENAI_API_KEY",
    }[provider]
    if not key:
        return {
            "service": f"llm:{provider.value}",
            "status": "FAIL",
            "reason": f"missing env: {env_var}",
            "detail": f"Required for real AI extraction when LLM_PROVIDER={provider.value}.",
        }
    try:
        if provider == LLMProvider.GEMINI:
            model = (cfg.LLM_MODEL or "gemini-2.5-flash").strip()
            resp = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": key},
                json={
                    "contents": [{"parts": [{"text": "Reply OK"}]}],
                    "generationConfig": {"maxOutputTokens": 8},
                },
            )
            if resp.status_code == 200:
                return {"service": f"llm:{provider.value}", "status": "PASS", "reason": f"Model {model} responded cleanly", "detail": "Gemini key active."}
            return {"service": f"llm:{provider.value}", "status": "FAIL", "reason": _classify_http_status(resp.status_code, resp.text), "detail": f"Model: {model}"}

        if provider == LLMProvider.ANTHROPIC:
            model = (cfg.LLM_MODEL or "claude-sonnet-4-6").strip()
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "Reply OK"}]},
            )
            if resp.status_code == 200:
                return {"service": f"llm:{provider.value}", "status": "PASS", "reason": f"Model {model} responded cleanly", "detail": "Anthropic key active."}
            return {"service": f"llm:{provider.value}", "status": "FAIL", "reason": _classify_http_status(resp.status_code, resp.text), "detail": f"Model: {model}"}

        model = (cfg.LLM_MODEL or "gpt-4o-mini").strip()
        resp = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "Reply OK"}]},
        )
        if resp.status_code == 200:
            return {"service": f"llm:{provider.value}", "status": "PASS", "reason": f"Model {model} responded cleanly", "detail": "OpenAI key active."}
        return {"service": f"llm:{provider.value}", "status": "FAIL", "reason": _classify_http_status(resp.status_code, resp.text), "detail": f"Model: {model}"}
    except Exception as exc:
        return {
            "service": f"llm:{provider.value}",
            "status": "FAIL",
            "reason": f"network error: {exc}",
            "detail": f"Failed probing {provider.value} API.",
        }


async def run_all_key_checks(settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, trust_env=use_proxy_env()) as client:
        results = await _gather_checks(cfg, client)
    all_passed = all(item["status"] == "PASS" for item in results)
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "demo_mode": cfg.DEMO_MODE,
        "all_passed": all_passed,
        "results": results,
    }


async def _gather_checks(cfg: Settings, client: httpx.AsyncClient) -> list[dict[str, Any]]:
    import asyncio

    serp_res, llm_res = await asyncio.gather(
        check_serpapi_credentials(cfg, client),
        check_llm_credentials(cfg, client),
    )
    reddit_res = await check_reddit_credentials(cfg, client, serp_result=serp_res)
    return [reddit_res, serp_res, llm_res]
