from __future__ import annotations

from typing import Iterable
from pathlib import Path
import logging

from pypdf import PdfReader

from app.core.config import settings
from app.utils.models import PageText
from app.utils.ocr import ocr_pdf
from app.utils.pix2tex import ocr_equation_from_bytes

logger = logging.getLogger("questgen.pdf")


def _infer_section(text: str) -> str | None:
    for line in text.splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        if len(cleaned.split()) <= 8:
            return cleaned
        return cleaned[:80]
    return None


def extract_pdf_text(file_path: str) -> list[PageText]:
    reader = PdfReader(file_path)
    pages: list[PageText] = []
    for index, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        section = _infer_section(text)
        pages.append(PageText(page_num=index + 1, text=text, section=section))

    total_text = "".join(page.text for page in pages).strip()
    if settings.ocr_enabled and len(total_text) < settings.ocr_min_text_chars:
        return ocr_pdf(file_path)
    return pages


def page_texts_to_documents(pages: Iterable[PageText], title: str | None = None) -> list[dict]:
    documents: list[dict] = []
    for page in pages:
        documents.append(
            {
                "page_num": page.page_num,
                "content": page.text,
                "section": page.section,
                "title": title,
            }
        )
    return documents


def extract_pdf_documents(file_path: str, title: str | None = None) -> list[dict]:
    if settings.pymupdf_enabled:
        documents = _extract_with_pymupdf(file_path, title)
        if documents:
            return documents
    pages = extract_pdf_text(file_path)
    return page_texts_to_documents(pages, title=title)


def _extract_with_pymupdf(file_path: str, title: str | None = None) -> list[dict]:
    try:
        import fitz  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        logger.warning("PyMuPDF import failed.", exc_info=exc)
        return []

    try:
        doc = fitz.open(file_path)
    except Exception as exc:  # pragma: no cover - open failure
        logger.warning("PyMuPDF open failed.", exc_info=exc)
        return []

    documents: list[dict] = []
    fallback_title = title or Path(file_path).stem
    max_images = max(0, settings.pix2tex_max_images_per_page)

    for index, page in enumerate(doc):
        page_num = index + 1
        text = page.get_text("text") or ""
        section = _infer_section(text)
        cleaned = text.strip()
        if cleaned:
            documents.append(
                {
                    "page_num": page_num,
                    "content": cleaned,
                    "section": section,
                    "title": fallback_title,
                    "content_type": "text",
                }
            )

        images = page.get_images(full=True) or []
        if settings.pix2tex_enabled and max_images:
            for img_index, img in enumerate(images[:max_images]):
                xref = img[0]
                try:
                    base = doc.extract_image(xref)
                except Exception as exc:  # pragma: no cover - image extraction failure
                    logger.warning("PyMuPDF image extract failed.", exc_info=exc)
                    continue
                image_bytes = base.get("image")
                if not image_bytes:
                    continue
                latex = ocr_equation_from_bytes(image_bytes)
                if latex:
                    documents.append(
                        {
                            "page_num": page_num,
                            "content": f"$$ {latex} $$",
                            "section": section,
                            "title": fallback_title,
                            "content_type": "equation",
                        }
                    )
                else:
                    documents.append(
                        {
                            "page_num": page_num,
                            "content": f"Figure image extracted from page {page_num}.",
                            "section": section,
                            "title": fallback_title,
                            "content_type": "figure",
                        }
                    )

    total_text = "".join(
        doc_item.get("content", "")
        for doc_item in documents
        if doc_item.get("content_type") == "text"
    ).strip()
    if settings.ocr_enabled and len(total_text) < settings.ocr_min_text_chars:
        pages = ocr_pdf(file_path)
        documents = page_texts_to_documents(pages, title=fallback_title)

    return documents
