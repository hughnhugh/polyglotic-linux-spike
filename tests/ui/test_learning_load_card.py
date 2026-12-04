"""Learning's card for the learning load went in 1872 (polyglotic-hq
DECISIONS #301, signed 2026-12-03; it was polyglotic-hq 324's card). Each
of its tests is kept by name and proves its part gone; the load itself
(`core.learning.load`), its words on the lookup card, and the keys the
card showed and changed (`caption_lab`'s load, `learning_load`) stay."""

from PySide6.QtWidgets import QApplication
from tests.ui_next.test_learning_without_map_and_load import (
    RETIRED_CARDS,
    assert_load_keys_kept,
    gone,
    learning_shown,
    visible_classes,
)

from polyglotic_desktop import main
from polyglotic_desktop.ui_next import load_card


def test_no_card_while_the_mode_is_off(qapp: QApplication) -> None:
    """Off or on, Learning has no load card."""
    with learning_shown(qapp, {"learning": "zh"}) as built:
        assert not RETIRED_CARDS & visible_classes(built.hub.learning)
    with learning_shown(qapp) as built:
        assert not RETIRED_CARDS & visible_classes(built.hub.learning)


def test_the_lists_hold_the_loads_words_with_what_each_was_heard_and_needs() -> None:
    assert gone("polyglotic_desktop.ui_next.views.load")


def test_a_word_past_green_is_ready_to_check_and_graduates_to_its_own_list() -> None:
    assert not hasattr(load_card, "LoadRows")


def test_a_list_longer_than_its_rows_says_there_are_more() -> None:
    assert not hasattr(load_card, "PICKED_ACTIONS")


def test_a_dictionary_without_frequencies_has_no_load_to_show() -> None:
    assert not hasattr(main.Hub, "show_load")


def test_what_a_word_needs_in_words() -> None:
    """The card's own line went; the lookup card's stays (`stage_text`)."""
    assert not hasattr(load_card, "progress_text")
    assert callable(load_card.stage_text)


def test_the_card_says_the_load_in_numbers_with_a_bar() -> None:
    assert not hasattr(load_card, "StageBar")


def test_the_check_is_one_click_on_the_ready_list() -> None:
    """The check is the lookup card's alone now (`check_texts`)."""
    assert not hasattr(load_card, "LoadCard")
    assert load_card.check_texts() == ("I know this", "Not yet")


def test_a_word_in_the_load_can_be_known_or_put_off_and_the_next_added() -> None:
    assert not hasattr(main.Hub, "_wire_load_card")


def test_show_more_asks_for_more_rows_and_another_list_starts_short() -> None:
    assert not hasattr(load_card, "stage_colours")


def test_an_empty_list_says_why_and_a_language_without_frequencies_says_so(
    qapp: QApplication,
) -> None:
    with learning_shown(qapp) as built:
        assert not hasattr(built.hub.learning, "load")


def test_the_rules_are_shown_and_a_choice_asks_for_them_changed(
    qapp: QApplication,
) -> None:
    """No rules to choose on Learning; the chosen ones stay on disk."""
    assert not hasattr(main.Hub, "_load_rules_chosen")
    assert_load_keys_kept(qapp)


def test_learning_shows_the_card_while_the_mode_is_on_and_keeps_its_rules(
    qapp: QApplication,
) -> None:
    assert_load_keys_kept(qapp)
