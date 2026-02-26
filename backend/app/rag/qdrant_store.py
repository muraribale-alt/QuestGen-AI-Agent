from __future__ import annotations

from typing import Iterable
import logging
from uuid import uuid4

from qdrant_client import QdrantClient
from qdrant_client.http import models as rest

from app.core.config import settings

logger = logging.getLogger(__name__)


def get_qdrant_client() -> QdrantClient:
    return QdrantClient(url=settings.qdrant_url)


def ensure_collection(vector_size: int) -> None:
    client = get_qdrant_client()
    collections = client.get_collections().collections
    exists = any(col.name == settings.qdrant_collection for col in collections)
    if not exists:
        client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=rest.VectorParams(
                size=vector_size, distance=rest.Distance.COSINE
            ),
        )


def upsert_vectors(chunks: Iterable[dict]) -> None:
    points = []
    for chunk in chunks:
        point_id = chunk.get("chunk_id") or str(uuid4())
        payload = {
            "chunk_id": chunk.get("chunk_id", point_id),
            "job_id": chunk.get("job_id"),
            "doc_id": chunk.get("doc_id"),
            "page_num": chunk.get("page_num"),
            "section": chunk.get("section"),
            "content": chunk.get("content"),
        }
        payload.update(chunk.get("metadata") or {})
        points.append(
            rest.PointStruct(
                id=point_id,
                vector=chunk["embedding"],
                payload=payload,
            )
        )
    if points:
        client = get_qdrant_client()
        client.upsert(collection_name=settings.qdrant_collection, points=points)


def search_vectors(
    query_embedding: list[float],
    job_id: str,
    limit: int,
) -> list[dict]:
    client = get_qdrant_client()
    try:
        collections = client.get_collections().collections
        exists = any(col.name == settings.qdrant_collection for col in collections)
        if not exists:
            logger.info(
                "Qdrant collection missing; skipping vector search.",
            )
            return []
        results = client.search(
            collection_name=settings.qdrant_collection,
            query_vector=query_embedding,
            limit=limit,
            with_payload=True,
            query_filter=rest.Filter(
                must=[rest.FieldCondition(key="job_id", match=rest.MatchValue(value=job_id))]
            ),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Qdrant search failed; returning empty result.", exc_info=exc)
        return []
    matches: list[dict] = []
    for result in results:
        payload = result.payload or {}
        matches.append(
            {
                "chunk_id": payload.get("chunk_id"),
                "job_id": payload.get("job_id"),
                "doc_id": payload.get("doc_id"),
                "page_num": payload.get("page_num"),
                "section": payload.get("section") or payload.get("section_heading"),
                "title": payload.get("title"),
                "content_type": payload.get("content_type"),
                "content": payload.get("content"),
                "score": result.score,
            }
        )
    return matches
