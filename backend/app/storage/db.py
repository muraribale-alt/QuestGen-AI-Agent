from __future__ import annotations

import os
import sqlite3
from typing import Iterable

from app.core.config import settings


def get_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(settings.sqlite_path), exist_ok=True)
    conn = sqlite3.connect(settings.sqlite_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def _execute_batch(conn: sqlite3.Connection, statements: Iterable[str]) -> None:
    cursor = conn.cursor()
    for stmt in statements:
        cursor.execute(stmt)
    conn.commit()


def initialize_db() -> None:
    conn = get_connection()
    _execute_batch(
        conn,
        [
            """
            CREATE TABLE IF NOT EXISTS ingest_jobs (
                job_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                metadata TEXT,
                file_paths TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS documents (
                doc_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                page_num INTEGER,
                section TEXT,
                content TEXT,
                metadata TEXT
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id TEXT PRIMARY KEY,
                doc_id TEXT NOT NULL,
                job_id TEXT NOT NULL,
                page_num INTEGER,
                section TEXT,
                content TEXT,
                token_count INTEGER,
                metadata TEXT
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS books (
                book_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                job_id TEXT NOT NULL,
                file_paths TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """,
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts
            USING fts5(chunk_id, content, tokenize="porter");
            """,
        ],
    )
    conn.close()
