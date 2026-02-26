from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Lock
from typing import Any


@dataclass
class SessionState:
    conversation_id: str
    last_config: dict[str, Any] = field(default_factory=dict)
    last_chunks: list[dict[str, Any]] = field(default_factory=list)
    last_output: dict[str, Any] | None = None
    last_updated: datetime = field(default_factory=datetime.utcnow)

    def touch(self) -> None:
        self.last_updated = datetime.utcnow()


class SessionStore:
    def __init__(self, ttl_hours: int = 6) -> None:
        self._ttl = timedelta(hours=ttl_hours)
        self._lock = Lock()
        self._sessions: dict[str, SessionState] = {}

    def get(self, conversation_id: str) -> SessionState | None:
        with self._lock:
            self._cleanup_locked()
            return self._sessions.get(conversation_id)

    def set(self, state: SessionState) -> None:
        with self._lock:
            state.touch()
            self._sessions[state.conversation_id] = state
            self._cleanup_locked()

    def upsert(self, conversation_id: str, **updates: Any) -> SessionState:
        with self._lock:
            state = self._sessions.get(conversation_id) or SessionState(
                conversation_id=conversation_id
            )
            for key, value in updates.items():
                setattr(state, key, value)
            state.touch()
            self._sessions[conversation_id] = state
            self._cleanup_locked()
            return state

    def _cleanup_locked(self) -> None:
        now = datetime.utcnow()
        expired = [
            key
            for key, state in self._sessions.items()
            if now - state.last_updated > self._ttl
        ]
        for key in expired:
            self._sessions.pop(key, None)
