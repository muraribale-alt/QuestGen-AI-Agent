from __future__ import annotations

from app.storage.db import get_connection


def keyword_search(query: str, job_id: str, limit: int) -> list[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT chunks_fts.chunk_id, chunks_fts.content, bm25(chunks_fts) AS score
            FROM chunks_fts
            JOIN chunks ON chunks_fts.chunk_id = chunks.chunk_id
            WHERE chunks_fts MATCH ? AND chunks.job_id = ?
            ORDER BY score ASC
            LIMIT ?
            """,
            (query, job_id, limit),
        )
        rows = cursor.fetchall()
    except Exception:
        rows = []
    finally:
        conn.close()

    results = []
    for row in rows:
        results.append(
            {
                "chunk_id": row["chunk_id"],
                "content": row["content"],
                "score": float(row["score"]),
            }
        )
    return results
