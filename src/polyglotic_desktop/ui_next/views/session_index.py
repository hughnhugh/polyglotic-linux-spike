"""Port for locating saved occurrences in the in-memory listening session."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class SessionLocation:
    source_id: str
    line_key: int
    ordinal: int


class SessionIndex(Protocol):
    def locate(self, line_key: int) -> SessionLocation | None: ...
    def saved(self) -> tuple[SessionLocation, ...]: ...
    def previous_saved(self, line_key: int) -> SessionLocation | None: ...
    def next_saved(self, line_key: int) -> SessionLocation | None: ...


class MemorySessionIndex:
    """Small adapter over lines already owned by the session; no copied text."""

    def __init__(
        self, lines: Iterable[tuple[str, int]], saved_keys: Iterable[int] = ()
    ) -> None:
        self._locations = {
            key: SessionLocation(source, key, ordinal)
            for ordinal, (source, key) in enumerate(lines)
        }
        self._saved_keys: Sequence[int] = tuple(
            key for key in saved_keys if key in self._locations
        )

    def locate(self, line_key: int) -> SessionLocation | None:
        return self._locations.get(line_key)

    def saved(self) -> tuple[SessionLocation, ...]:
        return tuple(self._locations[key] for key in self._saved_keys)

    def _step(self, line_key: int, amount: int) -> SessionLocation | None:
        if not self._saved_keys:
            return None
        try:
            at = self._saved_keys.index(line_key)
        except ValueError:
            location = self.locate(line_key)
            if location is None:
                return None
            ordered = sorted(self.saved(), key=lambda item: item.ordinal)
            candidates = [
                item
                for item in ordered
                if (item.ordinal - location.ordinal) * amount > 0
            ]
            return (
                (candidates[0] if amount > 0 else candidates[-1])
                if candidates
                else ordered[0 if amount > 0 else -1]
            )
        return self._locations[self._saved_keys[(at + amount) % len(self._saved_keys)]]

    def previous_saved(self, line_key: int) -> SessionLocation | None:
        return self._step(line_key, -1)

    def next_saved(self, line_key: int) -> SessionLocation | None:
        return self._step(line_key, 1)


@dataclass(frozen=True, slots=True)
class ReturnPlace:
    """The Words row and viewport offset captured before opening a transcript."""

    row_id: str
    offset: int


class SessionNavigator:
    """Navigation state for Show, previous/next, find and Back."""

    def __init__(self, index: SessionIndex) -> None:
        self.index = index
        self.current: SessionLocation | None = None
        self.return_place: ReturnPlace | None = None

    def show(
        self, line_key: int, return_place: ReturnPlace | None = None
    ) -> SessionLocation | None:
        found = self.index.locate(line_key)
        if found is not None:
            self.current = found
            self.return_place = return_place
        return found

    def previous(self) -> SessionLocation | None:
        if self.current is not None:
            self.current = self.index.previous_saved(self.current.line_key)
        return self.current

    def next(self) -> SessionLocation | None:
        if self.current is not None:
            self.current = self.index.next_saved(self.current.line_key)
        return self.current

    def find(
        self, query: str, text_for: Callable[[int], str]
    ) -> tuple[SessionLocation, ...]:
        wanted = query.casefold()
        return tuple(
            item
            for item in self.index.saved()
            if wanted in text_for(item.line_key).casefold()
        )

    def back(self) -> ReturnPlace | None:
        place, self.return_place = self.return_place, None
        return place
