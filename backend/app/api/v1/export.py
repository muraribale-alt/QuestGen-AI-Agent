from __future__ import annotations

import io
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.constants import AUTHORS, DEMO_PRESENTED_BY
from app.export.pdf import build_pdf
from app.export.docx import build_docx

router = APIRouter()


class ExportRequest(BaseModel):
    payload: dict


@router.post("/export/pdf")
async def export_pdf(request: ExportRequest):
    try:
        payload = dict(request.payload)
        if not payload.get("authors"):
            payload["authors"] = AUTHORS
        if not payload.get("demo_presented_by"):
            payload["demo_presented_by"] = DEMO_PRESENTED_BY
        pdf_bytes = build_pdf(payload)
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=questgen.pdf"},
        )
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/export/docx")
async def export_docx(request: ExportRequest):
    try:
        payload = dict(request.payload)
        if not payload.get("authors"):
            payload["authors"] = AUTHORS
        if not payload.get("demo_presented_by"):
            payload["demo_presented_by"] = DEMO_PRESENTED_BY
        docx_bytes = build_docx(payload)
        return StreamingResponse(
            io.BytesIO(docx_bytes),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": "attachment; filename=questgen.docx"},
        )
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(exc))
