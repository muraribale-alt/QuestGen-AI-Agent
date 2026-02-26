from __future__ import annotations

from typing import AsyncGenerator, Protocol


class LLMClient(Protocol):
    async def stream_chat(self, messages: list[dict]) -> AsyncGenerator[str, None]:
        ...

    async def chat(self, messages: list[dict]) -> str:
        ...
