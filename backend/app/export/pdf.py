from __future__ import annotations

from io import BytesIO
from typing import Any

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def build_pdf(payload: dict) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    y = height - 50

    title = payload.get("summary", "Generated Questions")
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(40, y, title[:100])
    y -= 30
    pdf.setFont("Helvetica", 10)
    authors = ", ".join(payload.get("authors", []))
    if authors:
        pdf.drawString(40, y, f"Authors: {authors}")
        y -= 14
    demo_by = payload.get("demo_presented_by")
    if demo_by:
        pdf.drawString(40, y, f"Demo presented by: {demo_by}")
        y -= 20

    for idx, question in enumerate(payload.get("questions", []), start=1):
        q_text = question.get("question", "")
        pdf.drawString(40, y, f"{idx}. {q_text[:120]}")
        y -= 16
        for option in question.get("options", []):
            pdf.drawString(60, y, f"- {option[:110]}")
            y -= 14
        answer = question.get("answer")
        if answer:
            pdf.drawString(60, y, f"Answer: {answer}")
            y -= 14
        explanation = question.get("explanation")
        if explanation:
            pdf.drawString(60, y, f"Explanation: {explanation[:110]}")
            y -= 14
        citations = question.get("citations", [])
        if citations:
            cite = ", ".join(
                f"p{c.get('page')}" for c in citations if c.get("page")
            )
            pdf.drawString(60, y, f"Citations: {cite}")
            y -= 16
        y -= 8
        if y < 80:
            pdf.showPage()
            pdf.setFont("Helvetica", 10)
            y = height - 50

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
