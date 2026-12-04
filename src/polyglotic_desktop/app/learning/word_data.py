"""Bounded reuse of the dictionary work for a caption line."""

import threading
from collections import OrderedDict
from collections.abc import Iterable
from typing import Any, cast

from polyglotic_desktop.core.lexicon.chinese import ChineseDictionary, as_names
from polyglotic_desktop.core.lexicon.dictionary import LineDictionary
from polyglotic_desktop.core.lexicon.line_words import LineWords, Piece

LINE_WORDS_CACHE_LINES = 256
"""Maximum complete lines retained (range 128-512; 256 covers several windows
and a transcript page without retaining an unbounded listening session)."""

_Key = tuple[object, int, str, str, tuple[tuple[int, int, str], ...], str]


class LineWordsCache:
    """An instance-owned, thread-safe LRU of fully worked-out lines."""

    def __init__(self) -> None:
        self._lines: OrderedDict[_Key, LineWords] = OrderedDict()
        self._latest: tuple[_Key, LineWords] | None = None
        # Misses stay inside the lock too: dictionary splits can lazily fill
        # mutable dictionary data, and two callers must still do the work once.
        self._lock = threading.Lock()

    def clear(self) -> None:
        """Forget all worked-out lines at this composition's lifecycle edge."""
        with self._lock:
            self._lines.clear()
            self._latest = None

    def line_words(
        self,
        dictionary: LineDictionary,
        text: str,
        language: str,
        scheme: str,
        said: Iterable[tuple[int, int, str]] = (),
    ) -> LineWords:
        """Return one line's split and entry facts, working this key out once."""
        said_key = tuple(said)
        key = (dictionary, dictionary.generation, text, language, said_key, scheme)
        with self._lock:
            # A caption update asks for the same row in adjacent stages (marks,
            # readings and paint), and lined-up rows ask again for both sides.
            # Keep that overwhelmingly common hit away from OrderedDict's hash,
            # unlink and relink work while retaining the bounded LRU behind it.
            if self._latest is not None and self._latest[0] == key:
                return self._latest[1]
            found = self._lines.pop(key, None)
            if found is not None:
                self._lines[key] = found
                self._latest = (key, found)
                return found

            split: Any = dictionary.split(text)
            pieces = tuple(
                Piece(*cast(tuple[int, int], part))
                if isinstance(part, tuple)
                else Piece(cast(int, part.start), cast(int, part.end))
                for part in split
            )
            words = dictionary.words_for_split(text, scheme, split)
            if isinstance(dictionary, ChineseDictionary):
                words = as_names(words, dictionary.named_by_sound(text, said_key))
            made = LineWords(text, language, pieces, tuple(words))
            self._lines[key] = made
            if len(self._lines) > LINE_WORDS_CACHE_LINES:
                self._lines.popitem(last=False)
            self._latest = (key, made)
            return made
