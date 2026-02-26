from __future__ import annotations

import random
from typing import Any

from app.agents.citation_formatter import CitationFormatterAgent
from app.agents.parameter_validator import ParameterValidatorAgent
from app.agents.question_generator import QuestionGeneratorAgent
from app.agents.reflection_agent import ReflectionAgent
from app.agents.refinement_agent import RefinementAgent
from app.agents.retrieval_agent import RetrievalAgent
from app.agents.state import SessionStore
from app.core.config import settings
from app.llm.gemini_client import GeminiChatClient
from app.llm.openai_client import OpenAIChatClient
from app.rag.embedding import GeminiEmbeddingProvider, OpenAIEmbeddingProvider
from app.storage.repository import find_book_by_title, list_books


class Orchestrator:
    def __init__(self, session_store: SessionStore | None = None) -> None:
        self.session_store = session_store or SessionStore()
        self.validator = ParameterValidatorAgent()
        self.retriever = RetrievalAgent(settings.max_context_chunks)

    def resolve_job_id(self, job_id: str | None, book_title: str | None) -> str | None:
        if job_id:
            return job_id
        if book_title:
            book = find_book_by_title(book_title)
            if book:
                return book["job_id"]
        books = list_books()
        if len(books) == 1:
            return books[0]["job_id"]
        return None

    def is_generation_request(self, message: str) -> bool:
        message = (message or "").lower()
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
            "quiz",
        ]
        return any(term in message for term in generation_terms)

    def build_settings_payload(self, request: dict[str, Any]) -> dict[str, Any]:
        default_profile = {
            "name": "Prof. (Dr.) Shashi Kumar Dhiman",
            "role": "Vice-Chancellor",
            "organization": "Himachal Pradesh Technical University (HPTU)",
            "department": "Department of Physics",
        }
        default_preferences = {
            "tone": "formal",
            "detail_level": "detailed",
            "research_interests": [
                "nuclear density functional theory",
                "atomic nuclei",
                "hypernuclei",
                "compact stars",
                "computational physics",
                "quantum computation",
            ],
        }
        user_profile = {
            "name": request.get("user_name") or default_profile["name"],
            "role": request.get("user_role") or default_profile["role"],
            "organization": request.get("user_organization")
            or default_profile["organization"],
            "department": request.get("user_department")
            or default_profile["department"],
        }
        user_preferences = {
            "tone": request.get("preferred_tone") or default_preferences["tone"],
            "detail_level": request.get("preferred_detail")
            or default_preferences["detail_level"],
            "research_interests": request.get("user_research_interests")
            or default_preferences["research_interests"],
        }
        question_types = request.get("question_types", ["mcq"])
        coverage_mode = request.get("coverage_mode")
        if coverage_mode is None and "long_answer" in (question_types or []):
            coverage_mode = True

        return {
            "question_header": request.get("question_header", ""),
            "question_description": request.get("question_description", ""),
            "language": request.get("language", "en"),
            "difficulty": request.get("difficulty", "medium"),
            "bloom_level": request.get("bloom_level", "apply"),
            "question_types": question_types,
            "question_count": request.get("question_count", 10),
            "provider": request.get("provider", "openai"),
            "book_title": request.get("book_title"),
            "target_audience": request.get("target_audience"),
            "chapter_or_topic": request.get("chapter_or_topic")
            or request.get("question_description"),
            "technical_mode": request.get("technical_mode"),
            "user_profile": user_profile,
            "user_preferences": user_preferences,
            "bloom_distribution": request.get("bloom_distribution"),
            "coverage_mode": coverage_mode,
            "adaptive_difficulty": request.get("adaptive_difficulty"),
            "rubric_mode": request.get("rubric_mode"),
            "answer_explanation_mode": request.get("answer_explanation_mode"),
            "export_format": request.get("export_format"),
            "quiz_mode": request.get("quiz_mode"),
        }

    def get_llm(self, provider: str, api_key: str | None, model: str | None):
        if provider == "gemini":
            return GeminiChatClient(api_key=api_key, model=model)
        return OpenAIChatClient(api_key=api_key, model=model)

    def get_embedder(self, provider: str, api_key: str | None):
        if provider == "gemini":
            return GeminiEmbeddingProvider(api_key=api_key or settings.gemini_api_key)
        return OpenAIEmbeddingProvider(api_key=api_key or settings.openai_api_key)

    async def retrieve_chunks(self, query: str, job_id: str, provider: str, api_key: str | None, coverage: bool):
        embedder = self.get_embedder(provider, api_key)
        return await self.retriever.retrieve(
            query=query, job_id=job_id, embedder=embedder, coverage_mode=coverage
        )

    async def generate_questions(self, request: dict[str, Any]) -> dict:
        settings_payload = self.build_settings_payload(request)
        validation = self.validator.validate(settings_payload)
        if not validation.ok:
            return {
                "language": settings_payload["language"],
                "summary": self.validator.missing_message(validation.missing),
                "questions": [],
                "metadata": {"mode": "clarification"},
                "authors": [],
                "demo_presented_by": "",
            }

        job_id = self.resolve_job_id(request.get("job_id"), request.get("book_title"))
        if not job_id:
            return {
                "language": settings_payload["language"],
                "summary": "No indexed book available. Please ingest a PDF first.",
                "questions": [],
                "metadata": {"mode": "clarification"},
                "authors": [],
                "demo_presented_by": "",
            }

        chunks = await self.retrieve_chunks(
            query=settings_payload["chapter_or_topic"] or request.get("user_message", ""),
            job_id=job_id,
            provider=request.get("provider", "openai"),
            api_key=request.get("api_key"),
            coverage=bool(settings_payload.get("coverage_mode")),
        )
        conversation_state = request.get("conversation_state")
        conversation_id = request.get("conversation_id")
        if conversation_id and not conversation_state:
            state = self.session_store.get(conversation_id)
            if state:
                conversation_state = {"last_output": state.last_output}
        llm = self.get_llm(
            provider=request.get("provider", "openai"),
            api_key=request.get("api_key"),
            model=request.get("model"),
        )
        generator = QuestionGeneratorAgent(llm)
        output = await generator.generate(
            user_message=request.get("user_message", ""),
            settings_payload=settings_payload,
            chunks=chunks,
            conversation_state=conversation_state,
        )
        reflector = ReflectionAgent(llm)
        output = await reflector.reflect(output, settings_payload, chunks)
        output = CitationFormatterAgent(settings_payload.get("book_title")).apply(
            output, chunks
        )
        if settings_payload.get("quiz_mode"):
            output = self._apply_quiz_mode(output, settings_payload.get("quiz_mode"))
        export_format = settings_payload.get("export_format")
        if export_format:
            output["export"] = self._export(output, export_format)
        if conversation_id:
            self.session_store.upsert(
                conversation_id,
                last_output=output,
                last_chunks=chunks,
                last_config=settings_payload,
            )
        return output

    async def refine_questions(self, request: dict[str, Any]) -> dict:
        settings_payload = self.build_settings_payload(request)
        job_id = self.resolve_job_id(request.get("job_id"), request.get("book_title"))
        if not job_id:
            return {
                "language": settings_payload["language"],
                "summary": "No indexed book available. Please ingest a PDF first.",
                "questions": [],
                "metadata": {"mode": "clarification"},
                "authors": [],
                "demo_presented_by": "",
            }
        chunks = await self.retrieve_chunks(
            query=settings_payload["chapter_or_topic"] or request.get("user_message", ""),
            job_id=job_id,
            provider=request.get("provider", "openai"),
            api_key=request.get("api_key"),
            coverage=bool(settings_payload.get("coverage_mode")),
        )
        conversation_id = request.get("conversation_id")
        previous_output = request.get("previous_output")
        if conversation_id and not previous_output:
            state = self.session_store.get(conversation_id)
            if state:
                previous_output = state.last_output
        llm = self.get_llm(
            provider=request.get("provider", "openai"),
            api_key=request.get("api_key"),
            model=request.get("model"),
        )
        generator = QuestionGeneratorAgent(llm)
        refiner = RefinementAgent(generator)
        output = await refiner.refine(
            instruction=request.get("instruction", ""),
            settings_payload=settings_payload,
            chunks=chunks,
            previous_output=previous_output,
        )
        reflector = ReflectionAgent(llm)
        output = await reflector.reflect(output, settings_payload, chunks)
        output = CitationFormatterAgent(settings_payload.get("book_title")).apply(
            output, chunks
        )
        if conversation_id:
            self.session_store.upsert(
                conversation_id,
                last_output=output,
                last_chunks=chunks,
                last_config=settings_payload,
            )
        return output

    async def explain_question(self, request: dict[str, Any]) -> dict:
        settings_payload = self.build_settings_payload(request)
        job_id = self.resolve_job_id(request.get("job_id"), request.get("book_title"))
        if not job_id:
            return {
                "language": settings_payload["language"],
                "summary": "No indexed book available. Please ingest a PDF first.",
                "questions": [],
                "metadata": {"mode": "clarification"},
                "authors": [],
                "demo_presented_by": "",
            }
        chunks = await self.retrieve_chunks(
            query=request.get("question", ""),
            job_id=job_id,
            provider=request.get("provider", "openai"),
            api_key=request.get("api_key"),
            coverage=False,
        )
        llm = self.get_llm(
            provider=request.get("provider", "openai"),
            api_key=request.get("api_key"),
            model=request.get("model"),
        )
        generator = QuestionGeneratorAgent(llm)
        output = await generator.generate(
            user_message=request.get("question", ""),
            settings_payload=settings_payload,
            chunks=chunks,
            conversation_state=request.get("conversation_state"),
        )
        output = CitationFormatterAgent(settings_payload.get("book_title")).apply(
            output, chunks
        )
        return output

    async def quiz_mode(self, request: dict[str, Any]) -> dict:
        request = dict(request)
        request["quiz_mode"] = request.get("quiz_mode") or {"shuffle": True}
        return await self.generate_questions(request)

    def _apply_quiz_mode(self, output: dict, quiz_settings: dict | None) -> dict:
        quiz_settings = quiz_settings or {}
        shuffle_options = quiz_settings.get("shuffle_options", True)
        for question in output.get("questions", []):
            if shuffle_options and question.get("options"):
                random.shuffle(question["options"])
        output.setdefault("metadata", {})
        output["metadata"]["quiz_mode"] = quiz_settings
        return output

    def _export(self, output: dict, fmt: str) -> str | dict:
        if fmt == "markdown":
            lines = []
            summary = output.get("summary")
            if summary:
                lines.append(f"## Summary\n\n{summary}\n")
            for idx, question in enumerate(output.get("questions", []), start=1):
                lines.append(f"### Q{idx}. {question.get('question')}")
                for option in question.get("options", []):
                    lines.append(f"- {option}")
                if question.get("answer"):
                    lines.append(f"**Answer:** {question.get('answer')}")
                if question.get("explanation"):
                    lines.append(f"_Explanation:_ {question.get('explanation')}")
                lines.append("")
            return "\n".join(lines).strip()
        if fmt == "json":
            return output
        return output
