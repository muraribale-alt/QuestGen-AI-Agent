from __future__ import annotations

import json
import re
from typing import Any

from app.agents.prompts import (
    build_prompt,
    build_chat_prompt,
    build_refinement_prompt,
    build_explain_prompt,
    build_quiz_prompt,
    build_reflection_prompt,
)
from app.core.constants import AUTHORS, DEMO_PRESENTED_BY


EXERCISE_MARKER_PATTERNS = [
    r"\bexercise\s*\d+(?:\.\d+)?\b",
    r"\bexample\s*\d+(?:\.\d+)?\b",
    r"\bex\.\s*\d+(?:\.\d+)?\b",
    r"\bsection\s*\d+(?:\.\d+)?\b",
    r"\bsec\.\s*\d+(?:\.\d+)?\b",
    r"\bfrom\s+section\s*\d+(?:\.\d+)?\b",
]


def _clean_context_text(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    for pattern in EXERCISE_MARKER_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def _build_context_entries(retrieved_chunks: list[dict]) -> list[dict]:
    context_entries = []
    for chunk in retrieved_chunks:
        metadata = chunk.get("metadata") or {}
        if isinstance(metadata, (str, bytes, bytearray)):
            try:
                metadata = json.loads(metadata)
            except (json.JSONDecodeError, TypeError):
                metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}
        content = _clean_context_text(chunk.get("content") or "")
        context_entries.append(
            {
                "chunk_id": chunk["chunk_id"],
                "page_num": chunk.get("page_num"),
                "section": chunk.get("section"),
                "section_heading": metadata.get("section_heading"),
                "title": metadata.get("title"),
                "content_type": metadata.get("content_type"),
                "content": content,
            }
        )
    return context_entries


def detect_intent(user_message: str) -> dict:
    message = user_message.lower()
    return {
        "increase_difficulty": "increase difficulty" in message
        or "make it harder" in message
        or "harder" in message,
        "translate": "translate" in message or "in hindi" in message,
        "simplify": "simple" in message or "simplify" in message,
        "add_more": "add" in message and ("mcq" in message or "questions" in message),
    }


def build_generation_messages(
    user_message: str,
    settings_payload: dict,
    retrieved_chunks: list[dict],
    conversation_state: dict | None,
) -> list[dict]:
    context_entries = _build_context_entries(retrieved_chunks)

    system_prompt = build_prompt()
    intent = detect_intent(user_message)
    instructions = {
        "user_message": user_message,
        "settings": settings_payload,
        "intent": intent,
        "context": context_entries,
        "previous_output": conversation_state.get("last_output") if conversation_state else None,
        "authors": AUTHORS,
        "demo_presented_by": DEMO_PRESENTED_BY,
    }

    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "task": "Generate educational assessments based only on context.",
                    "payload": instructions,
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
                },
                ensure_ascii=False,
            ),
        },
    ]


def build_chat_messages(user_message: str, settings_payload: dict) -> list[dict]:
    system_prompt = build_chat_prompt()
    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "task": "Conversational response to user message.",
                    "payload": {
                        "user_message": user_message,
                        "settings": settings_payload,
                        "authors": AUTHORS,
                        "demo_presented_by": DEMO_PRESENTED_BY,
                    },
                    "output_schema": {
                        "language": "string",
                        "summary": "string",
                        "questions": [],
                        "metadata": {"mode": "chat"},
                        "authors": ["string"],
                        "demo_presented_by": "string",
                    },
                },
                ensure_ascii=False,
            ),
        },
    ]


def build_refinement_messages(
    instruction: str,
    settings_payload: dict,
    retrieved_chunks: list[dict],
    previous_output: dict | None,
) -> list[dict]:
    system_prompt = build_refinement_prompt()
    context_entries = _build_context_entries(retrieved_chunks)
    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "task": "Refine previously generated questions.",
                    "payload": {
                        "instruction": instruction,
                        "settings": settings_payload,
                        "previous_output": previous_output,
                        "context": context_entries,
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
                        "metadata": {"job_id": "string", "mode": "refine"},
                        "authors": ["string"],
                        "demo_presented_by": "string",
                    },
                },
                ensure_ascii=False,
            ),
        },
    ]


def build_explain_messages(
    question_text: str,
    settings_payload: dict,
    retrieved_chunks: list[dict],
) -> list[dict]:
    system_prompt = build_explain_prompt()
    context_entries = _build_context_entries(retrieved_chunks)
    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "task": "Explain a question using only context.",
                    "payload": {
                        "question": question_text,
                        "settings": settings_payload,
                        "context": context_entries,
                        "authors": AUTHORS,
                        "demo_presented_by": DEMO_PRESENTED_BY,
                    },
                },
                ensure_ascii=False,
            ),
        },
    ]


def build_quiz_messages(
    settings_payload: dict,
    retrieved_chunks: list[dict],
) -> list[dict]:
    system_prompt = build_quiz_prompt()
    context_entries = _build_context_entries(retrieved_chunks)
    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "task": "Generate quiz-mode questions.",
                    "payload": {
                        "settings": settings_payload,
                        "context": context_entries,
                        "authors": AUTHORS,
                        "demo_presented_by": DEMO_PRESENTED_BY,
                    },
                },
                ensure_ascii=False,
            ),
        },
    ]


def build_reflection_messages(
    draft_output: dict,
    settings_payload: dict,
    retrieved_chunks: list[dict],
) -> list[dict]:
    system_prompt = build_reflection_prompt()
    context_entries = _build_context_entries(retrieved_chunks)
    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "task": "Review and fix the draft output.",
                    "payload": {
                        "settings": settings_payload,
                        "context": context_entries,
                        "draft_output": draft_output,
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
                },
                ensure_ascii=False,
            ),
        },
    ]


def validate_citations(output: dict, allowed_chunk_ids: set[str]) -> dict:
    questions = output.get("questions", [])
    for question in questions:
        citations = question.get("citations", [])
        filtered = [c for c in citations if c.get("chunk_id") in allowed_chunk_ids]
        question["citations"] = filtered
    return output
