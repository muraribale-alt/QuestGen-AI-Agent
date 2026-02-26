from __future__ import annotations

from typing import AsyncGenerator

from openai import AsyncOpenAI

from app.core.config import settings


class OpenAIChatClient:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.client = AsyncOpenAI(
            api_key=api_key or settings.openai_api_key,
            timeout=settings.request_timeout_seconds,
        )
        self.model = model or settings.openai_model

    async def stream_chat(self, messages: list[dict]) -> AsyncGenerator[str, None]:
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.2,
            stream=True,
        )
        async for chunk in response:
            delta = chunk.choices[0].delta
            if delta and delta.content:
                yield delta.content

    async def chat(self, messages: list[dict]) -> str:
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.2,
        )
        return response.choices[0].message.content or ""
