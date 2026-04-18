"""Azure OpenAI GPT-5-nano client for segment-level ASR fusion.

Uses structured JSON output to guarantee the response matches
``RESPONSE_JSON_SCHEMA``. On validation failure, fall back to majority-vote.
"""
from __future__ import annotations

import json
import logging

from app.core.config import settings
from app.services.fusion.prompts import (
    RESPONSE_JSON_SCHEMA,
    SYSTEM_PROMPT,
    build_user_payload,
)

logger = logging.getLogger(__name__)

_client = None


def _get_client():
    global _client
    if _client is None:
        from openai import AzureOpenAI
        _client = AzureOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            api_key=settings.azure_openai_key,
            api_version=settings.azure_openai_api_version,
        )
    return _client


def fuse_segment(**kwargs) -> dict:
    """Call GPT-5-nano; return the parsed JSON dict.

    On any failure, fall back to majority-vote across the three engines so the
    pipeline never wedges.
    """
    payload = build_user_payload(**kwargs)
    try:
        client = _get_client()
        resp = client.chat.completions.create(
            model=settings.azure_openai_deployment,
            temperature=0,
            top_p=1,
            response_format={"type": "json_schema", "json_schema": RESPONSE_JSON_SCHEMA},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": json.dumps(payload, ensure_ascii=False)},
            ],
        )
        content = resp.choices[0].message.content or "{}"
        parsed = json.loads(content)
        return parsed
    except Exception as exc:
        logger.warning("GPT-5-nano fusion failed, falling back to majority vote: %s", exc)
        return _majority_vote(payload)


def _majority_vote(payload: dict) -> dict:
    """Deterministic fallback when the API is down or returns invalid JSON."""
    cands = payload["candidates"]
    texts = {k: v["text"] for k, v in cands.items() if v.get("text")}
    if not texts:
        return {"fused_text": "", "speaker": "unknown", "confidence": 0.0,
                "supporting_engines": [], "vocab_hits": [], "reasoning": "no candidates"}
    # Pick highest-confidence text.
    best = max(texts.items(), key=lambda kv: cands[kv[0]].get("confidence", 0.0))
    dia = payload["diarization"]
    speaker = (dia.get("azure", {}).get("speaker")
               or dia.get("pyannote", {}).get("speaker")
               or "unknown")
    return {
        "fused_text": best[1],
        "speaker": speaker,
        "confidence": float(cands[best[0]].get("confidence", 0.5)),
        "supporting_engines": [best[0]],
        "vocab_hits": [],
        "reasoning": "fallback: majority vote (fusion service unavailable)",
    }
