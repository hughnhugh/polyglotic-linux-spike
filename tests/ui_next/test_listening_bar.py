"""The three-dot listening mark is visible, scales, and uses the window ink."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication
from tests.ui_next.test_caption_window import window_of

from polyglotic_desktop.ui_next import caption_window as caption_window_module
from polyglotic_desktop.ui_next.caption_window import CaptionWindow, paint_loading
from polyglotic_desktop.ui_next.views.caption_window import CaptionLook

GREEN = "#7dff8a"
"""A look's own original colour, unlike the default white."""


@pytest.fixture
def listening(qapp: QApplication) -> Iterator[CaptionWindow]:
    window = window_of(qapp, captions=3, look=CaptionLook(original=GREEN))
    window.always_shown = True
    window.set_listening(True)
    window.canvas.repaint()
    yield window
    window.close()


def test_the_three_dots_are_visible_but_quiet(listening: CaptionWindow) -> None:
    rect = listening.canvas.mark_rect
    assert rect is not None
    assert 20 <= rect.width() <= 40
    assert rect.height() <= 12
    assert rect.bottom() < listening.canvas.height()


def test_it_is_a_bar_long_enough_to_see_at_a_glance(
    listening: CaptionWindow,
) -> None:
    """Historical name: the replacement is a compact, visible dot group."""
    rect = listening.canvas.mark_rect
    assert rect is not None
    image = listening.canvas.grab().toImage().copy(rect)
    visible = sum(
        image.pixelColor(x, y).lightness() > 40
        for x in range(image.width())
        for y in range(image.height())
    )
    assert visible >= 20
    assert rect.width() <= 3 * rect.height()


def test_its_lit_part_sweeps_left_to_right_inside_the_bar() -> None:
    """Historical name: successive dots highlight left to right; still is stable."""
    frames: list[QImage] = []
    for now in (0.0, 0.4, 0.8, None):
        image = QImage(40, 18, QImage.Format.Format_ARGB32)
        image.fill(QColor("black"))
        with QPainter(image) as painter:
            paint_loading(painter, QPointF(3, 7), 1.0, QColor("white"), now)
        frames.append(image)

    def brightest(image: QImage) -> int:
        columns = [
            sum(image.pixelColor(x, y).lightness() for y in range(image.height()))
            for x in range(image.width())
        ]
        return max(range(len(columns)), key=columns.__getitem__)

    assert brightest(frames[0]) < brightest(frames[1]) < brightest(frames[2])
    assert frames[0] == frames[3]  # reduced motion's static frame


def test_it_grows_with_the_text_size(qapp: QApplication) -> None:
    window = window_of(qapp, captions=3, text_size=1.5)
    try:
        window.always_shown = True
        window.set_listening(True)
        window.canvas.repaint()
        rect = window.canvas.mark_rect
        assert rect is not None and rect.width() >= 40
    finally:
        window.close()


def test_it_is_drawn_in_the_window_s_own_colour(
    listening: CaptionWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The brightest dots keep the hue of the look's original colour."""
    monkeypatch.setattr(caption_window_module.time, "monotonic", lambda: 100.7)
    listening.canvas.repaint()
    rect = listening.canvas.mark_rect
    assert rect is not None
    image = listening.canvas.grab().toImage()
    ratio = image.devicePixelRatio()
    pixels = [
        image.pixelColor(round(x * ratio), round(y * ratio))
        for x in range(rect.left(), rect.right())
        for y in range(rect.top(), rect.bottom())
    ]
    brightest = max(pixels, key=QColor.lightness)
    green = QColor(GREEN)
    assert brightest.green() > brightest.red() and brightest.green() > 140
    assert abs(brightest.hue() - green.hue()) <= 12
