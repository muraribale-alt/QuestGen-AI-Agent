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
    event_count = 0
    max_events = 4000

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
                "questions": None,
            }

        for line in resp.iter_lines(decode_unicode=True):
            event_count += 1
            if time.perf_counter() - start > max_seconds:
                error_message = f"timeout after {max_seconds}s"
                final_at = time.perf_counter()
                break
            if event_count > max_events:
                error_message = f"max events reached ({max_events})"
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
        "questions": len(final_payload.get("questions", []))
        if final_payload
        else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", dest="job_id", default=None)
    parser.add_argument("--languages", dest="languages", default=None)
    parser.add_argument("--split", dest="split", action="store_true")
    args = parser.parse_args()

    job_id = _get_job_id(args.job_id)
    question_types = [
        "MCQ",
        "True/False",
        "Short Answer",
        "Long Answer",
        "Case Study",
        "Analytical",
    ]
    languages = (
        [lang.strip() for lang in args.languages.split(",") if lang.strip()]
        if args.languages
        else ["English", "Hindi", "Spanish", "French", "Arabic"]
    )

    print(f"Using job_id: {job_id}", flush=True)
    print(f"Question types: {question_types}", flush=True)
    print("", flush=True)

    type_groups = (
        [question_types[:3], question_types[3:]] if args.split else [question_types]
    )

    for language in languages:
        for group in type_groups:
            payload = {
                "job_id": job_id,
                "question_header": "Placement Report ISB",
                "question_description": (
                    "Generate exactly one question per type in the given order, "
                    "with short explanations and citations."
                ),
                "user_message": (
                    f"Create one question for each type {group} "
                    f"based on the placement report, in {language}. "
                    "Keep questions concise."
                ),
                "provider": "openai",
                "language": language,
                "difficulty": "easy",
                "bloom_level": "apply",
                "question_types": group,
                "question_count": len(group),
            }
            label = f"{language} ({', '.join(group)})"
            print(f"Running language: {label}", flush=True)
            result = _stream_request(payload, max_seconds=60)
            print(
                f"[{label}] status={result['status_code']} "
                f"first_token_ms={result['first_token_ms']} "
                f"total_ms={result['total_ms']} "
                f"questions={result['questions']} "
                f"error={result['error']}"
            , flush=True)


if __name__ == "__main__":
    main()
