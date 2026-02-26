from __future__ import annotations

from typing import Protocol

from openai import AsyncOpenAI
import google.generativeai as genai

from app.core.config import settings


class EmbeddingProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]:
        ...


class OpenAIEmbeddingProvider:
    def __init__(self, api_key: str, model: str | None = None) -> None:
        self.client = AsyncOpenAI(
            api_key=api_key, timeout=settings.request_timeout_seconds
        )
        self.model = model or settings.openai_embed_model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self.client.embeddings.create(model=self.model, input=texts)
        return [item.embedding for item in response.data]


class GeminiEmbeddingProvider:
    def __init__(self, api_key: str, model: str | None = None) -> None:
        genai.configure(api_key=api_key)
        self.model = model or settings.gemini_embed_model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for text in texts:
            result = genai.embed_content(model=self.model, content=text)
            embeddings.append(result["embedding"])
        return embeddings
