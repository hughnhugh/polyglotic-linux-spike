"""Learning's page offers word links per language (polyglotic-hq 323):
which words are linked for every language learned, and where links start
while they follow what's known. A choice is a setting, and the learning
tools follow it at once. The learning window's size was offered here too
until 0.2.0 (1663 U5): it is the factory one now. Offscreen."""

from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QApplication
from tests.ui.fakes import Built, MemorySettingsStore

from polyglotic_desktop.core.learning.languages import LearningLanguages
from polyglotic_desktop.core.learning.levels import (
    KnownLine,
    LanguageChoices,
    LinkChoice,
)
from polyglotic_desktop.ui_next.views.learning import cards

# -- what each card offers ---------------------------------------------------------------


def lines(code: str) -> KnownLine | None:
    return {"zh": KnownLine.words(1000), "en": KnownLine.words(3000)}.get(code)


def chosen(code: str) -> LanguageChoices:
    return {
        "zh": LanguageChoices(links=LinkChoice.PAST_KNOWN),
        "vi": LanguageChoices(links=LinkChoice.PAST_KNOWN),
    }.get(code, LanguageChoices())


def test_each_card_offers_links_by_what_ranks_its_words() -> None:
    languages = LearningLanguages("zh", ("en", "vi"))
    chinese, english, vietnamese = cards(languages, "zh", lines, (), chosen)
    assert chinese.offers_links_from
    assert english.choices.links is LinkChoice.EVERY and not english.offers_links_from
    assert vietnamese.key_words_only
    assert not vietnamese.offers_links_from  # nothing ranks its words
    (plain,) = cards(LearningLanguages("zh"), "zh", lines)
    assert plain.choices == LanguageChoices()  # defaults


def test_a_basic_language_with_its_pack_here_offers_where_links_start() -> None:
    """Its pack ranks its words (decision 0120; polyglotic-hq 338): links
    start at a number of words - no level is kept for it, so not "what you
    know". Without its pack, key words only, as before."""
    languages = LearningLanguages("zh", ("vi",))
    _, here = cards(languages, "zh", lines, ("vi",), chosen)
    assert here.ranked and here.offers_links_from and not here.key_words_only
    assert not here.links_from_line
    _, away = cards(languages, "zh", lines, (), chosen)
    assert away.key_words_only and not away.offers_links_from


# -- the page, in the app -------------------------------------------------------------------


STORES: list[MemorySettingsStore] = []
"""The store of the app `built` made, for what a choice kept."""


@pytest.fixture
def built(qapp: QApplication) -> Iterator[Built]:
    STORES.append(MemorySettingsStore({"learning": "zh", "also_learning": ["vi"]}))
    made = Built(STORES[-1], tools=True)
    yield made
    made.close()
    STORES.clear()


def test_word_links_are_chosen_per_language(built: Built) -> None:
    tools = built.desktop.tools
    assert tools is not None
    tools.vocabulary.set_known_words(1000)
    chinese = built.hub.learning.card("zh")
    assert chinese is not None and chinese.links.value() is LinkChoice.EVERY
    assert chinese.links_from is None  # only while links follow what's known
    chinese.links.choose(LinkChoice.PAST_KNOWN)
    assert tools.choices.links is LinkChoice.PAST_KNOWN
    chinese = built.hub.learning.card("zh")
    assert chinese is not None and chinese.links_from is not None
    assert chinese.links_from.currentData() is None  # "What you know"
    at = chinese.links_from.findData(3000)
    chinese.links_from.setCurrentIndex(at)
    chinese.links_from.activated.emit(at)
    assert STORES[-1].values["language_choices"] == {
        "zh": {"links": "past_known", "links_from": 3000}
    }
    assert tools.choices.links_from == 3000
    # another language's choice is its own, and says what it can do
    vietnamese = built.hub.learning.card("vi")
    assert vietnamese is not None
    vietnamese.links.choose(LinkChoice.OFF)
    kept = STORES[-1].values["language_choices"]
    assert isinstance(kept, dict) and kept["vi"] == {"links": "off"}
    assert kept["zh"] == {"links": "past_known", "links_from": 3000}
    assert tools.choices.links is LinkChoice.PAST_KNOWN  # Chinese's, untouched
