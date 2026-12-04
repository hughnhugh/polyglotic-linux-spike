"""The learner's rules for keeping caption sessions on this PC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class AppCategory(Enum):
    VIDEO = "video"
    STREAM = "stream"
    GAME = "game"
    MICROPHONE = "microphone"
    BROWSER = "browser"
    SYSTEM = "system"
    MUSIC = "music"
    OTHER = "other"


class KeepFor(Enum):
    NEVER = 0
    DAYS_7 = 7
    DAYS_30 = 30
    FOREVER = -1


DEFAULT_KEEP_FOR = KeepFor.FOREVER


@dataclass(frozen=True, slots=True)
class Retention:
    """Archive choices. ``never_keep_from`` holds apps' local names."""

    keep_for: KeepFor = DEFAULT_KEEP_FOR
    never_keep_from: frozenset[str] = frozenset()

    def expires_before(self, now: datetime) -> datetime | None:
        if self.keep_for is KeepFor.FOREVER:
            return None
        return now - timedelta(days=max(0, self.keep_for.value))

    def never_from(self, names: tuple[str, ...]) -> bool:
        """Whether any of an app's names is on the never-keep list."""
        return any(name in self.never_keep_from for name in names)


def may_write_lines(
    source: str,
    *,
    kept: bool,
    rules: Retention,
) -> bool:
    """The archive's last check before a session's lines reach the disk."""
    if source in rules.never_keep_from:
        return False
    return kept or rules.keep_for is not KeepFor.NEVER
