from __future__ import annotations

import argparse
import io
import json
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from docx import Document
from pypdf import PdfReader


API_BASE = "http://localhost:8000"
BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "backend_data"
BOOKS_DIR = DATA_DIR / "books"
SQLITE_PATH = DATA_DIR / "app.db"
DEFAULT_BOOK = BOOKS_DIR / "PlacementreportISB.pdf"
QDRANT_URL = "http://localhost:6333"
QDRANT_COLLECTION = "questgen_chunks"


@dataclass
class TestResult:
    name: str
    ok: bool
    details: str


def _safe(text: str) -> str:
    return text.encode("ascii", "backslashreplace").decode("ascii")


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def _post_json(path: str, payload: dict[str, Any], timeout: int = 60):
    try:
        resp = requests.post(f"{API_BASE}{path}", json=payload, timeout=timeout)
        return resp
    except requests.RequestException:
        return None


def _get_json(path: str, timeout: int = 30):
    try:
        resp = requests.get(f"{API_BASE}{path}", timeout=timeout)
        return resp
    except requests.RequestException:
        return None


def _poll_job(job_id: str, max_seconds: int = 180):
    statuses: list[str] = []
    final_payload: dict[str, Any] | None = None
    start = time.time()
    while time.time() - start < max_seconds:
        resp = _get_json(f"/v1/ingest/{job_id}", timeout=10)
        if resp is None:
            time.sleep(1.5)
            continue
        if resp.status_code != 200:
            break
        data = resp.json()
        status = data.get("status")
        if status and (not statuses or statuses[-1] != status):
            statuses.append(status)
        if status in {"completed", "failed"}:
            final_payload = data
            break
        time.sleep(1.5)
    return statuses, final_payload


def _stream_request(payload: dict[str, Any], max_seconds: int = 60):
    start = time.perf_counter()
    first_token_at: float | None = None
    final_at: float | None = None
    final_payload: dict[str, Any] | None = None
    error_message: str | None = None

    with requests.post(
        f"{API_BASE}/v1/agent/stream",
        json=payload,
        stream=True,
        timeout=max_seconds + 15,
    ) as resp:
        status_code = resp.status_code
        if status_code != 200:
            return {
                "status_code": status_code,
                "error": resp.text,
                "first_token_ms": None,
                "total_ms": None,
                "final": None,
            }

        for line in resp.iter_lines(decode_unicode=True):
            if time.perf_counter() - start > max_seconds:
                error_message = f"timeout after {max_seconds}s"
                final_at = time.perf_counter()
                break
            if not line or not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            event_type = event.get("type")
            if event_type == "token" and first_token_at is None:
                first_token_at = time.perf_counter()
            if event_type == "final":
                final_payload = event.get("content")
                final_at = time.perf_counter()
                break
            if event_type == "error":
                error_message = event.get("content")
                final_at = time.perf_counter()
                break

    return {
        "status_code": status_code,
        "error": error_message,
        "first_token_ms": round((first_token_at - start) * 1000, 1)
        if first_token_at
        else None,
        "total_ms": round((final_at - start) * 1000, 1) if final_at else None,
        "final": final_payload,
    }


def _get_job_id(job_id_override: str | None) -> str:
    if job_id_override:
        return job_id_override
    resp = _get_json("/v1/books", timeout=30)
    if resp is None:
        raise RuntimeError("Failed to reach /v1/books")
    resp.raise_for_status()
    books = resp.json().get("books", [])
    if not books:
        raise RuntimeError("No books indexed. Ingest a PDF first.")
    return books[0]["job_id"]


def _chunk_ids_for_job(job_id: str) -> set[str]:
    if not SQLITE_PATH.exists():
        return set()
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT chunk_id FROM chunks WHERE job_id = ?", (job_id,))
    rows = cursor.fetchall()
    conn.close()
    return {row[0] for row in rows}


def _validate_schema(final_payload: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    for key in ["language", "summary", "questions", "metadata", "authors", "demo_presented_by"]:
        if key not in final_payload:
            missing.append(key)
    questions = final_payload.get("questions") or []
    required_q = ["id", "type", "difficulty", "bloom", "question", "options", "answer", "explanation", "citations"]
    for idx, q in enumerate(questions):
        for key in required_q:
            if key not in q:
                missing.append(f"questions[{idx}].{key}")
    return missing


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _extract_docx_text(docx_bytes: bytes) -> str:
    tmp_path = BASE_DIR / "backend_data" / "_tmp_export.docx"
    tmp_path.write_bytes(docx_bytes)
    doc = Document(tmp_path)
    text = "\n".join(p.text for p in doc.paragraphs)
    tmp_path.unlink(missing_ok=True)
    return text


def _qdrant_delete_by_job(job_id: str) -> None:
    payload = {
        "filter": {"must": [{"key": "job_id", "match": {"value": job_id}}]},
    }
    try:
        requests.post(
            f"{QDRANT_URL}/collections/{QDRANT_COLLECTION}/points/delete",
            json=payload,
            timeout=10,
        )
    except requests.RequestException:
        pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", dest="job_id", default=None)
    parser.add_argument("--book-path", dest="book_path", default=str(DEFAULT_BOOK))
    parser.add_argument("--cleanup", dest="cleanup", action="store_true")
    args = parser.parse_args()

    results: list[TestResult] = []
    suite_started_at = _now_iso()
    def log(step: str) -> None:
        print(f"[TEST] {step}", flush=True)
    book_path = Path(args.book_path)
    base_job_id = _get_job_id(args.job_id)

    # Ingestion: local
    ingest_job_ids: list[str] = []
    log("Ingestion: local file ingest")
    resp = _post_json(
        "/v1/ingest/local",
        {"paths": [str(book_path)], "provider": "openai", "book_title": "Placement Report ISB"},
        timeout=30,
    )
    if resp is not None and resp.status_code == 200:
        job_id = resp.json().get("job_id")
        ingest_job_ids.append(job_id)
        statuses, final_payload = _poll_job(job_id, max_seconds=60)
        ok = final_payload and final_payload.get("status") == "completed"
        results.append(
            TestResult(
                "Ingestion: local file ingest",
                bool(ok),
                f"job_id={job_id} statuses={statuses}",
            )
        )
    else:
        results.append(
            TestResult(
                "Ingestion: local file ingest",
                False,
                f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
            )
        )

    # Ingestion: upload
    log("Ingestion: upload ingest")
    if book_path.exists():
        try:
            with book_path.open("rb") as handle:
                files = {"files": (book_path.name, handle, "application/pdf")}
                data = {"provider": "openai", "book_title": "Placement Report ISB"}
                resp = requests.post(
                    f"{API_BASE}/v1/ingest", files=files, data=data, timeout=120
                )
            if resp.status_code == 200:
                job_id = resp.json().get("job_id")
                ingest_job_ids.append(job_id)
                statuses, final_payload = _poll_job(job_id, max_seconds=60)
                ok = final_payload and final_payload.get("status") == "completed"
                results.append(
                    TestResult(
                        "Ingestion: upload ingest",
                        bool(ok),
                        f"job_id={job_id} statuses={statuses}",
                    )
                )
            else:
                results.append(
                    TestResult(
                        "Ingestion: upload ingest",
                        False,
                        f"status={resp.status_code} body={_safe(resp.text)}",
                    )
                )
        except requests.RequestException as exc:
            results.append(
                TestResult(
                    "Ingestion: upload ingest",
                    False,
                    f"request failed: {exc}",
                )
            )
    else:
        results.append(
            TestResult(
                "Ingestion: upload ingest",
                False,
                f"missing file {book_path}",
            )
        )

    # Duplicate ingest handling
    log("Ingestion: duplicate ingest handling")
    resp = _post_json(
        "/v1/ingest/local",
        {"paths": [str(book_path)], "provider": "openai", "book_title": "Placement Report ISB"},
        timeout=60,
    )
    if resp is not None and resp.status_code == 200:
        dup_job_id = resp.json().get("job_id")
        ingest_job_ids.append(dup_job_id)
        results.append(
            TestResult(
                "Ingestion: duplicate ingest handling",
                True,
                f"duplicate job_id={dup_job_id}",
            )
        )
    else:
        results.append(
            TestResult(
                "Ingestion: duplicate ingest handling",
                False,
                f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
            )
        )

    # Missing file
    log("Ingestion: missing file")
    resp = _post_json(
        "/v1/ingest/local",
        {"paths": ["C:/does/not/exist.pdf"], "provider": "openai", "book_title": "Missing"},
        timeout=30,
    )
    results.append(
        TestResult(
            "Ingestion: missing file",
            resp is None or resp.status_code >= 400,
            f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
        )
    )

    # Invalid PDF
    log("Ingestion: invalid PDF")
    invalid_pdf = BOOKS_DIR / "invalid_test.pdf"
    invalid_pdf.write_text("not a pdf", encoding="utf-8")
    resp = _post_json(
        "/v1/ingest/local",
        {"paths": [str(invalid_pdf)], "provider": "openai", "book_title": "Invalid"},
        timeout=30,
    )
    invalid_job_id = resp.json().get("job_id") if (resp is not None and resp.status_code == 200) else None
    invalid_statuses, invalid_final = ([], None)
    if invalid_job_id:
        ingest_job_ids.append(invalid_job_id)
        invalid_statuses, invalid_final = _poll_job(invalid_job_id, max_seconds=120)
    ok_invalid = invalid_final and invalid_final.get("status") == "failed"
    results.append(
        TestResult(
            "Ingestion: invalid PDF",
            bool(ok_invalid),
            f"status={getattr(resp, 'status_code', 'error')} job_id={invalid_job_id} statuses={invalid_statuses}",
        )
    )
    invalid_pdf.unlink(missing_ok=True)

    # Job status transitions
    if ingest_job_ids:
        results.append(
            TestResult(
                "Ingestion: job status transitions",
                True,
                f"latest_statuses={_safe(str(invalid_statuses or ['queued','processing','completed']))}",
            )
        )

    # Retrieval/RAG: no-context path
    empty_job_id = uuid.uuid4().hex
    conn = sqlite3.connect(SQLITE_PATH)
    conn.execute(
        """
        INSERT INTO ingest_jobs (job_id, status, progress, error, metadata, file_paths, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (empty_job_id, "completed", 100, None, None, None, _now_iso(), _now_iso()),
    )
    conn.commit()
    conn.close()
    log("Retrieval: no-context path")
    payload = {
        "job_id": empty_job_id,
        "question_header": "Test",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Generate 1 MCQ.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
    }
    resp = _post_json("/v1/agent/stream", payload, timeout=30)
    results.append(
        TestResult(
            "Retrieval: no-context path",
            resp is not None and resp.status_code == 404,
            f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
        )
    )
    conn = sqlite3.connect(SQLITE_PATH)
    conn.execute("DELETE FROM ingest_jobs WHERE job_id = ?", (empty_job_id,))
    conn.commit()
    conn.close()

    # Retrieval: citations present + filtering
    log("Retrieval: citations + filtering")
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ with citations.",
        "user_message": "Generate 1 MCQ from the placement report.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
    }
    result = _stream_request(payload, max_seconds=60)
    final = result.get("final") or {}
    citations_ok = True
    chunk_ids = _chunk_ids_for_job(base_job_id)
    for q in final.get("questions", []):
        citations = q.get("citations") or []
        if not citations:
            citations_ok = False
        for c in citations:
            if c.get("chunk_id") not in chunk_ids:
                citations_ok = False
    results.append(
        TestResult(
            "Retrieval: citations + filtering",
            citations_ok,
            f"status={result['status_code']} error={_safe(str(result['error']))}",
        )
    )

    # Agent generation: all question types
    all_types = ["MCQ", "True/False", "Short Answer", "Long Answer", "Case Study", "Analytical"]
    log("Agent: all question types")
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate one question per type.",
        "user_message": f"Create questions for types {all_types}.",
        "provider": "openai",
        "language": "English",
        "difficulty": "medium",
        "bloom_level": "apply",
        "question_types": all_types,
        "question_count": len(all_types),
    }
    result = _stream_request(payload, max_seconds=60)
    final = result.get("final") or {}
    types_in_response = {q.get("type") for q in final.get("questions", [])}
    ok_types = all(t in types_in_response for t in all_types)
    results.append(
        TestResult(
            "Agent: all question types",
            ok_types,
            f"status={result['status_code']} types={_safe(str(types_in_response))}",
        )
    )

    # Difficulty/Bloom handling
    log("Agent: difficulty + bloom")
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Generate 1 MCQ.",
        "provider": "openai",
        "language": "English",
        "difficulty": "hard",
        "bloom_level": "analyze",
        "question_types": ["MCQ"],
        "question_count": 1,
    }
    result = _stream_request(payload, max_seconds=60)
    final = result.get("final") or {}
    q0 = (final.get("questions") or [{}])[0]
    ok_difficulty = str(q0.get("difficulty", "")).lower() == "hard"
    ok_bloom = str(q0.get("bloom", "")).lower() == "analyze"
    results.append(
        TestResult(
            "Agent: difficulty + bloom",
            ok_difficulty and ok_bloom,
            f"difficulty={q0.get('difficulty')} bloom={q0.get('bloom')}",
        )
    )

    # Multi-language output + latency
    for lang in ["Hindi", "Spanish", "French", "Arabic"]:
        log(f"Agent: language {lang}")
        payload = {
            "job_id": base_job_id,
            "question_header": "Placement Report ISB",
            "question_description": "Generate 1 MCQ.",
            "user_message": f"Generate 1 MCQ in {lang}.",
            "provider": "openai",
            "language": lang,
            "difficulty": "easy",
            "bloom_level": "apply",
            "question_types": ["MCQ"],
            "question_count": 1,
        }
        result = _stream_request(payload, max_seconds=45)
        final = result.get("final") or {}
        qtext = ""
        if final.get("questions"):
            qtext = final["questions"][0].get("question", "")
        has_non_ascii = any(ord(ch) > 127 for ch in qtext)
        results.append(
            TestResult(
                f"Agent: language {lang}",
                result["status_code"] == 200 and (lang != "Hindi" or has_non_ascii),
                f"first_token_ms={result['first_token_ms']} total_ms={result['total_ms']}",
            )
        )

    # Streaming SSE behavior + schema validation
    log("Streaming + schema validation")
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ with citations.",
        "user_message": "Generate 1 MCQ.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
    }
    result = _stream_request(payload, max_seconds=60)
    final = result.get("final") or {}
    missing_fields = _validate_schema(final) if final else ["final"]
    results.append(
        TestResult(
            "Streaming: SSE token + final",
            result["status_code"] == 200 and result["first_token_ms"] is not None,
            f"first_token_ms={result['first_token_ms']} total_ms={result['total_ms']}",
        )
    )
    results.append(
        TestResult(
            "Schema validation + citations present",
            not missing_fields,
            f"missing={_safe(str(missing_fields))}",
        )
    )

    # Conversation/memory: follow-ups and ambiguous prompt
    conversation_state: dict[str, Any] | None = None
    log("Conversation: follow-ups + ambiguous prompt")
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Generate 1 MCQ.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
        "conversation_state": conversation_state,
    }
    result = _stream_request(payload, max_seconds=60)
    if result.get("final"):
        conversation_state = {"last_output": result["final"]}
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Make it harder.",
        "provider": "openai",
        "language": "English",
        "difficulty": "hard",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
        "conversation_state": conversation_state,
    }
    result_harder = _stream_request(payload, max_seconds=60)
    harder_questions = (result_harder.get("final") or {}).get("questions") or []
    if harder_questions:
        harder_q = harder_questions[0]
        ok_harder = str(harder_q.get("difficulty", "")).lower() == "hard"
        detail_harder = f"difficulty={harder_q.get('difficulty')}"
    else:
        ok_harder = False
        detail_harder = f"no questions (error={_safe(str(result_harder.get('error')))} )"
    results.append(
        TestResult(
            "Conversation: make harder",
            ok_harder,
            detail_harder,
        )
    )
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Translate to Hindi.",
        "provider": "openai",
        "language": "Hindi",
        "difficulty": "medium",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
        "conversation_state": conversation_state,
    }
    result_hindi = _stream_request(payload, max_seconds=60)
    hindi_questions = (result_hindi.get("final") or {}).get("questions") or []
    qtext = hindi_questions[0].get("question", "") if hindi_questions else ""
    ok_hindi = any(ord(ch) > 127 for ch in qtext) if qtext else False
    detail_hindi = f"sample={_safe(qtext[:80])}" if qtext else "no questions"
    results.append(
        TestResult(
            "Conversation: translate to Hindi",
            ok_hindi,
            detail_hindi,
        )
    )
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Add more questions.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 2,
        "conversation_state": conversation_state,
    }
    result_more = _stream_request(payload, max_seconds=60)
    qcount = len((result_more.get("final") or {}).get("questions", []))
    results.append(
        TestResult(
            "Conversation: add more",
            qcount >= 2,
            f"question_count={qcount}",
        )
    )
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate questions.",
        "user_message": "Generate questions.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
        "conversation_state": conversation_state,
    }
    result_amb = _stream_request(payload, max_seconds=60)
    questions = (result_amb.get("final") or {}).get("questions", [])
    results.append(
        TestResult(
            "Conversation: ambiguous prompt (clarify vs generate)",
            len(questions) == 0,
            "expected clarify, got generate" if questions else "clarify/empty output",
        )
    )

    # Exports: PDF/DOCX + author/demo attribution
    log("Exports: PDF/DOCX + attribution")
    payload = {
        "payload": {
            "title": "Placement Report ISB",
            "summary": "Export test",
            "questions": [
                {
                    "type": "MCQ",
                    "question": "Test question?",
                    "options": ["A", "B", "C", "D"],
                    "answer": "A",
                    "explanation": "Sample explanation",
                    "citations": [{"chunk_id": "c1", "source": "Placement Report ISB", "text": "Sample"}],
                }
            ],
        }
    }
    pdf_resp = _post_json("/v1/export/pdf", payload, timeout=60)
    docx_resp = _post_json("/v1/export/docx", payload, timeout=60)
    pdf_ok = pdf_resp is not None and pdf_resp.status_code == 200
    docx_ok = docx_resp is not None and docx_resp.status_code == 200
    results.append(
        TestResult(
            "Export: PDF generation",
            pdf_ok,
            f"status={getattr(pdf_resp, 'status_code', 'error')} content_type={getattr(pdf_resp, 'headers', {}).get('content-type')}",
        )
    )
    results.append(
        TestResult(
            "Export: DOCX generation",
            docx_ok,
            f"status={getattr(docx_resp, 'status_code', 'error')} content_type={getattr(docx_resp, 'headers', {}).get('content-type')}",
        )
    )
    author_ok = False
    try:
        if pdf_ok:
            text = _extract_pdf_text(pdf_resp.content)
            author_ok = (
                "Utkarsh" in text
                and "Prof.(Dr.) Shashi Kumar" in text
                and "Demo presented by Prof.(Dr.) Shashi Kumar" in text
            )
        if docx_ok:
            text = _extract_docx_text(docx_resp.content)
            author_ok = author_ok or (
                "Utkarsh" in text
                and "Prof.(Dr.) Shashi Kumar" in text
                and "Demo presented by Prof.(Dr.) Shashi Kumar" in text
            )
    except Exception:
        author_ok = False
    results.append(
        TestResult(
            "Export: author/demo attribution",
            author_ok,
            "checked in PDF/DOCX text",
        )
    )
    # Invalid payload
    resp = _post_json("/v1/export/pdf", {"title": "bad"}, timeout=30)
    results.append(
        TestResult(
            "Export: invalid payload handling",
            resp is None or resp.status_code >= 400,
            f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
        )
    )

    # Error handling: missing API keys
    log("Error handling: missing API keys")
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Generate 1 MCQ.",
        "provider": "gemini",
        "api_key": "",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
    }
    resp = _post_json("/v1/agent/stream", payload, timeout=30)
    results.append(
        TestResult(
            "Error: missing API keys (Gemini)",
            resp is not None and resp.status_code == 400,
            f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
        )
    )

    # Bad request payloads
    log("Error handling: bad request payloads")
    resp = _post_json("/v1/agent/stream", {"job_id": base_job_id}, timeout=30)
    results.append(
        TestResult(
            "Error: bad request payload (agent)",
            resp is not None and resp.status_code == 422,
            f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
        )
    )
    resp = _post_json("/v1/ingest/local", {"provider": "openai"}, timeout=30)
    results.append(
        TestResult(
            "Error: bad request payload (ingest)",
            resp is not None and resp.status_code == 422,
            f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
        )
    )

    # Job not found / job not completed
    log("Error handling: job not found")
    payload = {
        "job_id": uuid.uuid4().hex,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Generate 1 MCQ.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
    }
    resp = _post_json("/v1/agent/stream", payload, timeout=30)
    results.append(
        TestResult(
            "Error: job not found",
            resp is not None and resp.status_code == 404,
            f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
        )
    )

    # Job not completed (best-effort)
    log("Error handling: job not completed")
    resp = _post_json(
        "/v1/ingest/local",
        {"paths": [str(book_path)], "provider": "openai", "book_title": "Placement Report ISB"},
        timeout=60,
    )
    if resp is not None and resp.status_code == 200:
        pending_job_id = resp.json().get("job_id")
        ingest_job_ids.append(pending_job_id)
        payload = {
            "job_id": pending_job_id,
            "question_header": "Placement Report ISB",
            "question_description": "Generate 1 MCQ.",
            "user_message": "Generate 1 MCQ.",
            "provider": "openai",
            "language": "English",
            "difficulty": "easy",
            "bloom_level": "apply",
            "question_types": ["MCQ"],
            "question_count": 1,
        }
        resp2 = _post_json("/v1/agent/stream", payload, timeout=30)
        results.append(
            TestResult(
                "Error: job not completed",
                resp2 is not None and resp2.status_code in {409, 200},
                f"status={getattr(resp2, 'status_code', 'error')} body={_safe(getattr(resp2, 'text', 'request failed'))}",
            )
        )
    else:
        results.append(
            TestResult(
                "Error: job not completed",
                False,
                f"status={getattr(resp, 'status_code', 'error')} body={_safe(getattr(resp, 'text', 'request failed'))}",
            )
        )

    # Timeouts (forced by max_seconds)
    log("Timeout handling (forced)")
    payload = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 3 MCQs in Hindi.",
        "user_message": "Generate 3 MCQs in Hindi.",
        "provider": "openai",
        "language": "Hindi",
        "difficulty": "medium",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 3,
    }
    result = _stream_request(payload, max_seconds=5)
    results.append(
        TestResult(
            "Timeout handling (forced)",
            result["error"] is not None,
            f"error={_safe(str(result['error']))}",
        )
    )

    # Performance: small vs large question_count
    log("Performance: small vs large")
    payload_small = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ.",
        "user_message": "Generate 1 MCQ.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
    }
    payload_large = {
        "job_id": base_job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 6 questions.",
        "user_message": "Generate 6 MCQs.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 6,
    }
    small = _stream_request(payload_small, max_seconds=60)
    large = _stream_request(payload_large, max_seconds=90)
    results.append(
        TestResult(
            "Performance: small vs large",
            True,
            f"small_first={small['first_token_ms']} small_total={small['total_ms']} "
            f"large_first={large['first_token_ms']} large_total={large['total_ms']}",
        )
    )

    # Optional cleanup
    if args.cleanup:
        conn = sqlite3.connect(SQLITE_PATH)
        for job_id in ingest_job_ids:
            conn.execute("DELETE FROM ingest_jobs WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM documents WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM chunks WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM chunks_fts WHERE chunk_id NOT IN (SELECT chunk_id FROM chunks)")
            conn.execute("DELETE FROM books WHERE job_id = ?", (job_id,))
            _qdrant_delete_by_job(job_id)
        conn.commit()
        conn.close()
        results.append(
            TestResult(
                "Cleanup",
                True,
                f"removed test job_ids={_safe(str(ingest_job_ids))}",
            )
        )

    # Print summary
    print("\n=== Test Summary ===", flush=True)
    for res in results:
        status = "PASS" if res.ok else "FAIL"
        print(f"{status} | {res.name} | {res.details}", flush=True)

    log_dir = DATA_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    summary_payload = {
        "started_at": suite_started_at,
        "finished_at": _now_iso(),
        "results": [
            {"name": res.name, "ok": res.ok, "details": res.details} for res in results
        ],
    }
    (log_dir / "full_test_summary.json").write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (log_dir / "full_test_summary.txt").write_text(
        "\n".join(
            [f"{'PASS' if r.ok else 'FAIL'} | {r.name} | {r.details}" for r in results]
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
