from __future__ import annotations

from typing import List

from app.utils.models import PageText


def ocr_pdf(file_path: str) -> List[PageText]:
    try:
        from pdf2image import convert_from_path  # type: ignore
        import pytesseract  # type: ignore
    except Exception as exc:  # pragma: no cover - optional deps
        raise RuntimeError(
            "OCR dependencies missing. Install pdf2image and pytesseract, and "
            "ensure poppler and tesseract are available."
        ) from exc

    pages = convert_from_path(file_path)
    results: List[PageText] = []
    for idx, image in enumerate(pages):
        text = pytesseract.image_to_string(image)
        results.append(PageText(page_num=idx + 1, text=text, section=None))
    return results
