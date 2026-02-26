from __future__ import annotations

from typing import AsyncGenerator

import google.generativeai as genai

from app.core.config import settings


class GeminiChatClient:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        genai.configure(api_key=api_key or settings.gemini_api_key)
        self.model = model or settings.gemini_model
        self.client = genai.GenerativeModel(self.model)

    async def stream_chat(self, messages: list[dict]) -> AsyncGenerator[str, None]:
        prompt = _flatten_messages(messages)
        response = self.client.generate_content(prompt, stream=True)
        for chunk in response:
            if chunk.text:
                yield chunk.text

    async def chat(self, messages: list[dict]) -> str:
        prompt = _flatten_messages(messages)
        response = self.client.generate_content(prompt)
        return response.text or ""


def _flatten_messages(messages: list[dict]) -> str:
    parts = []
    for message in messages:
        role = message.get("role", "user").upper()
        content = message.get("content", "")
        parts.append(f"{role}: {content}")
    return "\n".join(parts)
