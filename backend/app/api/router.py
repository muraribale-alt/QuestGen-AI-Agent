from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.agent import router as agent_router
from app.api.v1.books import router as books_router
from app.api.v1.export import router as export_router
from app.api.v1.ingest import router as ingest_router
from app.api.v1.questions import router as questions_router

api_router = APIRouter()
api_router.include_router(ingest_router)
api_router.include_router(books_router)
api_router.include_router(agent_router)
api_router.include_router(questions_router)
api_router.include_router(export_router)
