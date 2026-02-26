from __future__ import annotations

from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel

from app.core.config import settings
from app.storage.files import save_local_files, save_uploads
from app.storage.repository import (
    create_book_entry,
    create_ingest_job,
    find_book_by_title,
    get_job,
    has_chunks_for_job,
)
from app.utils.books import infer_book_title
from app.worker.tasks import process_ingest_job

router = APIRouter()


class LocalIngestRequest(BaseModel):
    paths: list[str]
    provider: str = "openai"
    book_title: str | None = None


@router.post("/ingest")
async def ingest_files(
    files: list[UploadFile] = File(...),
    provider: str = "openai",
    book_title: str | None = None,
):
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")
    resolved_title = book_title or infer_book_title(
        [file.filename or "" for file in files]
    )
    existing_job_id = _find_existing_job_id(resolved_title)
    if existing_job_id:
        return {"job_id": existing_job_id, "status": "already_ingested"}
    saved_paths = await save_uploads(files)
    job_id = _enqueue_job(saved_paths, provider=provider, book_title=resolved_title)
    return {"job_id": job_id, "status": "queued"}


@router.post("/ingest/local")
async def ingest_local(request: LocalIngestRequest):
    if not settings.allow_local_ingest:
        raise HTTPException(status_code=403, detail="Local ingest is disabled")
    resolved_title = request.book_title or infer_book_title(request.paths)
    existing_job_id = _find_existing_job_id(resolved_title)
    if existing_job_id:
        return {"job_id": existing_job_id, "status": "already_ingested"}
    try:
        saved_paths = save_local_files(request.paths)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job_id = _enqueue_job(
        saved_paths, provider=request.provider, book_title=resolved_title
    )
    return {"job_id": job_id, "status": "queued"}


@router.get("/ingest/{job_id}")
async def ingest_status(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "progress": job["progress"],
        "error": job["error"],
    }


def _enqueue_job(saved_paths: list[str], provider: str, book_title: str) -> str:
    import uuid

    job_id = uuid.uuid4().hex
    create_ingest_job(job_id, saved_paths, metadata={"provider": provider})
    create_book_entry(job_id, book_title, saved_paths)
    process_ingest_job.delay(job_id, saved_paths, provider)
    return job_id


def _find_existing_job_id(title: str) -> str | None:
    if not title:
        return None
    existing_book = find_book_by_title(title)
    if not existing_book:
        return None
    job_id = existing_book.get("job_id")
    if not job_id or not has_chunks_for_job(job_id):
        return None
    job = get_job(job_id)
    if job and job.get("status") == "completed":
        return job_id
    return None
