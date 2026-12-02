from polyglotic_desktop.core.lexicon.word_gaps import (
    MAX_LOOKUP_GAP_CHARACTERS,
    allowed_lookup_gap,
)


def test_lookup_gap_privacy_filters() -> None:
    assert allowed_lookup_gap("example", "en")
    assert not allowed_lookup_gap("Example", "en")
    assert not allowed_lookup_gap("eXample", "en")
    assert allowed_lookup_gap("Beispiel", "de")
    assert not allowed_lookup_gap("word2", "en")
    assert not allowed_lookup_gap("me@example.com", "en")
    assert not allowed_lookup_gap("https://example.test", "en")
    assert not allowed_lookup_gap("слово", "en")
    assert allowed_lookup_gap("слово", "ru")


def test_lookup_gap_is_exactly_one_bounded_word() -> None:
    assert not allowed_lookup_gap("two words", "en")
    assert allowed_lookup_gap("a" * MAX_LOOKUP_GAP_CHARACTERS, "en")
    assert not allowed_lookup_gap("a" * (MAX_LOOKUP_GAP_CHARACTERS + 1), "en")
