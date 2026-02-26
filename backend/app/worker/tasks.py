from __future__ import annotations

import uuid
from pathlib import Path

from app.core.config import settings
import logging

from app.rag.chunking import chunk_documents, estimate_tokens
from app.rag.embedding import GeminiEmbeddingProvider, OpenAIEmbeddingProvider
from app.rag.qdrant_store import ensure_collection, upsert_vectors
from app.storage.repository import (
    insert_chunks,
    insert_document,
    find_book_by_job_id,
    update_job_progress,
    update_job_status,
)
from app.utils.pdf import extract_pdf_documents
from app.utils.grobid import extract_grobid_documents
from app.worker.celery_app import celery_app


def _select_embedder(provider: str) -> OpenAIEmbeddingProvider | GeminiEmbeddingProvider:
    if provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("Gemini API key missing")
        return GeminiEmbeddingProvider(api_key=settings.gemini_api_key)
    if not settings.openai_api_key:
        raise RuntimeError("OpenAI API key missing")
    return OpenAIEmbeddingProvider(api_key=settings.openai_api_key)


@celery_app.task
def process_ingest_job(job_id: str, file_paths: list[str], provider: str) -> None:
    try:
        update_job_status(job_id, "processing")
        embedder = _select_embedder(provider)
        book_entry = find_book_by_job_id(job_id)
        fallback_title = book_entry.get("title") if book_entry else None
        logger = logging.getLogger("questgen.ingest")

        total_files = max(1, len(file_paths))
        vector_initialized = False
        batch_size = settings.embedding_batch_size

        for idx, file_path in enumerate(file_paths):
            doc_title = fallback_title or Path(file_path).stem
            documents = []
            if settings.grobid_enabled:
                documents = extract_grobid_documents(file_path)
            if not documents:
                if settings.grobid_enabled:
                    logger.info(
                        "GROBID extraction empty; falling back to PDF text."
                    )
                documents = extract_pdf_documents(file_path, title=doc_title)
            if not documents:
                continue

            for doc in documents:
                doc.setdefault("title", doc_title)
                doc.setdefault("content_type", "text")
                doc_id = uuid.uuid4().hex
                insert_document(
                    doc_id=doc_id,
                    job_id=job_id,
                    page_num=doc.get("page_num"),
                    section=doc.get("section"),
                    content=doc.get("content"),
                    metadata={
                        "source": file_path,
                        "title": doc.get("title"),
                        "content_type": doc.get("content_type"),
                        "section_heading": doc.get("section"),
                    },
                )

                chunks = chunk_documents([doc])
                if not chunks:
                    continue

                for chunk in chunks:
                    chunk_id = uuid.uuid4().hex
                    chunk["chunk_id"] = chunk_id
                    chunk["doc_id"] = doc_id
                    chunk["job_id"] = job_id
                    chunk["page_num"] = doc.get("page_num")
                    chunk["section"] = doc.get("section")
                    chunk["metadata"] = {
                        **(chunk.get("metadata") or {}),
                        "job_id": job_id,
                        "source": file_path,
                        "title": doc.get("title"),
                        "section_heading": doc.get("section"),
                        "page_num": doc.get("page_num"),
                        "content_type": doc.get("content_type"),
                    }

                for i in range(0, len(chunks), batch_size):
                    batch = chunks[i : i + batch_size]
                    texts = [chunk["content"] for chunk in batch]
                    embeddings = run_async_embed(embedder, texts)
                    if embeddings and not vector_initialized:
                        ensure_collection(len(embeddings[0]))
                        vector_initialized = True
                    for chunk, embedding in zip(batch, embeddings):
                        chunk["embedding"] = embedding
                        chunk["token_count"] = estimate_tokens(chunk["content"])
                        chunk["metadata"] = {
                            **(chunk.get("metadata") or {}),
                            "job_id": job_id,
                        }
                    upsert_vectors(batch)
                    insert_chunks(batch)

            progress = int(((idx + 1) / total_files) * 90)
            update_job_progress(job_id, progress)

        if not vector_initialized:
            raise RuntimeError("No text extracted from PDF.")

        update_job_progress(job_id, 100)
        update_job_status(job_id, "completed")
    except Exception as exc:  # pragma: no cover
        update_job_status(job_id, "failed", error=str(exc))


def run_async_embed(embedder, texts: list[str]) -> list[list[float]]:
    import asyncio

    return asyncio.run(embedder.embed(texts))
