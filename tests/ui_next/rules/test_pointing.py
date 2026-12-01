"""The pointing family's rules, exercised on real offscreen windows.

These tests distinguish points on glyphs from gaps and chrome, and exercise
the complete press/move/release path.  Each rule also has a deliberately
planted fault which demonstrates that its pin can fail.
"""

from unittest.mock import patch

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from tests.ui_next.test_lookup_card import (
    card,
    find,
    keys,
    mouse,
    problem,
    window,
    windows,
)
from tests.ui_next.test_select_captions import SAID, drag, last_two, point
from tools.scene_replay.rulebook import breaks, pins

from polyglotic_desktop.ui_next.caption_window import CaptionWindow
from polyglotic_desktop.ui_next.caption_windows import CaptionWindows

__all__ = ["keys", "problem", "windows"]


@pins("pointing.only-ink-is-a-word")
def test_a_word_hits_but_the_gap_beside_it_does_not(windows: CaptionWindows) -> None:
    shown = window(windows)
    word, at = find(shown, "电脑")
    assert shown._marked_at(at) == word
    assert shown._marked_at(QPointF(shown.width() - 40, at.y())) is None


@breaks("pointing.only-ink-is-a-word")
def test_a_planted_wordless_hit_test_is_seen(windows: CaptionWindows) -> None:
    shown = window(windows)
    _, at = find(shown, "电脑")
    with patch.object(shown.canvas, "hit", return_value=None):
        assert shown._marked_at(at) is None


@pins("pointing.hover-lights-one-word")
def test_hover_lights_exactly_the_word_under_the_pointer(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    word, at = find(shown, "电脑")
    mouse(shown, "move", at, held=False)
    assert shown.canvas.hovered == word
    mouse(shown, "move", QPointF(shown.width() - 40, at.y()), held=False)
    assert shown.canvas.hovered is None


@pins("pointing.hover-lights-one-word")
def test_words_point_correctly_with_the_side_panel_on_the_left(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    word, canvas_point = find(shown, "电脑")
    caption = QRect(shown.frameGeometry())
    shown._build_side_panel()
    assert shown.side_panel is not None
    shown._panel_caption_geometry = caption
    shown._panel_side = "left"
    shown.resize(caption.width() + shown.side_panel.width(), caption.height())
    shown._attach_side_panel()
    window_point = canvas_point + QPointF(shown.canvas.pos())

    mouse(shown, "move", window_point, held=False)
    assert shown.canvas.hovered == word
    mouse(shown, "press", window_point)
    assert shown._selecting is not None
    assert shown._selecting.word == word


@breaks("pointing.hover-lights-one-word")
def test_a_hover_that_keeps_the_previous_word_is_seen(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    word, at = find(shown, "电脑")
    mouse(shown, "move", at, held=False)
    with patch.object(shown, "_hover"):
        mouse(shown, "move", QPointF(shown.width() - 40, at.y()), held=False)
    assert shown.canvas.hovered == word


@pins("pointing.a-drag-selects-across-rows")
def test_a_drag_selects_in_reading_order_across_caption_rows(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    first, second = last_two(shown)
    drag(shown, point(shown, first.key, SAID, 0), point(shown, second.key, SAID, 1))
    selected = shown.held.selection
    assert selected is not None
    assert len(shown.held.text().splitlines()) == 2


@breaks("pointing.a-drag-selects-across-rows")
def test_a_planted_click_instead_of_a_drag_is_seen(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    first, _ = last_two(shown)
    at = point(shown, first.key, SAID, 0)
    mouse(shown, "press", at)
    mouse(shown, "release", at)
    assert shown.held.selection is None


@pins("pointing.click-looks-up-drag-selects")
def test_click_looks_up_the_word_while_drag_selects_the_phrase(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    _, at = find(shown, "电脑")
    mouse(shown, "press", at)
    mouse(shown, "release", at)
    assert card(windows).pinned
    _, end = find(shown, "很漂亮")
    drag(shown, at, end)
    assert shown.held.selection is not None


@breaks("pointing.click-looks-up-drag-selects")
def test_a_planted_missing_release_does_not_look_up(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    _, at = find(shown, "电脑")
    mouse(shown, "press", at)
    assert not card(windows).pinned


@pins("pointing.blank-moves-edge-resizes")
def test_blank_space_moves_the_window_and_its_edge_resizes_it(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    shown.setGeometry(100, 100, 700, 300)
    blank = QPointF(shown.width() - 40, shown.height() / 2)
    mouse(shown, "press", blank)
    assert shown._drag is not None and not shown._drag.edges
    mouse(shown, "release", blank)
    edge = QPointF(shown.width() - 1, shown.height() - 1)
    mouse(shown, "press", edge)
    assert shown._drag is not None and shown._drag.edges
    mouse(shown, "release", edge)


@breaks("pointing.blank-moves-edge-resizes")
def test_a_planted_locked_window_takes_neither_drag(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    shown.set_locked(True)
    mouse(shown, "press", QPointF(shown.width() - 1, shown.height() - 1))
    assert shown._drag is None


@pins("pointing.a-pointer-move-cannot-continue-a-lost-drag")
def test_a_pointer_move_with_no_button_ends_a_lost_drag(
    windows: CaptionWindows,
) -> None:
    shown = window(windows)
    corner = QPointF(shown.width() - 1, shown.height() - 1)
    mouse(shown, "press", corner)
    event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        corner + QPointF(100, 100),
        shown.mapToGlobal((corner + QPointF(100, 100)).toPoint()),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    shown.mouseMoveEvent(event)
    assert shown._drag is None


@breaks("pointing.a-pointer-move-cannot-continue-a-lost-drag")
def test_the_old_lost_drag_fault_is_seen(windows: CaptionWindows) -> None:
    shown = window(windows)
    corner = QPointF(shown.width() - 1, shown.height() - 1)
    mouse(shown, "press", corner)
    with patch.object(CaptionWindow, "mouseReleaseEvent"):
        event = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            corner,
            shown.mapToGlobal(corner.toPoint()),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        shown.mouseMoveEvent(event)
    assert shown._drag is not None
