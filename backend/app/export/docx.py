from __future__ import annotations

from io import BytesIO

from docx import Document


def build_docx(payload: dict) -> bytes:
    document = Document()
    document.add_heading(payload.get("summary", "Generated Questions"), level=1)
    authors = ", ".join(payload.get("authors", []))
    if authors:
        document.add_paragraph(f"Authors: {authors}")
    demo_by = payload.get("demo_presented_by")
    if demo_by:
        document.add_paragraph(f"Demo presented by: {demo_by}")

    for idx, question in enumerate(payload.get("questions", []), start=1):
        document.add_paragraph(f"{idx}. {question.get('question', '')}")
        for option in question.get("options", []):
            document.add_paragraph(f"- {option}", style="List Bullet")
        if question.get("answer"):
            document.add_paragraph(f"Answer: {question['answer']}")
        if question.get("explanation"):
            document.add_paragraph(f"Explanation: {question['explanation']}")
        citations = question.get("citations", [])
        if citations:
            cite = ", ".join(
                f"p{c.get('page')}" for c in citations if c.get("page")
            )
            document.add_paragraph(f"Citations: {cite}")

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()
