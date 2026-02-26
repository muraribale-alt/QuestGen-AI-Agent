from __future__ import annotations

import json
from typing import Any

from app.agents.controller import build_generation_messages, build_refinement_messages
from app.agents.generator import stream_generation, _parse_llm_json
from app.core.constants import AUTHORS, DEMO_PRESENTED_BY
from app.llm.base import LLMClient


class QuestionGeneratorAgent:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def generate(
        self,
        user_message: str,
        settings_payload: dict,
        chunks: list[dict[str, Any]],
        conversation_state: dict | None,
    ) -> dict:
        messages = build_generation_messages(
            user_message=user_message,
            settings_payload=settings_payload,
            retrieved_chunks=chunks,
            conversation_state=conversation_state,
        )
        raw = await self.llm.chat(messages)
        return self._parse_json(raw)

    async def refine(
        self,
        instruction: str,
        settings_payload: dict,
        chunks: list[dict[str, Any]],
        previous_output: dict | None,
    ) -> dict:
        messages = build_refinement_messages(
            instruction=instruction,
            settings_payload=settings_payload,
            retrieved_chunks=chunks,
            previous_output=previous_output,
        )
        raw = await self.llm.chat(messages)
        return self._parse_json(raw)

    async def stream(
        self,
        user_message: str,
        settings_payload: dict,
        chunks: list[dict[str, Any]],
        conversation_state: dict | None,
    ):
        messages = build_generation_messages(
            user_message=user_message,
            settings_payload=settings_payload,
            retrieved_chunks=chunks,
            conversation_state=conversation_state,
        )
        allowed_ids = {chunk.get("chunk_id") for chunk in chunks if chunk.get("chunk_id")}
        async for event in stream_generation(self.llm, messages, allowed_ids):
            yield event

    def _parse_json(self, raw: str) -> dict:
        parsed = _parse_llm_json(raw)
        if parsed is None:
            return {
                "language": "en",
                "summary": "Model returned invalid JSON.",
                "questions": [],
                "metadata": {},
                "authors": AUTHORS,
                "demo_presented_by": DEMO_PRESENTED_BY,
            }
        parsed.setdefault("authors", AUTHORS)
        parsed.setdefault("demo_presented_by", DEMO_PRESENTED_BY)
        return parsed
