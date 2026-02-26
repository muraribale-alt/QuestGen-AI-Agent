from __future__ import annotations

from typing import Any

from app.agents.question_generator import QuestionGeneratorAgent


class RefinementAgent:
    def __init__(self, generator: QuestionGeneratorAgent) -> None:
        self.generator = generator

    async def refine(
        self,
        instruction: str,
        settings_payload: dict,
        chunks: list[dict[str, Any]],
        previous_output: dict | None,
    ) -> dict:
        return await self.generator.refine(
            instruction=instruction,
            settings_payload=settings_payload,
            chunks=chunks,
            previous_output=previous_output,
        )
