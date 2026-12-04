"""One line's word split and the dictionary facts found for its pieces."""

from dataclasses import dataclass

from polyglotic_desktop.core.shared import WordInLine


@dataclass(frozen=True, slots=True)
class Piece:
    """One piece produced by the line's language-specific word split."""

    start: int
    end: int


@dataclass(frozen=True, slots=True)
class LineWords:
    """A text's split pieces and the pieces which are dictionary words."""

    text: str
    language: str
    pieces: tuple[Piece, ...]
    words: tuple[WordInLine, ...]

    def word_at(self, index: int) -> tuple[int, int] | None:
        """The split piece containing ``index``, or None between pieces."""
        for piece in self.pieces:
            if piece.start <= index < piece.end:
                return piece.start, piece.end
        return None
