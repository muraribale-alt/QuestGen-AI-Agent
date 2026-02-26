from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.agents.controller import build_reflection_messages
from app.core.constants import AUTHORS, DEMO_PRESENTED_BY
from app.agents.generator import _parse_llm_json
from app.llm.base import LLMClient


class ReflectionAgent:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def reflect(
        self,
        draft_output: dict[str, Any],
        settings_payload: dict,
        chunks: list[dict[str, Any]],
    ) -> dict:
        messages = build_reflection_messages(
            draft_output=draft_output,
            settings_payload=settings_payload,
            retrieved_chunks=chunks,
        )
        logger = logging.getLogger("questgen.agents")
        try:
            raw = await self.llm.chat(messages)
        except Exception as exc:  # pragma: no cover - network/provider failure
            logger.warning("Reflection failed; using draft output.", exc_info=exc)
            return self._parse_json("", fallback=draft_output)

        parsed = self._parse_json(raw, fallback=draft_output)
        if self._needs_rewrite(parsed, settings_payload):
            logger.info("Reflection detected invalid patterns; attempting rewrite.")
            rewritten = await self._rewrite_output(parsed, settings_payload, chunks)
            if rewritten:
                parsed = rewritten
        parsed.setdefault("authors", AUTHORS)
        parsed.setdefault("demo_presented_by", DEMO_PRESENTED_BY)
        return parsed

    def _parse_json(self, raw: str, fallback: dict) -> dict:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = fallback
        parsed.setdefault("authors", AUTHORS)
        parsed.setdefault("demo_presented_by", DEMO_PRESENTED_BY)
        return parsed

    def _needs_rewrite(self, output: dict, settings_payload: dict) -> bool:
        questions = output.get("questions", [])
        if not questions:
            return False
        technical_mode = bool(settings_payload.get("technical_mode"))
        for question in questions:
            text = " ".join(
                [
                    question.get("question") or "",
                    question.get("answer") or "",
                    question.get("explanation") or "",
                ]
            )
            if _contains_forbidden_reference(text):
                return True
            if technical_mode:
                if not _has_equation(text):
                    return True
                if not _has_reasoning_structure(question.get("question") or ""):
                    return True
        return False

    async def _rewrite_output(
        self, output: dict, settings_payload: dict, chunks: list[dict[str, Any]]
    ) -> dict | None:
        context_entries = []
        for chunk in chunks:
            metadata = chunk.get("metadata") or {}
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata)
                except json.JSONDecodeError:
                    metadata = {}
            content = _clean_context_text(chunk.get("content") or "")
            context_entries.append(
                {
                    "chunk_id": chunk.get("chunk_id"),
                    "page_num": chunk.get("page_num"),
                    "section": chunk.get("section"),
                    "section_heading": metadata.get("section_heading"),
                    "title": metadata.get("title"),
                    "content_type": metadata.get("content_type"),
                    "content": content,
                }
            )

        system_prompt = (
            "You rewrite questions to be standalone, academic, and grounded in context. "
            "Do NOT include exercise/example/section numbers. "
            "If settings.technical_mode is true, include equations and advanced reasoning. "
            "Return ONLY valid JSON matching the provided schema."
        )
        payload = {
            "task": "Rewrite questions to remove exercise references and add rigor if needed.",
            "payload": {
                "settings": settings_payload,
                "context": context_entries,
                "draft_output": output,
                "authors": AUTHORS,
                "demo_presented_by": DEMO_PRESENTED_BY,
            },
            "output_schema": {
                "language": "string",
                "summary": "string",
                "questions": [
                    {
                        "id": "string",
                        "type": "string",
                        "difficulty": "string",
                        "bloom": "string",
                        "question": "string",
                        "options": ["string"],
                        "answer": "string",
                        "explanation": "string",
                        "citations": [
                            {
                                "chunk_id": "string",
                                "book_title": "string",
                                "chapter": "string|null",
                                "page_number": "number|null",
                                "section_heading": "string|null",
                                "column": "string|null",
                                "paragraph_reference": "string|null",
                                "excerpt_used": "string",
                            }
                        ],
                        "rubric": "string|null",
                    }
                ],
                "metadata": {"job_id": "string", "mode": "generate"},
                "authors": ["string"],
                "demo_presented_by": "string",
            },
        }
        try:
            raw = await self.llm.chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ]
            )
        except Exception as exc:  # pragma: no cover - network/provider failure
            logging.getLogger("questgen.agents").warning(
                "Rewrite failed; using reflected output.", exc_info=exc
            )
            return None
        parsed = _parse_llm_json(raw)
        if not parsed:
            return None
        parsed.setdefault("authors", AUTHORS)
        parsed.setdefault("demo_presented_by", DEMO_PRESENTED_BY)
        return parsed


def _clean_context_text(text: str) -> str:
    if not text:
        return ""
    patterns = [
        r"\bexercise\s*\d+(?:\.\d+)?\b",
        r"\bexample\s*\d+(?:\.\d+)?\b",
        r"\bex\.\s*\d+(?:\.\d+)?\b",
        r"\bsection\s*\d+(?:\.\d+)?\b",
        r"\bsec\.\s*\d+(?:\.\d+)?\b",
        r"\bfrom\s+section\s*\d+(?:\.\d+)?\b",
    ]
    cleaned = text
    for pattern in patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def _contains_forbidden_reference(text: str) -> bool:
    if not text:
        return False
    patterns = [
        r"\bexercise\s*\d+(?:\.\d+)?\b",
        r"\bexample\s*\d+(?:\.\d+)?\b",
        r"\bex\.\s*\d+(?:\.\d+)?\b",
        r"\bsection\s*\d+(?:\.\d+)?\b",
        r"\bsec\.\s*\d+(?:\.\d+)?\b",
        r"\bfrom\s+section\s*\d+(?:\.\d+)?\b",
    ]
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)


def _has_equation(text: str) -> bool:
    if not text:
        return False
    equation_patterns = [
        r"\$\$[\s\S]+?\$\$",
        r"\$[^$]+\$",
        r"\\\([^\)]+\\\)",
        r"\\\[[^\]]+\\\]",
        r"\\frac|\\sum|\\int|\\sqrt|\\begin\{equation\}",
    ]
    return any(re.search(pattern, text) for pattern in equation_patterns)


def _has_reasoning_structure(text: str) -> bool:
    if not text:
        return False
    verbs = [
        "derive",
        "prove",
        "analyze",
        "evaluate",
        "calculate",
        "show",
        "demonstrate",
        "formulate",
        "solve",
        "discuss",
        "justify",
        "compare",
        "model",
    ]
    lowered = text.lower()
    return any(verb in lowered for verb in verbs)
