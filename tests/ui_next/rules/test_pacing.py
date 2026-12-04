"""The display rulebook's repaint and pacing family."""

from unittest.mock import patch

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication
from tests.ui_next.made_up import finished_updates
from tests.ui_next.test_caption_window import window_of
from tools.scene_replay.rulebook import breaks, pins

from polyglotic_desktop.ui_next.caption_window import CaptionWindow
from polyglotic_desktop.ui_next.views.pacing import Pacing
from polyglotic_desktop.ui_next.views.reveal import Reveal


def _new(_update: object) -> bool:
    return True


@pins("pacing.new-captions-keep-the-gap")
def test_new_captions_keep_the_chosen_gap() -> None:
    pacing = Pacing()
    first, second = finished_updates(2)
    pacing.add(first, 10.0)
    pacing.add(second, 10.0)
    assert pacing.next(10.0, 0.5, 3.0, _new) is first
    assert pacing.next(10.0, 0.5, 3.0, _new) is None
    assert pacing.wait_for(10.0, 0.5, 3.0) == pytest.approx(0.5)
    assert pacing.next(10.5, 0.5, 3.0, _new) is second


@breaks("pacing.new-captions-keep-the-gap")
def test_a_missing_caption_gap_is_seen() -> None:
    pacing = Pacing()
    first, second = finished_updates(2)
    pacing.add(first, 10.0)
    pacing.add(second, 10.0)
    assert pacing.next(10.0, 0.0, 3.0, _new) is first
    assert pacing.next(10.0, 0.0, 3.0, _new) is second, (
        "the planted zero gap did not make both captions appear together"
    )


@pins("pacing.new-lines-keep-the-gap")
def test_a_captions_lines_keep_the_chosen_gap() -> None:
    reveal = Reveal()
    reveal.add(7, 10.0)
    assert reveal.step(10.0, 0.25, 3.0, lambda _key: 2)
    assert reveal.shown(7) == 1
    assert not reveal.step(10.1, 0.25, 3.0, lambda _key: 2)
    assert reveal.wait_for(10.1, 0.25, 3.0) == pytest.approx(0.15)
    assert reveal.step(10.25, 0.25, 3.0, lambda _key: 2)


@breaks("pacing.new-lines-keep-the-gap")
def test_lines_revealed_together_are_seen() -> None:
    reveal = Reveal()
    reveal.add(7, 10.0)
    assert reveal.step(10.0, 0.0, 3.0, lambda _key: 2)
    assert reveal.step(10.0, 0.0, 3.0, lambda _key: 2), (
        "the planted zero gap did not reveal the second line immediately"
    )


@pins("pacing.the-longest-wait-wins")
def test_no_text_waits_past_the_longest_wait() -> None:
    pacing = Pacing()
    first, second = finished_updates(2)
    pacing.add(first, 0.0)
    pacing.add(second, 0.0)
    assert pacing.next(0.0, 5.0, 2.0, _new) is first
    assert pacing.next(1.99, 5.0, 2.0, _new) is None
    assert pacing.next(2.0, 5.0, 2.0, _new) is second


@breaks("pacing.the-longest-wait-wins")
def test_an_unbounded_wait_is_seen() -> None:
    pacing = Pacing()
    first, second = finished_updates(2)
    pacing.add(first, 0.0)
    pacing.add(second, 0.0)
    assert pacing.next(0.0, 5.0, 99.0, _new) is first
    assert pacing.next(2.0, 5.0, 99.0, _new) is None, (
        "the planted 99 second bound did not leave the caption waiting"
    )


def _newness_window(qapp: QApplication) -> tuple[CaptionWindow, QRect]:
    window = window_of(qapp, captions=2)
    key = window.view.lines[-1].key
    area = QRect(4, 5, 60, 20)
    window._arrived = {key: 0.0}
    window._newness_drawn = ()
    return window, area


@pins("pacing.newness-repaints-only-its-row")
def test_newness_repaints_only_the_changed_row(qapp: QApplication) -> None:
    window, area = _newness_window(qapp)
    try:
        with (
            patch.object(window.canvas, "line_area", return_value=area),
            patch.object(window.canvas, "update") as update,
        ):
            window._newness(1.0)
            update.assert_called_once_with(area)
    finally:
        window.close()


@breaks("pacing.newness-repaints-only-its-row")
def test_a_whole_canvas_newness_repaint_is_seen(qapp: QApplication) -> None:
    window, _area = _newness_window(qapp)
    try:
        with (
            patch.object(window.canvas, "line_area", return_value=None),
            patch.object(window.canvas, "update") as update,
        ):
            window._newness(1.0)
            update.assert_called_once_with()
    finally:
        window.close()
