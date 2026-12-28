"""Unified session management for all bot commands."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from enum import Enum

# Answers may be about health or a criminal case, so they aren't kept longer than needed
SESSION_TTL_SECONDS = 24 * 60 * 60


def _now() -> float:
    return time.time()


class CommandType(str, Enum):
    """Available bot commands."""
    VIDSTROCHKA = "vidstrochka"
    PRYDATNIST = "prydatnist"
    SZCH = "szch"


@dataclass
class GlobalSession:
    """Unified session state for all commands with unified conversation tree."""
    current_command: CommandType | None = None
    step: str = "menu"
    answers: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    last_active: float = 0.0
    # The answers were deleted for inactivity and the user hasn't been told yet
    expired: bool = False

    def push_history(self) -> None:
        """Save current state to history before moving to next step."""
        self.history.append({
            "step": self.step,
            "command": self.current_command,
            "answers": dict(self.answers),
        })

    def pop_history(self) -> bool:
        """Restore previous state from history. Returns True if successful."""
        if not self.history:
            return False
        previous = self.history.pop()
        self.step = previous["step"]
        self.current_command = previous["command"]
        self.answers = previous["answers"]
        return True

    def get_previous_step(self) -> str | None:
        """Peek at previous step without popping. Returns None if no history."""
        if not self.history:
            return None
        return self.history[-1]["step"]

    def reset_to_menu(self) -> None:
        """Reset to main menu (keep session, clear command state)."""
        self.current_command = None
        self.step = "menu"
        self.answers.clear()
        self.history.clear()

    def expire_if_inactive(self) -> bool:
        """Delete the answers if the user has been away too long. Returns True if deleted."""
        if not (self.answers or self.history):
            return False
        if _now() - self.last_active < SESSION_TTL_SECONDS:
            return False
        self.reset_to_menu()
        self.expired = True
        return True

    def touch(self) -> bool:
        """Record that the user is active. Returns True if their answers had expired."""
        self.expire_if_inactive()
        had_expired, self.expired = self.expired, False
        self.last_active = _now()
        return had_expired


# Sessions live in the per-chat data of the Application, so PicklePersistence saves them and a
# restart or deploy doesn't drop users back to the menu. Until bind_chat_data() is called (in
# tests, for example) they are kept in a plain dict.
_chat_data: Mapping[int, MutableMapping] = defaultdict(dict)


def bind_chat_data(chat_data: Mapping[int, MutableMapping]) -> None:
    """Store sessions in this mapping of chat ID to chat data (Application.chat_data)."""
    global _chat_data
    _chat_data = chat_data


def get_session(chat_id: int) -> GlobalSession:
    """Get or create session for chat."""
    data = _chat_data[chat_id]
    session = data.get("session")
    if not isinstance(session, GlobalSession):
        session = data["session"] = GlobalSession()
    return session


def expire_inactive_sessions() -> set[int]:
    """Delete the answers of everyone who has been away too long; return their chat IDs."""
    expired = set()
    for chat_id, data in _chat_data.items():
        session = data.get("session")
        if isinstance(session, GlobalSession) and session.expire_if_inactive():
            expired.add(chat_id)
    return expired
