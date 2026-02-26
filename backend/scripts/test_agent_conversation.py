from __future__ import annotations

import argparse
import json
import time
from typing import Any

import requests


API_BASE = "http://localhost:8000"


def _get_job_id(job_id_override: str | None) -> str:
    if job_id_override:
        return job_id_override
    resp = requests.get(f"{API_BASE}/v1/books", timeout=5)
    resp.raise_for_status()
    books = resp.json().get("books", [])
    if not books:
        raise RuntimeError("No books indexed. Ingest a PDF first.")
    return books[0]["job_id"]


def _stream_request(payload: dict[str, Any], *, max_seconds: int = 60) -> dict[str, Any]:
    start = time.perf_counter()
    first_token_at: float | None = None
    final_at: float | None = None
    final_payload: dict[str, Any] | None = None
    error_message: str | None = None

    with requests.post(
        f"{API_BASE}/v1/agent/stream",
        json=payload,
        stream=True,
        timeout=120,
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


def _summarize_result(label: str, result: dict[str, Any]) -> None:
    final_payload = result.get("final") or {}
    questions = final_payload.get("questions", [])
    difficulty = questions[0].get("difficulty") if questions else None
    language = final_payload.get("language")
    print(
        f"{label}: status={result['status_code']} "
        f"first_token_ms={result['first_token_ms']} total_ms={result['total_ms']} "
        f"questions={len(questions)} language={language} difficulty={difficulty} "
        f"error={result['error']}",
        flush=True,
    )
    if questions:
        sample = questions[0].get("question") or ""
        sample = sample.replace("\n", " ").strip()
        if len(sample) > 140:
            sample = f"{sample[:140]}..."
        safe_sample = sample.encode("ascii", "backslashreplace").decode("ascii")
        print(f"{label} sample: {safe_sample}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", dest="job_id", default=None)
    args = parser.parse_args()

    job_id = _get_job_id(args.job_id)
    print(f"Using job_id: {job_id}", flush=True)

    conversation_state: dict[str, Any] | None = None

    # Turn 1: baseline generation
    payload_1 = {
        "job_id": job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ with explanations and citations.",
        "user_message": "Generate 1 MCQ from the placement report.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
        "conversation_state": conversation_state,
    }
    result_1 = _stream_request(payload_1, max_seconds=60)
    _summarize_result("Turn 1 (baseline)", result_1)
    if result_1.get("final"):
        conversation_state = {"last_output": result_1["final"]}

    # Turn 2: user asks for Hindi + medium difficulty
    payload_2 = {
        "job_id": job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate 1 MCQ with explanations and citations.",
        "user_message": "Do it in Hindi and make the difficulty medium.",
        "provider": "openai",
        "language": "Hindi",
        "difficulty": "medium",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
        "conversation_state": conversation_state,
    }
    result_2 = _stream_request(payload_2, max_seconds=60)
    _summarize_result("Turn 2 (Hindi + medium)", result_2)
    if result_2.get("final"):
        conversation_state = {"last_output": result_2["final"]}

    # Turn 3: ambiguous prompt to check clarifications
    payload_3 = {
        "job_id": job_id,
        "question_header": "Placement Report ISB",
        "question_description": "Generate questions with explanations and citations.",
        "user_message": "Generate questions.",
        "provider": "openai",
        "language": "English",
        "difficulty": "easy",
        "bloom_level": "apply",
        "question_types": ["MCQ"],
        "question_count": 1,
        "conversation_state": conversation_state,
    }
    result_3 = _stream_request(payload_3, max_seconds=60)
    _summarize_result("Turn 3 (ambiguous prompt)", result_3)


if __name__ == "__main__":
    main()
