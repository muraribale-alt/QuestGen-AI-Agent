from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PageText:
    page_num: int
    text: str
    section: str | None = None
