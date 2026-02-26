from __future__ import annotations

from fastapi import APIRouter

from app.storage.repository import get_job, has_chunks_for_job, list_books

router = APIRouter()


@router.get("/books")
async def get_books():
    books = list_books()
    enriched = []
    for book in books:
        job_id = book.get("job_id")
        job = get_job(job_id) if job_id else None
        enriched.append(
            {
                **book,
                "status": job.get("status") if job else "unknown",
                "progress": job.get("progress") if job else None,
                "error": job.get("error") if job else None,
                "has_chunks": has_chunks_for_job(job_id) if job_id else False,
            }
        )
    return {"books": enriched}
