from __future__ import annotations

import json
from typing import Any


class CitationFormatterAgent:
    def __init__(self, book_title: str | None = None) -> None:
        self.book_title = book_title

    def apply(self, output: dict, chunks: list[dict[str, Any]]) -> dict:
        chunk_lookup = {chunk.get("chunk_id"): chunk for chunk in chunks}
        fallback_chunk = chunks[0] if chunks else None
        questions = output.get("questions", [])
        for question in questions:
            citations = question.get("citations") or []
            formatted = []
            for citation in citations:
                chunk = chunk_lookup.get(citation.get("chunk_id")) or {}
                metadata = chunk.get("metadata") or {}
                if isinstance(metadata, str):
                    try:
                        metadata = json.loads(metadata)
                    except json.JSONDecodeError:
                        metadata = {}
                formatted.append(
                    {
                        "book_title": self.book_title,
                        "chapter": metadata.get("chapter"),
                        "page_number": chunk.get("page_num") or citation.get("page"),
                        "section_heading": chunk.get("section")
                        or metadata.get("section_heading"),
                        "column": metadata.get("column"),
                        "paragraph_reference": metadata.get("paragraph_reference")
                        or metadata.get("paragraph"),
                        "excerpt_used": citation.get("quote") or chunk.get("content"),
                        "chunk_id": citation.get("chunk_id"),
                    }
                )
            if not formatted and fallback_chunk:
                metadata = fallback_chunk.get("metadata") or {}
                if isinstance(metadata, str):
                    try:
                        metadata = json.loads(metadata)
                    except json.JSONDecodeError:
                        metadata = {}
                formatted.append(
                    {
                        "book_title": self.book_title,
                        "chapter": metadata.get("chapter"),
                        "page_number": fallback_chunk.get("page_num"),
                        "section_heading": fallback_chunk.get("section")
                        or metadata.get("section_heading"),
                        "column": metadata.get("column"),
                        "paragraph_reference": metadata.get("paragraph_reference")
                        or metadata.get("paragraph"),
                        "excerpt_used": fallback_chunk.get("content"),
                        "chunk_id": fallback_chunk.get("chunk_id"),
                    }
                )
            question["citations"] = formatted
        output["questions"] = questions
        return output
