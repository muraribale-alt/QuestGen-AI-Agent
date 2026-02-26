from __future__ import annotations

import logging
from io import BytesIO
from typing import Optional

from app.core.config import settings

logger = logging.getLogger("questgen.pix2tex")

_model = None


def _get_model():
    global _model
    if _model is not None:
        return _model
    try:
        from pix2tex.cli import LatexOCR  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        logger.warning("Pix2Tex import failed.", exc_info=exc)
        return None
    try:
        _model = LatexOCR()
    except Exception as exc:  # pragma: no cover - model init failure
        logger.warning("Pix2Tex model init failed.", exc_info=exc)
        return None
    return _model


def ocr_equation_from_bytes(image_bytes: bytes) -> Optional[str]:
    if not settings.pix2tex_enabled:
        return None
    model = _get_model()
    if model is None:
        return None
    try:
        from PIL import Image  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        logger.warning("Pillow import failed.", exc_info=exc)
        return None
    try:
        image = Image.open(BytesIO(image_bytes)).convert("RGB")
    except Exception as exc:  # pragma: no cover - image decode failure
        logger.warning("Pix2Tex image decode failed.", exc_info=exc)
        return None
    try:
        latex = model(image)
    except Exception as exc:  # pragma: no cover - OCR failure
        logger.warning("Pix2Tex OCR failed.", exc_info=exc)
        return None
    if not latex:
        return None
    return str(latex).strip()
