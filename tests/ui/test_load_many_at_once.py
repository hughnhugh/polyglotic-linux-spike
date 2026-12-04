"""Several of the learning load's words at once (polyglotic-hq 342; the
user, 2026-11-15: "Should be a faster way to multiselect known words"):
the picking rules in plain Python (`views.picking`, which stays). Learning's
load card, where they picked the load's words, went in 1872 (polyglotic-hq
DECISIONS #301): its tests are kept by name and prove it gone, and the
load's keys kept."""

from PySide6.QtWidgets import QApplication
from tests.ui_next.test_learning_without_map_and_load import (
    RETIRED_CARDS,
    assert_load_keys_kept,
    learning_shown,
    visible_classes,
)

from polyglotic_desktop import main
from polyglotic_desktop.ui_next import load_card
from polyglotic_desktop.ui_next.views.picking import Picking

ORDER = ["a", "b", "c", "d", "e"]

# -- the rules ------------------------------------------------------------------------------


def test_shift_picks_the_range_from_the_last_plain_click() -> None:
    picking = Picking()
    picking.click("b", ORDER)
    picking.click("d", ORDER, shift=True)
    assert picking.in_order(ORDER) == ["b", "c", "d"]
    picking.click("a", ORDER, shift=True)  # from b again, the other way
    assert picking.in_order(ORDER) == ["a", "b"]
    picking.click("e", ORDER, ctrl=True)  # Ctrl adds one
    assert picking.in_order(ORDER) == ["a", "b", "e"]
    picking.click("a", ORDER, ctrl=True)  # and takes one away
    assert picking.in_order(ORDER) == ["b", "e"]
    picking.click("c", ORDER, shift=True)  # from the last Ctrl-click, a
    assert picking.in_order(ORDER) == ["a", "b", "c"]
    picking.click("a", ORDER)  # a plain click: that one alone
    assert picking.in_order(ORDER) == ["a"]


def test_the_keyboard_moves_and_picks() -> None:
    picking = Picking()
    picking.move(1, ORDER)  # on the first
    assert picking.current == "a" and not picking.picked
    picking.click("b", ORDER)
    picking.move(1, ORDER, shift=True)
    picking.move(1, ORDER, shift=True)
    assert picking.in_order(ORDER) == ["b", "c", "d"]
    picking.move(-1, ORDER, shift=True)
    assert picking.in_order(ORDER) == ["b", "c"]
    picking.toggle()  # Space: c let go
    assert picking.in_order(ORDER) == ["b"]
    picking.all(ORDER)
    assert picking.in_order(ORDER) == ORDER
    picking.move(10, ORDER)  # never past the end
    assert picking.current == "e"


def test_what_is_picked_stays_where_still_listed() -> None:
    picking = Picking()
    picking.click("b", ORDER)
    picking.click("d", ORDER, shift=True)
    picking.keep(["d", "x", "b", "a"])  # c gone, the rest moved
    assert picking.in_order(["d", "x", "b", "a"]) == ["d", "b"]
    picking.keep([])
    assert not picking.picked and picking.anchor is None


# -- the card, gone -------------------------------------------------------------------------


def test_shift_click_and_i_know_these_on_the_load(qapp: QApplication) -> None:
    with learning_shown(qapp) as built:
        assert not RETIRED_CARDS & visible_classes(built.hub.learning)


def test_the_words_next_to_enter_can_be_known_together() -> None:
    """The several-at-once actions went with the card."""
    assert not hasattr(main, "for_picked_in_load")


def test_the_check_answers_for_several_at_once() -> None:
    assert not hasattr(load_card, "PICKED_ACTIONS")


def test_picked_words_stay_picked_as_the_card_is_shown_again(
    qapp: QApplication,
) -> None:
    assert_load_keys_kept(qapp)
