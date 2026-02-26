from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass
class ValidationResult:
    missing: list[str]

    @property
    def ok(self) -> bool:
        return not self.missing


class ParameterValidatorAgent:
    def __init__(self) -> None:
        self._required = [
            "language",
            "bloom_level",
            "question_count",
            "question_types",
            "difficulty",
        ]

    def validate(self, payload: dict) -> ValidationResult:
        missing = []
        for field in self._required:
            value = payload.get(field)
            if isinstance(value, str) and not value.strip():
                missing.append(field)
            elif value is None:
                missing.append(field)
            elif isinstance(value, list) and not value:
                missing.append(field)
        return ValidationResult(missing=missing)

    def missing_message(self, missing: Iterable[str]) -> str:
        if not missing:
            return ""
        readable = ", ".join(missing)
        return (
            "To generate questions, I still need: "
            f"{readable}. Please provide these details."
        )
