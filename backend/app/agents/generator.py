from __future__ import annotations

import json
import logging
import re
from typing import AsyncGenerator

from app.agents.controller import validate_citations
from app.core.constants import AUTHORS, DEMO_PRESENTED_BY
from app.core.config import settings
from app.llm.base import LLMClient
from app.rag.chunking import estimate_tokens


async def stream_generation(
    llm: LLMClient,
    messages: list[dict],
    allowed_chunk_ids: set[str],
) -> AsyncGenerator[dict, None]:
    logger = logging.getLogger("questgen.agents")
    if settings.log_prompts:
        logger.info("LLM prompt payload: %s", json.dumps(messages)[0:2000])

    buffer = ""
    async for token in llm.stream_chat(messages):
        buffer += token
        yield {"type": "token", "content": token}

    parsed = _parse_llm_json(buffer)
    if parsed is None:
        yield {
            "type": "error",
            "content": "Model returned invalid JSON. Please retry.",
        }
        return
    try:
        parsed = validate_citations(parsed, allowed_chunk_ids)
        token_usage = {
            "prompt_tokens_estimate": estimate_tokens(json.dumps(messages)),
            "response_tokens_estimate": estimate_tokens(buffer),
        }
        parsed.setdefault("metadata", {})
        parsed["metadata"]["token_usage_estimate"] = token_usage
        parsed.setdefault("authors", AUTHORS)
        parsed.setdefault("demo_presented_by", DEMO_PRESENTED_BY)
        if settings.log_responses:
            logger.info("LLM response payload: %s", json.dumps(parsed)[0:2000])
        yield {"type": "final", "content": parsed}
    except json.JSONDecodeError:
        yield {
            "type": "error",
            "content": "Model returned invalid JSON. Please retry.",
        }


def _parse_llm_json(raw: str) -> dict | None:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    cleaned = raw.strip()
    fenced_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fenced_match:
        candidate = fenced_match.group(1).strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = cleaned[start : end + 1].strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            return None

    return None
