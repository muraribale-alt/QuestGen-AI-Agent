from __future__ import annotations

import re
from typing import Iterable

from app.core.config import settings


def estimate_tokens(text: str) -> int:
    return max(1, int(len(text.split()) * 1.3))


def _paragraphs(text: str) -> list[str]:
    parts = re.split(r"\n\s*\n", text)
    return [part.strip() for part in parts if part.strip()]


def _split_by_word_count(text: str, max_tokens: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    max_words = max(1, int(max_tokens / 1.3))
    chunks = [
        " ".join(words[i : i + max_words]).strip()
        for i in range(0, len(words), max_words)
    ]
    return [chunk for chunk in chunks if chunk]


def _split_into_units(text: str, max_tokens: int) -> list[str]:
    cleaned = text.strip()
    if not cleaned:
        return []
    if estimate_tokens(cleaned) <= max_tokens:
        return [cleaned]

    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    if len(sentences) > 1:
        units: list[str] = []
        current: list[str] = []
        current_tokens = 0
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            sentence_tokens = estimate_tokens(sentence)
            if sentence_tokens > max_tokens:
                units.extend(_split_by_word_count(sentence, max_tokens))
                continue
            if current_tokens + sentence_tokens > max_tokens and current:
                units.append(" ".join(current).strip())
                current = [sentence]
                current_tokens = sentence_tokens
            else:
                current.append(sentence)
                current_tokens += sentence_tokens
        if current:
            units.append(" ".join(current).strip())
        return units

    return _split_by_word_count(cleaned, max_tokens)


def _is_table_line(line: str) -> bool:
    cleaned = line.strip()
    if not cleaned:
        return False
    if "|" in cleaned:
        return True
    return bool(re.search(r"\s{2,}", cleaned))


def _extract_table_blocks(text: str) -> tuple[list[str], str]:
    lines = text.splitlines()
    tables: list[str] = []
    non_table_lines: list[str] = []
    buffer: list[str] = []

    def flush_buffer():
        nonlocal buffer
        if not buffer:
            return
        if len(buffer) >= 2:
            tables.append("\n".join(buffer).strip())
        else:
            non_table_lines.extend(buffer)
        buffer = []

    for line in lines:
        if _is_table_line(line):
            buffer.append(line)
        else:
            flush_buffer()
            non_table_lines.append(line)

    flush_buffer()
    cleaned_text = "\n".join(non_table_lines).strip()
    return tables, cleaned_text


def chunk_document(
    content: str,
    metadata: dict,
    chunk_min_tokens: int = settings.chunk_min_tokens,
    chunk_max_tokens: int = settings.chunk_max_tokens,
    overlap_tokens: int = settings.chunk_overlap_tokens,
) -> list[dict]:
    content_type = metadata.get("content_type")
    if content_type in {"equation", "figure", "table"}:
        cleaned = (content or "").strip()
        if not cleaned:
            return []
        return [
            {
                "content": cleaned,
                "token_count": estimate_tokens(cleaned),
                "metadata": {**metadata, "content_type": content_type},
            }
        ]

    tables, cleaned_text = _extract_table_blocks(content or "")
    paragraphs = _paragraphs(cleaned_text)
    chunks: list[dict] = []
    current: list[str] = []
    current_tokens = 0

    def flush_chunk():
        nonlocal current, current_tokens
        if not current:
            return
        text = "\n\n".join(current).strip()
        if text:
            chunks.append(
                {
                    "content": text,
                    "token_count": estimate_tokens(text),
                    "metadata": {**metadata, "content_type": "text"},
                }
            )
        current = []
        current_tokens = 0

    units: list[str] = []
    for para in paragraphs:
        units.extend(_split_into_units(para, chunk_max_tokens))

    for unit in units:
        unit_tokens = estimate_tokens(unit)
        if current_tokens + unit_tokens > chunk_max_tokens and current_tokens >= chunk_min_tokens:
            flush_chunk()
        current.append(unit)
        current_tokens += unit_tokens

    flush_chunk()

    table_chunks: list[dict] = []
    for table in tables:
        for table_part in _split_by_word_count(table, chunk_max_tokens):
            table_chunks.append(
                {
                    "content": table_part,
                    "token_count": estimate_tokens(table_part),
                    "metadata": {**metadata, "content_type": "table"},
                }
            )

    if overlap_tokens and len(chunks) > 1:
        for idx in range(1, len(chunks)):
            if chunks[idx].get("metadata", {}).get("content_type") != "text":
                continue
            if chunks[idx - 1].get("metadata", {}).get("content_type") != "text":
                continue
            prev = chunks[idx - 1]["content"].split()
            overlap = " ".join(prev[-overlap_tokens:])
            chunks[idx]["content"] = f"{overlap}\n\n{chunks[idx]['content']}"

    return chunks + table_chunks


def chunk_documents(pages: Iterable[dict]) -> list[dict]:
    all_chunks: list[dict] = []
    for page in pages:
        metadata = {
            "title": page.get("title"),
            "page_num": page.get("page_num"),
            "section_heading": page.get("section"),
            "content_type": page.get("content_type"),
        }
        all_chunks.extend(chunk_document(page.get("content", ""), metadata))
    return all_chunks
