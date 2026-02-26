from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agents.orchestrator import Orchestrator
from app.agents.session import session_store

router = APIRouter()
orchestrator = Orchestrator(session_store)


class BaseAgentRequest(BaseModel):
    conversation_id: str | None = None
    job_id: str | None = None
    book_title: str | None = None
    question_header: str = ""
    question_description: str = ""
    user_message: str = ""
    provider: str = "openai"
    model: str | None = None
    language: str = "en"
    difficulty: str = "medium"
    bloom_level: str = "apply"
    question_types: list[str] = Field(default_factory=lambda: ["mcq"])
    question_count: int = 10
    api_key: str | None = None
    target_audience: str | None = None
    chapter_or_topic: str | None = None
    bloom_distribution: dict | None = None
    coverage_mode: bool = False
    adaptive_difficulty: bool = False
    rubric_mode: bool = False
    answer_explanation_mode: bool = False
    export_format: str | None = None
    quiz_mode: dict | None = None
    conversation_state: dict | None = None


class GenerateQuestionsRequest(BaseAgentRequest):
    pass


class RefineQuestionsRequest(BaseAgentRequest):
    instruction: str
    previous_output: dict | None = None


class ExplainQuestionRequest(BaseAgentRequest):
    question: str


class QuizModeRequest(BaseAgentRequest):
    quiz_mode: dict | None = None


@router.post("/generate-questions")
async def generate_questions(request: GenerateQuestionsRequest):
    return await orchestrator.generate_questions(request.dict())


@router.post("/refine-questions")
async def refine_questions(request: RefineQuestionsRequest):
    payload = request.dict()
    return await orchestrator.refine_questions(payload)


@router.post("/explain-question")
async def explain_question(request: ExplainQuestionRequest):
    payload = request.dict()
    return await orchestrator.explain_question(payload)


@router.post("/quiz-mode")
async def quiz_mode(request: QuizModeRequest):
    payload = request.dict()
    return await orchestrator.quiz_mode(payload)
