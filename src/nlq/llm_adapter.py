"""Optional LLM adapter (OpenAI / Gemini) with strict schema validation and deterministic fallback.

Design principles:
- Zero API key required: gracefully reports deterministic mode when unconfigured.
- Never fabricates numbers: LLM outputs are validated against allowlists and
  explanations are grounded strictly in pre-computed factual payloads.
- Reads credentials exclusively from environment variables (never hardcoded/logged).
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from src.nlq.metric_catalog import CANONICAL_CITIES, DIMENSION_CATALOG, METRIC_CATALOG
from src.nlq.query_planner import QueryPlan

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


def get_llm_status() -> dict[str, Any]:
    """Return honest live status of optional LLM configuration (never leaks keys)."""
    provider_pref = os.getenv("LLM_PROVIDER", "auto").strip().lower()
    has_openai = bool(os.getenv("OPENAI_API_KEY", "").strip())
    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())

    if provider_pref == "openai" and has_openai:
        return {"enabled": True, "provider": "openai", "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "label": "LLM-Assisted (OpenAI)"}
    if provider_pref == "gemini" and has_gemini:
        return {"enabled": True, "provider": "gemini", "model": os.getenv("GEMINI_MODEL", "gemini-2.0-flash"), "label": "LLM-Assisted (Gemini)"}
    if provider_pref == "auto":
        if has_openai:
            return {"enabled": True, "provider": "openai", "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "label": "LLM-Assisted (OpenAI)"}
        if has_gemini:
            return {"enabled": True, "provider": "gemini", "model": os.getenv("GEMINI_MODEL", "gemini-2.0-flash"), "label": "LLM-Assisted (Gemini)"}

    return {
        "enabled": False,
        "provider": "deterministic",
        "model": "schema-validated-rule-engine",
        "label": "Deterministic Engine (No API Key Configured)",
    }


def _call_llm_text(system_prompt: str, user_prompt: str, json_mode: bool = False) -> str | None:
    """Invoke configured OpenAI or Gemini API safely with timeout; return None on any failure."""
    status = get_llm_status()
    if not status["enabled"]:
        return None
    timeout = int(os.getenv("LLM_TIMEOUT_SECONDS", "12"))

    try:
        if status["provider"] == "openai":
            from openai import OpenAI
            client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "").strip(), timeout=timeout)
            kwargs: dict[str, Any] = {
                "model": status["model"],
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            resp = client.chat.completions.create(**kwargs)
            return (resp.choices[0].message.content or "").strip()

        if status["provider"] == "gemini":
            import requests
            api_key = os.getenv("GEMINI_API_KEY", "").strip()
            model = status["model"]
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
                "generationConfig": {"temperature": 0.0},
            }
            if json_mode:
                payload["generationConfig"]["responseMimeType"] = "application/json"
            r = requests.post(url, params={"key": api_key}, json=payload, timeout=timeout)
            r.raise_for_status()
            data = r.json()
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return None
    return None


def validate_llm_plan_dict(raw_plan: dict[str, Any], raw_question: str) -> QueryPlan | None:
    """Strictly validate an LLM-produced JSON plan against allowlisted schema & operations."""
    if not isinstance(raw_plan, dict):
        return None

    metrics = [m for m in raw_plan.get("metrics", []) if m in METRIC_CATALOG]
    dimensions = [d for d in raw_plan.get("dimensions", []) if d in DIMENSION_CATALOG]
    if not metrics:
        return None

    cities_raw = raw_plan.get("cities")
    cities = None
    if isinstance(cities_raw, list):
        valid_c = [c for c in cities_raw if c in CANONICAL_CITIES]
        cities = valid_c or None

    day_part = raw_plan.get("day_part")
    if day_part not in {"Night", "Day", None}:
        day_part = None

    time_scope = raw_plan.get("time_scope")
    if time_scope not in {"since_launch", "pre_launch", "all_time", None}:
        time_scope = "since_launch" if day_part == "Night" else "all_time"

    sort_by = raw_plan.get("sort_by")
    if sort_by not in metrics:
        sort_by = metrics[0]

    sort_dir = "asc" if str(raw_plan.get("sort_dir", "desc")).lower() == "asc" else "desc"

    limit = raw_plan.get("limit")
    if isinstance(limit, int) and 1 <= limit <= 50:
        safe_limit = limit
    else:
        safe_limit = None

    return QueryPlan(
        raw_question=raw_question,
        status="ok",
        intent="llm_planned_query",
        metrics=metrics[:4],
        dimensions=dimensions[:2],
        cities=cities,
        day_part=day_part,
        time_scope=time_scope,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=safe_limit,
        is_comparison=bool(raw_plan.get("is_comparison", False)),
        is_ranking=bool(raw_plan.get("is_ranking", False)),
        override_sidebar_cities=bool(cities),
        override_reason=f"LLM-extracted cities: {', '.join(cities)}" if cities else "",
    )


def llm_plan_question(question: str) -> QueryPlan | None:
    """Optionally ask configured LLM to map an ambiguous question to a validated QueryPlan."""
    if not get_llm_status()["enabled"]:
        return None
    sys_prompt = (
        "You translate business analytics questions about Zippto Night Owl into a STRICT JSON query plan.\n"
        f"Allowed metrics: {sorted(METRIC_CATALOG.keys())}\n"
        f"Allowed dimensions: {sorted(DIMENSION_CATALOG.keys())}\n"
        f"Allowed cities: {CANONICAL_CITIES}\n"
        "Allowed day_part: 'Night', 'Day', or null\n"
        "Allowed time_scope: 'since_launch', 'pre_launch', 'all_time'\n"
        "Allowed sort_dir: 'asc' or 'desc'\n"
        "Return ONLY JSON with keys: metrics, dimensions, cities, day_part, time_scope, sort_by, sort_dir, limit, is_comparison, is_ranking."
    )
    txt = _call_llm_text(sys_prompt, question, json_mode=True)
    if not txt:
        return None
    try:
        parsed = json.loads(txt)
    except json.JSONDecodeError:
        return None
    return validate_llm_plan_dict(parsed, question)


def llm_polish_explanation(
    question: str,
    headline: str,
    explanation: str,
    facts_dict: dict[str, Any],
) -> str | None:
    """Optionally synthesize a crisp 2-sentence business explanation strictly grounded in facts_dict.

    Rejects output if the LLM invents numbers not present in the source facts.
    """
    if not get_llm_status()["enabled"]:
        return None
    sys_prompt = (
        "You are a concise CFO analytics advisor. Summarize the verified analytical facts in 2 sentences. "
        "STRICT RULE: Use ONLY the exact numbers provided in the FACTS JSON. Never invent, round differently, "
        "or add external statistics."
    )
    facts_json = json.dumps(facts_dict, default=str)
    user_prompt = f"Question: {question}\nHeadline: {headline}\nFacts JSON: {facts_json}"
    polished = _call_llm_text(sys_prompt, user_prompt, json_mode=False)
    if not polished:
        return None
    # Verify no unexpected large fabricated integers appear
    allowed_nums = set(re.findall(r"\d+(?:\.\d+)?", f"{headline} {explanation} {facts_json}"))
    gen_nums = re.findall(r"\d{2,}(?:\.\d+)?", polished.replace(",", ""))
    if any(n not in allowed_nums for n in gen_nums):
        return None
    return polished
