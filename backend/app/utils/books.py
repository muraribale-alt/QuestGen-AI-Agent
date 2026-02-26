from __future__ import annotations

from pathlib import Path


def infer_book_title(paths: list[str]) -> str:
    if not paths:
        return "Uploaded Document"
    first = Path(paths[0]).stem
    return first.replace("_", " ").strip() or "Uploaded Document"
