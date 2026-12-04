"""Learning's known map went in 1872 (polyglotic-hq DECISIONS #301,
signed 2026-12-03; it was polyglotic-hq 489's whole-language map). Each of
its tests is kept by name and proves its part gone; the map had no
settings key of its own, and what it read stays (the vocabulary's chances,
`core.learning.known_map`'s "a week ago" rules)."""

from pathlib import Path

from PySide6.QtWidgets import QApplication
from tests.tools.test_learner_start import ranked_dictionary
from tests.ui.fakes import Built, MemorySettingsStore
from tests.ui_next.test_learning_without_map_and_load import (
    RETIRED_CARDS,
    gone,
    learning_shown,
    visible_classes,
)

from polyglotic_desktop import main
from polyglotic_desktop.core.learning import known_map


def test_the_view_counts_each_band_and_keeps_the_order() -> None:
    """The map's view and its tally are gone; the rules it read stay."""
    assert gone("polyglotic_desktop.ui_next.views.known_map")
    for name in ("MAP_WORDS", "Tally", "tally"):
        assert not hasattr(known_map, name), name
    assert callable(known_map.statuses_then)


def test_the_card_says_the_counts_the_share_and_the_week() -> None:
    assert gone("polyglotic_desktop.ui_next.known_map_card")


def test_each_square_is_its_words_colour(qapp: QApplication) -> None:
    """No squares: Learning draws no map."""
    with learning_shown(qapp, {"learning": "zh"}) as built:
        assert "MapPicture" not in visible_classes(built.hub.learning)


def test_pointing_at_a_square_says_its_word_and_why(qapp: QApplication) -> None:
    with learning_shown(qapp, {"learning": "zh"}) as built:
        assert not hasattr(built.hub.learning, "known_map")


def test_a_language_without_ranks_says_so() -> None:
    """The Hub no longer fills a map, ranked or not."""
    for name in ("show_known_map", "_wire_known_map", "_map_words_read"):
        assert not hasattr(main.Hub, name), name


def test_the_words_are_read_off_the_interface_thread(qapp: QApplication) -> None:
    """No map words are read: the Hub keeps no reader for them."""
    with learning_shown(qapp, {"learning": "zh"}) as built:
        assert not hasattr(built.hub, "_map_reader")
        assert not hasattr(built.hub, "_map_soon")


def test_learning_shows_the_map_of_the_language_in_use(
    qapp: QApplication, tmp_path: Path
) -> None:
    """The app's own wiring, as the map's test had it: a ranked dictionary,
    the learner's level set on Learning - and no map on the page."""
    folder = tmp_path / "dictionaries"
    folder.mkdir()
    ranked_dictionary(folder / "cedict.sqlite", 600)
    tools, store = main.learner_tools(folder, False, tmp_path / "data")
    built = Built(MemorySettingsStore({"learning": "zh"}), tools=True)
    try:
        built.desktop.tools = tools
        hub = built.hub
        hub.window.show()
        hub.window.go_to("learning")
        qapp.processEvents()
        tools.vocabulary.set_known_words(100)
        qapp.processEvents()
        assert not RETIRED_CARDS & visible_classes(hub.learning)
    finally:
        built.close()
        store.close()
