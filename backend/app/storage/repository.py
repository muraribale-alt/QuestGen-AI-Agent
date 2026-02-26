from __future__ import annotations

import json
from datetime import datetime
from typing import Iterable

from app.storage.db import get_connection


def _utc_now() -> str:
    return datetime.utcnow().isoformat()


def create_ingest_job(job_id: str, file_paths: list[str], metadata: dict) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    now = _utc_now()
    cursor.execute(
        """
        INSERT INTO ingest_jobs (job_id, status, progress, metadata, file_paths, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            job_id,
            "queued",
            0,
            json.dumps(metadata),
            json.dumps(file_paths),
            now,
            now,
        ),
    )
    conn.commit()
    conn.close()


def update_job_status(job_id: str, status: str, error: str | None = None) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE ingest_jobs
        SET status = ?, error = ?, updated_at = ?
        WHERE job_id = ?
        """,
        (status, error, _utc_now(), job_id),
    )
    conn.commit()
    conn.close()


def update_job_progress(job_id: str, progress: int) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE ingest_jobs
        SET progress = ?, updated_at = ?
        WHERE job_id = ?
        """,
        (progress, _utc_now(), job_id),
    )
    conn.commit()
    conn.close()


def get_job(job_id: str) -> dict | None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM ingest_jobs WHERE job_id = ?", (job_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return dict(row)


def insert_document(
    doc_id: str,
    job_id: str,
    page_num: int | None,
    section: str | None,
    content: str,
    metadata: dict,
) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO documents (doc_id, job_id, page_num, section, content, metadata)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (doc_id, job_id, page_num, section, content, json.dumps(metadata)),
    )
    conn.commit()
    conn.close()


def insert_chunks(chunks: Iterable[dict]) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.executemany(
        """
        INSERT INTO chunks (chunk_id, doc_id, job_id, page_num, section, content, token_count, metadata)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                chunk["chunk_id"],
                chunk["doc_id"],
                chunk["job_id"],
                chunk.get("page_num"),
                chunk.get("section"),
                chunk["content"],
                chunk.get("token_count", 0),
                json.dumps(chunk.get("metadata", {})),
            )
            for chunk in chunks
        ],
    )
    cursor.executemany(
        "INSERT INTO chunks_fts (chunk_id, content) VALUES (?, ?)",
        [(chunk["chunk_id"], chunk["content"]) for chunk in chunks],
    )
    conn.commit()
    conn.close()


def fetch_chunks_by_ids(chunk_ids: list[str]) -> list[dict]:
    if not chunk_ids:
        return []
    conn = get_connection()
    cursor = conn.cursor()
    placeholders = ",".join("?" for _ in chunk_ids)
    cursor.execute(
        f"SELECT * FROM chunks WHERE chunk_id IN ({placeholders})",
        chunk_ids,
    )
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def fetch_chunks_for_job(job_id: str, limit: int) -> list[dict]:
    if not job_id:
        return []
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT * FROM chunks
        WHERE job_id = ?
        ORDER BY
            CASE WHEN page_num IS NULL THEN 1 ELSE 0 END,
            page_num,
            rowid
        LIMIT ?
        """,
        (job_id, limit),
    )
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def create_book_entry(job_id: str, title: str, file_paths: list[str]) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO books (book_id, title, job_id, file_paths, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            job_id,
            title,
            job_id,
            json.dumps(file_paths),
            _utc_now(),
        ),
    )
    conn.commit()
    conn.close()


def list_books() -> list[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM books ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def find_book_by_title(title: str) -> dict | None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT * FROM books
        WHERE lower(title) = lower(?)
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (title,),
    )
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return dict(row)


def find_book_by_job_id(job_id: str) -> dict | None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT * FROM books
        WHERE job_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (job_id,),
    )
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return dict(row)


def has_chunks_for_job(job_id: str) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM chunks WHERE job_id = ? LIMIT 1",
        (job_id,),
    )
    row = cursor.fetchone()
    conn.close()
    return row is not None
