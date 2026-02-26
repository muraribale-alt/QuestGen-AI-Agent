from __future__ import annotations

import json
from typing import Any

from app.rag.embedding import EmbeddingProvider
from app.rag.retriever import hybrid_retrieve


class RetrievalAgent:
    def __init__(self, top_k: int) -> None:
        self.top_k = top_k

    async def retrieve(
        self,
        query: str,
        job_id: str,
        embedder: EmbeddingProvider,
        coverage_mode: bool = False,
    ) -> list[dict[str, Any]]:
        chunks = await hybrid_retrieve(
            query=query,
            job_id=job_id,
            embedder=embedder,
            top_k=self.top_k,
        )
        enriched = [self._with_metadata(chunk) for chunk in chunks]
        if coverage_mode:
            return self._interleave_by_section(enriched)[: self.top_k]
        return enriched

    def _with_metadata(self, chunk: dict[str, Any]) -> dict[str, Any]:
        metadata = chunk.get("metadata")
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except json.JSONDecodeError:
                metadata = {}
        chunk["metadata"] = metadata or {}
        return chunk

    def _interleave_by_section(self, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for chunk in chunks:
            section = chunk.get("section") or chunk.get("metadata", {}).get("section") or "unknown"
            buckets.setdefault(section, []).append(chunk)
        ordered: list[dict[str, Any]] = []
        while any(buckets.values()):
            for section in list(buckets.keys()):
                if buckets[section]:
                    ordered.append(buckets[section].pop(0))
        return ordered
