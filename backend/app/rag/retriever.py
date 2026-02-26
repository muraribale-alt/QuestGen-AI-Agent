from __future__ import annotations

from typing import Dict
import logging

from app.core.config import settings
from app.rag.embedding import EmbeddingProvider
from app.rag.keyword_store import keyword_search
from app.rag.qdrant_store import search_vectors
logger = logging.getLogger(__name__)
from app.storage.repository import fetch_chunks_by_ids, fetch_chunks_for_job


def _normalize_scores(scores: Dict[str, float]) -> Dict[str, float]:
    if not scores:
        return {}
    values = list(scores.values())
    min_val = min(values)
    max_val = max(values)
    if min_val == max_val:
        return {key: 1.0 for key in scores}
    return {key: (value - min_val) / (max_val - min_val) for key, value in scores.items()}


async def hybrid_retrieve(
    query: str,
    job_id: str,
    embedder: EmbeddingProvider,
    top_k: int = settings.max_context_chunks,
) -> list[dict]:
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return fetch_chunks_for_job(job_id, top_k)

    embeddings = await embedder.embed([cleaned_query])
    try:
        vector_results = search_vectors(embeddings[0], job_id=job_id, limit=top_k)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Vector search failed; falling back to keyword only.",
            exc_info=exc,
        )
        vector_results = []

    keyword_results = keyword_search(cleaned_query, job_id=job_id, limit=top_k)

    vector_scores = {item["chunk_id"]: item["score"] for item in vector_results if item.get("chunk_id")}
    keyword_scores = {
        item["chunk_id"]: -item["score"] for item in keyword_results if item.get("chunk_id")
    }

    vector_scores_norm = _normalize_scores(vector_scores)
    keyword_scores_norm = _normalize_scores(keyword_scores)

    combined: Dict[str, float] = {}
    for chunk_id, score in vector_scores_norm.items():
        combined[chunk_id] = combined.get(chunk_id, 0.0) + score * settings.vector_weight
    for chunk_id, score in keyword_scores_norm.items():
        combined[chunk_id] = combined.get(chunk_id, 0.0) + score * settings.keyword_weight

    ranked_ids = [
        chunk_id for chunk_id, _ in sorted(combined.items(), key=lambda item: item[1], reverse=True)
    ][:top_k]

    chunks = fetch_chunks_by_ids(ranked_ids)
    chunk_by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    ordered_chunks = [chunk_by_id[chunk_id] for chunk_id in ranked_ids if chunk_id in chunk_by_id]
    if ordered_chunks:
        return ordered_chunks
    logger.info("No ranked chunks found; using fallback chunks for job.")
    return fetch_chunks_for_job(job_id, top_k)
