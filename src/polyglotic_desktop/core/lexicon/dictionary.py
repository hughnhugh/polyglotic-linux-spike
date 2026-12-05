"""The dictionary surface used to work out one line's words."""

from collections.abc import Iterable, Sequence
from typing import Protocol

from polyglotic_desktop.core.shared import WordInLine


class LineDictionary(Protocol):
    """A dictionary which can prepare and describe the words in a line."""

    language: str

    @property
    def generation(self) -> int: ...

    def prepare(self) -> None: ...

    def split(self, text: str) -> Sequence[object]: ...

    def words_in(self, text: str, scheme_id: str) -> list[WordInLine]: ...

    def words_for_split(
        self, text: str, scheme_id: str, split: Sequence[object]
    ) -> list[WordInLine]: ...

    def word_at(self, text: str, index: int) -> tuple[int, int] | None: ...


type Said = Iterable[tuple[int, int, str]]
