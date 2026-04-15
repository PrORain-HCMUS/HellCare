"""
skills/search_skill.py — Serper.dev web search agent skill.
Updatable via policy config without code changes.
"""
from __future__ import annotations
import json
import httpx
from config import cfg


SEARCH_SKILL_CONFIG = {
    "name": "web_search",
    "version": "1.0",
    "description": "Search the web for medical information via Serper API",
    "max_results": 5,
    "safe_search": True,
    "medical_domains_boost": [
        "mayoclinic.org", "webmd.com", "healthline.com",
        "nih.gov", "who.int", "medlineplus.gov",
        "vinmec.com", "bvnd.vn",
    ],
}


async def web_search(query: str, num_results: int | None = None) -> list[dict]:
    """
    Execute a Serper web search and return structured results.
    Returns list of {title, snippet, link, source} dicts.
    """
    api_key = cfg.get("serper_api_key", "")
    if not api_key:
        return [{"title": "Search unavailable", "snippet": "No Serper API key configured.", "link": "", "source": ""}]

    limit = num_results or cfg.get("search_results_limit", 5)

    payload = {
        "q": query,
        "num": limit,
        "gl": "vn",
        "hl": "vi",
    }

    headers = {
        "X-API-KEY": api_key,
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://google.serper.dev/search",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

        results = []
        for item in data.get("organic", [])[:limit]:
            results.append({
                "title": item.get("title", ""),
                "snippet": item.get("snippet", ""),
                "link": item.get("link", ""),
                "source": item.get("displayLink", ""),
            })

        # Knowledge graph if available
        kg = data.get("knowledgeGraph", {})
        if kg.get("description"):
            results.insert(0, {
                "title": kg.get("title", "Knowledge Graph"),
                "snippet": kg.get("description", ""),
                "link": kg.get("descriptionLink", ""),
                "source": "Google Knowledge Graph",
            })

        return results

    except httpx.TimeoutException:
        return [{"title": "Search timeout", "snippet": "Search request timed out.", "link": "", "source": ""}]
    except Exception as e:
        return [{"title": "Search error", "snippet": str(e), "link": "", "source": ""}]


def format_context_from_results(results: list[dict]) -> str:
    """Format search results into a context string for the LLM."""
    if not results:
        return "No search results available."
    lines = []
    for i, r in enumerate(results, 1):
        lines.append(f"[{i}] {r['title']} ({r['source']})")
        lines.append(f"    {r['snippet']}")
        if r["link"]:
            lines.append(f"    Source: {r['link']}")
        lines.append("")
    return "\n".join(lines)


def build_medical_query(user_input: str, signals: list[str]) -> str:
    """Build an optimised search query from the user message + extracted signals."""
    base = " ".join(signals) if signals else user_input[:120]
    return f"health medical {base} symptoms causes treatment"
