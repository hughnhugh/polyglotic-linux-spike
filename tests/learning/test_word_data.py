from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from polyglotic_desktop.app.learning.word_data import LineWordsCache
from polyglotic_desktop.core.shared import EntryFacts, EntryId, WordInLine


class CountingDictionary:
    language = "en"

    def __init__(self) -> None:
        self.generation = 0
        self.splits = 0

    def prepare(self) -> None:
        pass

    def split(self, text: str) -> list[tuple[int, int]]:
        self.splits += 1
        return [(0, len(text))]

    def words_in(self, text: str, scheme_id: str) -> list[WordInLine]:
        facts = EntryFacts(EntryId("test:word"), 1, None, False, False, False)
        return [WordInLine(0, len(text), replace(facts, level=len(scheme_id)))]

    def words_for_split(
        self, text: str, scheme_id: str, split: Sequence[object]
    ) -> list[WordInLine]:
        return self.words_in(text, scheme_id)

    def word_at(self, text: str, index: int) -> tuple[int, int] | None:
        return (0, len(text))


class HashCountingDictionary(CountingDictionary):
    def __init__(self) -> None:
        super().__init__()
        self.hashes = 0

    def __hash__(self) -> int:
        self.hashes += 1
        return id(self)


def test_line_is_split_once_for_the_same_complete_key() -> None:
    cache = LineWordsCache()
    dictionary = CountingDictionary()

    first = cache.line_words(dictionary, "hello", "en", "levels", [(0, 5, "hello")])
    second = cache.line_words(dictionary, "hello", "en", "levels", [(0, 5, "hello")])

    assert second is first
    assert dictionary.splits == 1


def test_adjacent_readers_take_the_latest_line_without_lru_work() -> None:
    """Marks, readings and lined-up sides repeatedly ask for one current row."""
    cache = LineWordsCache()
    dictionary = HashCountingDictionary()
    first = cache.line_words(dictionary, "hello", "en", "levels")
    hashes_after_miss = dictionary.hashes

    second = cache.line_words(dictionary, "hello", "en", "levels")

    assert second is first
    assert dictionary.hashes == hashes_after_miss


def test_dictionary_generation_and_said_are_part_of_cache_key() -> None:
    cache = LineWordsCache()
    dictionary = CountingDictionary()
    cache.line_words(dictionary, "hello", "en", "levels")
    cache.line_words(dictionary, "hello", "en", "levels", [(0, 5, "hello")])
    dictionary.generation += 1
    cache.line_words(dictionary, "hello", "en", "levels", [(0, 5, "hello")])

    assert dictionary.splits == 3


def test_two_threads_work_out_a_line_once() -> None:
    cache = LineWordsCache()
    dictionary = CountingDictionary()

    with ThreadPoolExecutor(max_workers=2) as threads:
        lines = list(
            threads.map(
                lambda _index: cache.line_words(dictionary, "hello", "en", "levels"),
                range(2),
            )
        )

    assert lines[0] is lines[1]
    assert dictionary.splits == 1
