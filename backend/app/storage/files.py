from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Iterable

import aiofiles
from fastapi import UploadFile

from app.core.config import settings


async def save_uploads(files: Iterable[UploadFile]) -> list[str]:
    os.makedirs(settings.file_store, exist_ok=True)
    saved_paths: list[str] = []
    for file in files:
        suffix = Path(file.filename or "").suffix or ".pdf"
        file_id = f"{uuid.uuid4().hex}{suffix}"
        target_path = os.path.join(settings.file_store, file_id)
        async with aiofiles.open(target_path, "wb") as out_file:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                await out_file.write(chunk)
        saved_paths.append(target_path)
    return saved_paths


def save_local_files(paths: list[str]) -> list[str]:
    os.makedirs(settings.books_dir, exist_ok=True)
    saved_paths: list[str] = []
    books_root = Path(settings.books_dir).resolve()
    for path in paths:
        source = Path(path)
        if not source.exists():
            raise FileNotFoundError(f"File not found: {path}")
        if source.resolve().parent == books_root:
            saved_paths.append(str(source))
            continue
        suffix = source.suffix or ".pdf"
        file_id = f"{uuid.uuid4().hex}{suffix}"
        target_path = os.path.join(settings.books_dir, file_id)
        with source.open("rb") as in_file, open(target_path, "wb") as out_file:
            while True:
                chunk = in_file.read(1024 * 1024)
                if not chunk:
                    break
                out_file.write(chunk)
        saved_paths.append(target_path)
    return saved_paths
