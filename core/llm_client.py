"""
core/llm_client.py — Unified LLM client for Anthropic and OpenAI.
"""
from __future__ import annotations
import json
import re
from config import cfg


def _extract_json(text: str) -> dict:
    """Extract JSON from LLM response, handling markdown fences."""
    text = text.strip()
    # Strip markdown fences
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to find JSON object in the text
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise


async def call_llm(
    system: str,
    user: str,
    expect_json: bool = False,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str | dict:
    """
    Call the configured LLM provider.
    If expect_json=True, parses and returns dict.
    """
    provider = cfg.get("active_provider", "anthropic")
    model = cfg.get("active_model", "claude-sonnet-4-6")
    temp = temperature if temperature is not None else cfg.get("temperature", 0.3)
    tokens = max_tokens or cfg.get("max_tokens", 1024)
    api_key = cfg.get_active_key()

    if not api_key:
        raise ValueError(f"No API key configured for provider: {provider}")

    if provider == "anthropic":
        raw = await _call_anthropic(api_key, model, system, user, temp, tokens)
    elif provider == "openai":
        raw = await _call_openai(api_key, model, system, user, temp, tokens)
    else:
        raise ValueError(f"Unknown provider: {provider}")

    if expect_json:
        return _extract_json(raw)
    return raw


async def _call_anthropic(
    api_key: str, model: str, system: str, user: str,
    temperature: float, max_tokens: int
) -> str:
    import httpx
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.anthropic.com/v1/messages",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["content"][0]["text"]


async def _call_openai(
    api_key: str, model: str, system: str, user: str,
    temperature: float, max_tokens: int
) -> str:
    import httpx
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.openai.com/v1/chat/completions",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
