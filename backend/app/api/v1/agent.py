from __future__ import annotations

import json
import re
from typing import AsyncGenerator, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agents.controller import (
    build_generation_messages,
    build_chat_messages,
    build_refinement_messages,
)
from app.agents.citation_formatter import CitationFormatterAgent
from app.agents.orchestrator import Orchestrator
from app.agents.parameter_validator import ParameterValidatorAgent
from app.agents.reflection_agent import ReflectionAgent
from app.agents.session import session_store
from app.agents.retrieval_agent import RetrievalAgent
from app.core.constants import AUTHORS, DEMO_PRESENTED_BY
from app.agents.generator import stream_generation, _parse_llm_json
from app.core.config import settings
from app.llm.gemini_client import GeminiChatClient
from app.llm.openai_client import OpenAIChatClient
from app.rag.embedding import GeminiEmbeddingProvider, OpenAIEmbeddingProvider
from app.storage.repository import find_book_by_title, get_job, list_books

router = APIRouter()
orchestrator = Orchestrator(session_store)
validator = ParameterValidatorAgent()


class AgentRequest(BaseModel):
    job_id: str | None = None
    book_title: str | None = None
    question_header: str
    question_description: str
    user_message: str
    provider: Literal["openai", "gemini"] = "openai"
    model: str | None = None
    language: str = "en"
    difficulty: str = "medium"
    bloom_level: str = "apply"
    question_types: list[str] = Field(default_factory=lambda: ["mcq"])
    question_count: int = 10
    api_key: str | None = None
    conversation_state: dict | None = None
    conversation_id: str | None = None
    target_audience: str | None = None
    chapter_or_topic: str | None = None
    user_name: str | None = None
    user_role: str | None = None
    user_organization: str | None = None
    user_department: str | None = None
    user_research_interests: list[str] | None = None
    preferred_tone: str | None = None
    preferred_detail: str | None = None
    bloom_distribution: dict | None = None
    technical_mode: bool | None = None
    coverage_mode: bool = False
    adaptive_difficulty: bool = False
    rubric_mode: bool = False
    answer_explanation_mode: bool = False
    export_format: str | None = None
    quiz_mode: dict | None = None


@router.post("/agent/stream")
async def agent_stream(request: AgentRequest):
    request_payload = request.dict()
    resolved_job_id = orchestrator.resolve_job_id(request.job_id, request.book_title)
    if not resolved_job_id:
        raise HTTPException(status_code=400, detail="job_id or book_title is required")
    job = get_job(resolved_job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] != "completed":
        raise HTTPException(
            status_code=409,
            detail=f"Job status is {job['status']}. Please wait for indexing.",
        )
    settings_payload = orchestrator.build_settings_payload(request_payload)
    settings_payload = _apply_message_overrides(
        settings_payload, request.user_message
    )
    conversation_state = request.conversation_state
    if request.conversation_id and not conversation_state:
        state = session_store.get(request.conversation_id)
        if state:
            conversation_state = {"last_output": state.last_output}
    has_previous = bool(conversation_state and conversation_state.get("last_output"))

    llm_for_overrides = _get_llm(request)
    llm_result = await _extract_intent_and_overrides_llm(
        request.user_message, llm_for_overrides
    )
    intent = (llm_result.get("intent") or "").strip().lower()
    settings_payload = _merge_override_settings(
        settings_payload, llm_result.get("overrides") or llm_result
    )

    if intent in {"generate", "refine", "chat"}:
        if intent == "refine" and not has_previous:
            is_generation = True
            is_refinement = False
        else:
            is_generation = intent == "generate"
            is_refinement = intent == "refine"
    else:
        is_generation = orchestrator.is_generation_request(request.user_message)
        is_refinement = _is_refinement_request(request.user_message, conversation_state)

    if is_generation and not is_refinement:
        validation = validator.validate(settings_payload)
        if not validation.ok:
            async def clarification_stream() -> AsyncGenerator[str, None]:
                payload = {
                    "language": request.language,
                    "summary": validator.missing_message(validation.missing),
                    "questions": [],
                    "metadata": {"job_id": resolved_job_id, "needs_clarification": True},
                    "authors": AUTHORS,
                    "demo_presented_by": DEMO_PRESENTED_BY,
                }
                yield f"data: {json.dumps({'type': 'final', 'content': payload}, ensure_ascii=False)}\n\n"

            return StreamingResponse(
                clarification_stream(), media_type="text/event-stream"
            )

    if not is_generation and not is_refinement:
        messages = build_chat_messages(
            user_message=request.user_message,
            settings_payload=settings_payload,
        )
        llm = _get_llm(request)

        async def chat_stream() -> AsyncGenerator[str, None]:
            async for event in stream_generation(llm, messages, set()):
                if event.get("type") == "final" and request.conversation_id:
                    session_store.upsert(
                        request.conversation_id,
                        last_output=event.get("content"),
                        last_chunks=[],
                        last_config=settings_payload,
                    )
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(chat_stream(), media_type="text/event-stream")

    if is_refinement:
        embedder = _get_embedder(request)
        top_k = _resolve_top_k(settings_payload)
        retriever = RetrievalAgent(top_k)
        chunks = await retriever.retrieve(
            query=request.chapter_or_topic
            or request.question_description
            or request.user_message,
            job_id=resolved_job_id,
            embedder=embedder,
            coverage_mode=bool(settings_payload.get("coverage_mode")),
        )
        _maybe_relax_technical_mode(settings_payload, chunks)
        if not chunks:
            raise HTTPException(status_code=404, detail="No context available for job_id")

        previous_output = (
            conversation_state.get("last_output") if conversation_state else None
        )
        messages = build_refinement_messages(
            instruction=request.user_message,
            settings_payload=settings_payload,
            retrieved_chunks=chunks,
            previous_output=previous_output,
        )

        llm = _get_llm(request)
        allowed_ids = {chunk["chunk_id"] for chunk in chunks}

        async def refinement_stream() -> AsyncGenerator[str, None]:
            async for event in stream_generation(llm, messages, allowed_ids):
                if event.get("type") == "final":
                    reflected = await ReflectionAgent(llm).reflect(
                        event.get("content", {}), settings_payload, chunks
                    )
                    formatted = CitationFormatterAgent(request.book_title).apply(
                        reflected, chunks
                    )
                    formatted = _sanitize_output_questions(formatted, chunks)
                    event["content"] = formatted
                    if request.conversation_id:
                        session_store.upsert(
                            request.conversation_id,
                            last_output=formatted,
                            last_chunks=chunks,
                            last_config=settings_payload,
                        )
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(refinement_stream(), media_type="text/event-stream")

    if _needs_clarification(request):
        async def clarification_stream() -> AsyncGenerator[str, None]:
            payload = {
                "language": request.language,
                "summary": (
                    "Clarification needed. Please provide a topic or chapter "
                    "so I can generate the question paper."
                ),
                "questions": [],
                "metadata": {"job_id": resolved_job_id, "needs_clarification": True},
                "authors": AUTHORS,
                "demo_presented_by": DEMO_PRESENTED_BY,
            }
            yield f"data: {json.dumps({'type': 'final', 'content': payload}, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            clarification_stream(), media_type="text/event-stream"
        )

    embedder = _get_embedder(request)
    top_k = _resolve_top_k(settings_payload)
    retriever = RetrievalAgent(top_k)
    chunks = await retriever.retrieve(
        query=request.chapter_or_topic
        or request.question_description
        or request.user_message,
        job_id=resolved_job_id,
        embedder=embedder,
        coverage_mode=bool(settings_payload.get("coverage_mode")),
    )
    _maybe_relax_technical_mode(settings_payload, chunks)
    if not chunks:
        raise HTTPException(status_code=404, detail="No context available for job_id")

    messages = build_generation_messages(
        user_message=request.user_message,
        settings_payload=settings_payload,
        retrieved_chunks=chunks,
        conversation_state=conversation_state,
    )

    llm = _get_llm(request)
    allowed_ids = {chunk["chunk_id"] for chunk in chunks}

    async def event_stream() -> AsyncGenerator[str, None]:
        async for event in stream_generation(llm, messages, allowed_ids):
            if event.get("type") == "final":
                reflected = await ReflectionAgent(llm).reflect(
                    event.get("content", {}), settings_payload, chunks
                )
                formatted = CitationFormatterAgent(request.book_title).apply(
                    reflected, chunks
                )
                formatted = _inject_clarification_if_empty(formatted)
                formatted = _sanitize_output_questions(formatted, chunks)
                event["content"] = formatted
                if request.conversation_id:
                    session_store.upsert(
                        request.conversation_id,
                        last_output=formatted,
                        last_chunks=chunks,
                        last_config=settings_payload,
                    )
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


def _resolve_job_id(request: AgentRequest) -> str:
    if request.job_id:
        return request.job_id
    if request.book_title:
        book = find_book_by_title(request.book_title)
        if not book:
            raise HTTPException(
                status_code=404, detail="No indexed book found for book_title"
            )
        return book["job_id"]

    books = list_books()
    if len(books) == 1:
        return books[0]["job_id"]

    message = (request.user_message or "").lower()
    matches = [book for book in books if book["title"].lower() in message]
    if len(matches) == 1:
        return matches[0]["job_id"]
    if len(matches) > 1:
        raise HTTPException(
            status_code=409,
            detail="Multiple books match the message. Provide book_title or job_id.",
        )
    raise HTTPException(status_code=400, detail="job_id or book_title is required")


def _get_llm(request: AgentRequest):
    if request.provider == "gemini":
        api_key = _resolve_api_key(request.api_key, settings.gemini_api_key)
        if not api_key:
            raise HTTPException(status_code=400, detail="Gemini API key missing")
        return GeminiChatClient(api_key=api_key, model=request.model)
    api_key = _resolve_api_key(request.api_key, settings.openai_api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="OpenAI API key missing")
    return OpenAIChatClient(api_key=api_key, model=request.model)


def _get_embedder(request: AgentRequest):
    if request.provider == "gemini":
        api_key = _resolve_api_key(request.api_key, settings.gemini_api_key)
        if not api_key:
            raise HTTPException(status_code=400, detail="Gemini API key missing")
        return GeminiEmbeddingProvider(api_key=api_key)
    api_key = _resolve_api_key(request.api_key, settings.openai_api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="OpenAI API key missing")
    return OpenAIEmbeddingProvider(api_key=api_key)


def _resolve_api_key(request_key: str | None, default_key: str | None) -> str | None:
    if request_key is not None:
        cleaned = request_key.strip()
        return cleaned or None
    return default_key


def _needs_clarification(request: AgentRequest) -> bool:
    message = (request.user_message or "").strip().lower()
    if not message:
        return True
    if not request.question_description.strip() and len(message.split()) < 4:
        return True
    return False


def _resolve_top_k(settings_payload: dict) -> int:
    top_k = settings.max_context_chunks
    if "long_answer" in (settings_payload.get("question_types") or []):
        top_k = max(top_k, 20)
    if settings_payload.get("technical_mode"):
        top_k = max(top_k, 24)
    return top_k


def _maybe_relax_technical_mode(settings_payload: dict, chunks: list[dict]) -> None:
    if not settings_payload.get("technical_mode"):
        return
    if _is_context_thin(chunks):
        settings_payload["technical_mode"] = False
        if settings_payload.get("bloom_level") in {"analyze", "evaluate", "create"}:
            settings_payload["bloom_level"] = "apply"
        if settings_payload.get("difficulty") in {"hard", "advanced"}:
            settings_payload["difficulty"] = "medium"


def _is_context_thin(chunks: list[dict]) -> bool:
    if not chunks:
        return True
    cleaned_contents = [
        _strip_exercise_markers(chunk.get("content") or "") for chunk in chunks
    ]
    total_words = sum(len(text.split()) for text in cleaned_contents)
    significant = [text for text in cleaned_contents if len(text.split()) >= 80]
    return total_words < 500 or len(significant) < 2


def _strip_exercise_markers(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    patterns = [
        r"\bexercise\s*\d+(?:\.\d+)?\b",
        r"\bexample\s*\d+(?:\.\d+)?\b",
        r"\bex\.\s*\d+(?:\.\d+)?\b",
        r"\bsection\s*\d+(?:\.\d+)?\b",
        r"\bsec\.\s*\d+(?:\.\d+)?\b",
        r"\bfrom\s+section\s*\d+(?:\.\d+)?\b",
    ]
    for pattern in patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def _sanitize_output_questions(output: dict, chunks: list[dict]) -> dict:
    if not output:
        return output
    questions = output.get("questions", [])
    if not questions:
        return output
    chunk_by_id = {
        chunk.get("chunk_id"): chunk for chunk in chunks if chunk.get("chunk_id")
    }
    for question in questions:
        citations = question.get("citations") or []
        excerpt_text = " ".join(
            [
                str(cite.get("excerpt_used") or "")
                for cite in citations
                if cite.get("excerpt_used")
            ]
        ).strip()
        if not excerpt_text:
            for cite in citations:
                chunk = chunk_by_id.get(cite.get("chunk_id"))
                if chunk and chunk.get("content"):
                    excerpt_text += f" {chunk.get('content')}"
            excerpt_text = excerpt_text.strip()
        excerpt_text_lower = excerpt_text.lower()
        question_text = question.get("question") or ""
        if question_text:
            question["question"] = _sanitize_exercise_references(
                question_text, excerpt_text_lower
            )
        explanation_text = question.get("explanation") or ""
        if explanation_text:
            question["explanation"] = _sanitize_exercise_references(
                explanation_text, excerpt_text_lower
            )
    return output


def _sanitize_exercise_references(text: str, excerpt_text: str) -> str:
    if not text:
        return text

    def replace_match(match: re.Match) -> str:
        token = match.group(0)
        if token.lower() in excerpt_text:
            return token
        return "the exercise"

    cleaned = re.sub(
        r"\bexercise\s+\d+(?:\.\d+)?\b", replace_match, text, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bexample\s+\d+(?:\.\d+)?\b", replace_match, cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bex\.\s*\d+(?:\.\d+)?\b", replace_match, cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bsection\s+\d+(?:\.\d+)?\b", replace_match, cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bsec\.\s*\d+(?:\.\d+)?\b", replace_match, cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bas\s+(described|outlined|introduced)\s+in\s+(?:the\s+)?exercise\s+\d+(?:\.\d+)?\b",
        "based on the provided context",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bfrom\s+section\s+\d+(?:\.\d+)?\b",
        "from the provided context",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


def _is_refinement_request(user_message: str, conversation_state: dict | None) -> bool:
    if not conversation_state or not conversation_state.get("last_output"):
        return False
    message = (user_message or "").strip().lower()
    if not message:
        return False
    if re.search(r"\bquestion\s+\d+\b", message):
        return True
    refinement_terms = [
        "change",
        "update",
        "edit",
        "rewrite",
        "replace",
        "translate",
        "tamil",
        "french",
        "hindi",
        "only question",
        "just question",
        "fix",
        "correct",
    ]
    return any(term in message for term in refinement_terms)


def _apply_message_overrides(settings_payload: dict, user_message: str) -> dict:
    message = (user_message or "").lower()
    if not message:
        return settings_payload

    updated = dict(settings_payload)

    technical_terms = [
        "technical",
        "advanced",
        "complex",
        "rigorous",
        "equation",
        "equations",
        "derivation",
        "derive",
        "mathematical",
        "math",
        "proof",
        "rigor",
    ]
    if any(term in message for term in technical_terms):
        updated["technical_mode"] = True
        if updated.get("bloom_level") not in {"analyze", "evaluate", "create"}:
            updated["bloom_level"] = "analyze"
        if updated.get("difficulty") not in {"hard", "advanced"}:
            updated["difficulty"] = "hard"

    # Language overrides
    language_map = {
        "afrikaans": "af",
        "albanian": "sq",
        "arabic": "ar",
        "armenian": "hy",
        "azerbaijani": "az",
        "bengali": "bn",
        "bulgarian": "bg",
        "catalan": "ca",
        "chinese": "zh",
        "mandarin": "zh",
        "czech": "cs",
        "danish": "da",
        "dutch": "nl",
        "english": "en",
        "estonian": "et",
        "finnish": "fi",
        "french": "fr",
        "français": "fr",
        "german": "de",
        "greek": "el",
        "gujarati": "gu",
        "hebrew": "he",
        "hindi": "hi",
        "hungarian": "hu",
        "indonesian": "id",
        "irish": "ga",
        "italian": "it",
        "japanese": "ja",
        "kannada": "kn",
        "korean": "ko",
        "latvian": "lv",
        "lithuanian": "lt",
        "malay": "ms",
        "malayalam": "ml",
        "marathi": "mr",
        "nepali": "ne",
        "norwegian": "no",
        "persian": "fa",
        "polish": "pl",
        "portuguese": "pt",
        "punjabi": "pa",
        "romanian": "ro",
        "russian": "ru",
        "slovak": "sk",
        "slovenian": "sl",
        "spanish": "es",
        "swahili": "sw",
        "swedish": "sv",
        "tamil": "ta",
        "telugu": "te",
        "thai": "th",
        "turkish": "tr",
        "ukrainian": "uk",
        "urdu": "ur",
        "vietnamese": "vi",
    }
    for key, value in language_map.items():
        if re.search(rf"\b{re.escape(key)}\b", message):
            updated["language"] = value
            break

    # Question type overrides
    question_types = set(updated.get("question_types") or [])
    explicit_types: set[str] = set()
    if "mcq" in message or "multiple choice" in message:
        explicit_types.add("mcq")
    if "true/false" in message or "true false" in message:
        explicit_types.add("true_false")
    if "short answer" in message or "short question" in message:
        explicit_types.add("short_answer")
    if "long answer" in message or "long question" in message:
        explicit_types.add("long_answer")
    if "case based" in message or "case-based" in message:
        explicit_types.add("case_based")
    if "analytical" in message:
        explicit_types.add("analytical")

    if explicit_types:
        question_types = explicit_types
        updated["question_types"] = list(question_types)

    # Question count overrides
    number_words = {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
    }
    count_match = re.search(r"\b(\d+)\s+questions?\b", message)
    only_match = re.search(r"\bonly\s+(one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b", message)
    if count_match:
        updated["question_count"] = max(1, int(count_match.group(1)))
    elif only_match:
        raw = only_match.group(1)
        updated["question_count"] = max(1, number_words.get(raw, int(raw)))

    if updated.get("coverage_mode") is None and "long_answer" in (
        updated.get("question_types") or []
    ):
        updated["coverage_mode"] = True

    return updated


async def _extract_intent_and_overrides_llm(user_message: str, llm) -> dict:
    if not user_message:
        return {}

    system_prompt = (
        "You classify intent and extract settings from a user request. "
        "Return ONLY valid JSON. Use ISO 639-1 language codes when possible. "
        "If a field is not specified, return null."
    )
    user_payload = {
        "task": "Classify intent and extract settings overrides from the user message.",
        "user_message": user_message,
        "intent_options": ["generate", "refine", "chat"],
        "fields": {
            "language": "string|null (ISO 639-1 code)",
            "question_count": "number|null",
            "question_types": [
                "mcq",
                "true_false",
                "short_answer",
                "long_answer",
                "case_based",
                "analytical",
            ],
            "difficulty": "string|null",
            "bloom_level": "string|null",
            "chapter_or_topic": "string|null",
            "technical_mode": "boolean|null",
        },
    }
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]
    raw = await llm.chat(messages)
    parsed = _parse_llm_json(raw)
    if not parsed:
        return {}
    if "intent" in parsed and "overrides" in parsed:
        return parsed
    return {
        "intent": parsed.get("intent"),
        "overrides": parsed,
    }


def _merge_override_settings(settings_payload: dict, overrides: dict) -> dict:
    if not overrides:
        return settings_payload

    updated = dict(settings_payload)
    language = overrides.get("language")
    if isinstance(language, str) and language.strip():
        updated["language"] = language.strip()

    question_count = overrides.get("question_count")
    if isinstance(question_count, int):
        updated["question_count"] = max(1, question_count)
    elif isinstance(question_count, float):
        updated["question_count"] = max(1, int(question_count))

    question_types = overrides.get("question_types")
    if isinstance(question_types, list) and question_types:
        allowed = {
            "mcq",
            "true_false",
            "short_answer",
            "long_answer",
            "case_based",
            "analytical",
        }
        filtered = [qt for qt in question_types if qt in allowed]
        if filtered:
            updated["question_types"] = filtered

    difficulty = overrides.get("difficulty")
    if isinstance(difficulty, str) and difficulty.strip():
        updated["difficulty"] = difficulty.strip()

    bloom_level = overrides.get("bloom_level")
    if isinstance(bloom_level, str) and bloom_level.strip():
        updated["bloom_level"] = bloom_level.strip()

    chapter_or_topic = overrides.get("chapter_or_topic")
    if isinstance(chapter_or_topic, str) and chapter_or_topic.strip():
        updated["chapter_or_topic"] = chapter_or_topic.strip()

    technical_mode = overrides.get("technical_mode")
    if isinstance(technical_mode, str):
        technical_mode = technical_mode.strip().lower() in {"true", "yes", "1"}
    if isinstance(technical_mode, bool) and technical_mode:
        updated["technical_mode"] = True
        if updated.get("bloom_level") not in {"analyze", "evaluate", "create"}:
            updated["bloom_level"] = "analyze"
        if updated.get("difficulty") not in {"hard", "advanced"}:
            updated["difficulty"] = "hard"

    if updated.get("coverage_mode") is None and "long_answer" in (
        updated.get("question_types") or []
    ):
        updated["coverage_mode"] = True

    return updated


def _is_generation_request(request: AgentRequest) -> bool:
    message = (request.user_message or "").strip().lower()
    if not message:
        return False
    generation_terms = [
        "generate",
        "create",
        "question",
        "questions",
        "paper",
        "exam",
        "mcq",
        "true/false",
        "true false",
        "short",
        "long",
        "case",
        "analytical",
    ]
    return any(term in message for term in generation_terms)


def _inject_clarification_if_empty(output: dict) -> dict:
    questions = output.get("questions") or []
    summary = (output.get("summary") or "").strip()
    if questions or summary:
        return output
    output["summary"] = (
        "I need a bit more detail to generate questions. "
        "Please specify a topic, section, or statistic to focus on "
        "(e.g., placement statistics, recruiter count, salary ranges)."
    )
    output.setdefault("metadata", {})
    output["metadata"]["needs_clarification"] = True
    output.setdefault("authors", AUTHORS)
    output.setdefault("demo_presented_by", DEMO_PRESENTED_BY)
    return output
