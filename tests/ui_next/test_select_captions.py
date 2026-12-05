"""Selecting and copying in a caption window (polyglotic-hq 358, on 340's
design; the user, 2026-11-15: "I want drag and select and ctrl c / right
click to copy"): a drag from a word out of its clause selects across lines,
clauses and captions - no lookup - kept until a click elsewhere or Esc, and
copied by a right-click on it or Ctrl+C; within the clause it is the phrase
pinned as before, and copyable too. Real windows, offscreen; made-up
captions."""

import logging
from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget
from tests.ui_next import test_lookup_card as cards
from tests.ui_next.made_up import finished_updates
from tests.ui_next.test_caption_flow import a_chinese_face
from tests.ui_next.test_lookup_card import Keys, card, click, find, mouse, window
from tests.ui_next.test_transcript_lookup import double_click, pinned_lookups

from polyglotic_desktop.core.listening.captions import Clause, Language
from polyglotic_desktop.core.listening.display import RowKind
from polyglotic_desktop.core.listening.selection import Place, Selection
from polyglotic_desktop.ui_next.caption_layout import cursor_x
from polyglotic_desktop.ui_next.caption_selection import (
    held_rects,
    place_at,
    shown,
)
from polyglotic_desktop.ui_next.caption_window import CaptionWindow, drag_distance
from polyglotic_desktop.ui_next.caption_windows import CaptionWindows
from polyglotic_desktop.ui_next.views.captions import Line
from polyglotic_desktop.ui_next.views.lab import CaptionLab, Fill

windows = cards.windows  # the lookup card's fixtures: a window of 40 captions
keys = cards.keys
problem = cards.problem

UNTOUCHED = "what was on the clipboard before"
SAID, MEANT = RowKind.ORIGINAL, RowKind.TRANSLATION

LAYOUTS = {
    "today's": CaptionLab(),
    "new, plain": CaptionLab(flow=True),
    "new, run on": CaptionLab(flow=True, fill=Fill.PAIRED, run_on=True),
    "new, lined up": CaptionLab(flow=True, fill=Fill.PAIRED, aligned=True),
}

FOUNDER_ORIGINAL = "It's like the perfect game to release the inner femininity."
FOUNDER_TRANSLATION = "这就像是释放内在女性气质的完美游戏。"
NEXT_ORIGINAL = "Oh, I thought he's here."
NEXT_TRANSLATION = "哦，我以为他在这里。"


def founder_captions(windows: CaptionWindows) -> tuple[CaptionWindow, int, int]:
    """Put the founder's two made-up captions through the normal arrival port."""
    # Revise the two newest synthetic arrivals so they retain the fixture's
    # settled, fully visible places instead of animating two extra cards in.
    updates = finished_updates(2, start=38)
    replacements = (
        (FOUNDER_ORIGINAL, FOUNDER_TRANSLATION),
        (NEXT_ORIGINAL, NEXT_TRANSLATION),
    )
    for update, (original, translation) in zip(updates, replacements, strict=True):
        windows.apply(
            replace(
                update,
                language=Language("en"),
                clauses=(Clause(original, {Language("en"): translation}),),
            )
        )
    shown_ = window(windows)
    shown_.leaveEvent(None)
    QApplication.processEvents()
    shown_.canvas.repaint()
    added = [line for line, _, _ in shown_.canvas.placed]
    first = next(line for line in added if text_of(line, SAID) == FOUNDER_ORIGINAL)
    second = next(line for line in added if text_of(line, SAID) == NEXT_ORIGINAL)
    return shown_, first.key, second.key


def wrap_after(
    shown_: CaptionWindow,
    key: int,
    side: RowKind,
    prefix: str,
    *,
    scroll: bool = True,
) -> None:
    """Resize until the specified literal is precisely the first visual row."""
    # Searching integer canvas widths also covers window-frame and layout insets;
    # unlike selection geometry, QTextLayout's line boundary is the oracle here.
    # Leave both newly wrapped captions fully inside the offscreen window; a
    # press below the widget is (correctly) ignored by QTest.
    height = shown_.height()
    for width in range(shown_.width(), 239, -1):
        shown_.resize(width, height)
        QApplication.processEvents()
        shown_.canvas.repaint()
        row = shown_.canvas.row_of(key, 0, side)
        assert row is not None
        line = row.layout.lineAt(0)
        end = line.textStart() + line.textLength()
        if row.row.text[:end] == prefix:
            assert row.row.text[:end] == prefix
            if scroll:
                shown_.canvas.scroll_by(96)
                QApplication.processEvents()
                shown_.canvas.repaint()
            return
    raise AssertionError(f"no integer width wrapped the first row after {prefix!r}")


def in_layout(windows: CaptionWindows, lab: CaptionLab) -> CaptionWindow:
    if lab.flow:
        a_chinese_face()  # the new layout's lines overlap without one (357)
    windows.set_look(replace(windows.look, lab=lab))
    shown_ = window(windows)
    QApplication.processEvents()
    shown_.canvas.repaint()
    return shown_


def last_two(shown_: CaptionWindow) -> tuple[Line, Line]:
    """The two newest captions drawn whole."""
    lines = [line for line, _, _ in shown_.canvas.placed]
    return lines[-2], lines[-1]


def point(shown_: CaptionWindow, key: int, side: RowKind, char: int) -> QPointF:
    """On character `char` of `key`'s first clause on `side`, as drawn."""
    row = None
    rect = None
    for line, laid, block in shown_.canvas.placed:
        if line.key == key:
            for candidate in laid.rows:
                if (candidate.row.clause, candidate.row.kind) == (
                    0,
                    side,
                ) and candidate.start <= char < candidate.start + len(
                    candidate.row.text
                ):
                    row, rect = candidate, block
                    break
    assert row is not None and rect is not None
    local = char - row.start
    text_line = row.layout.lineForTextPosition(local)
    x = cursor_x(text_line, local)
    y = rect.y() + row.top + text_line.y() + text_line.height() / 2
    return QPointF(rect.x() + x + 3, min(y, shown_.height() - 2))


def glyph_edge(shown_: CaptionWindow, place: Place) -> float:
    """The drawn x coordinate of ``place``, independently of selection paint.

    Use the row's shaped Qt glyph cursor and its placement offset directly.
    In particular, do not use ``held_rects``/``word_rects`` here: these values
    are the oracle which catches selection paint snapping an endpoint to a word.
    """
    row = None
    block = None
    for line, laid, rect in shown_.canvas.placed:
        if line.key == place.caption:
            for candidate in laid.rows:
                if (candidate.row.clause, candidate.row.kind) == (
                    place.clause,
                    place.side,
                ) and candidate.start <= place.char <= candidate.start + len(
                    candidate.row.text
                ):
                    row, block = candidate, rect
    assert row is not None and block is not None
    # QTextLayout cursor positions are UTF-16 units, while Place uses Python
    # code-point offsets.
    local = place.char - row.start
    units = len(row.row.text[:local].encode("utf-16-le")) // 2
    text_line = row.layout.lineForTextPosition(units)
    return block.x() + cursor_x(text_line, units)


def assert_partial_endpoint_edges(
    shown_: CaptionWindow, selection: Selection, painted: list[QRectF]
) -> None:
    """Compare the outer paint edges with independently shaped carets."""
    first, last = sorted(
        (selection.anchor, selection.focus), key=lambda place: place.reading_order
    )
    assert painted
    assert painted[0].left() == pytest.approx(glyph_edge(shown_, first) - 3.0)
    assert painted[-1].right() == pytest.approx(glyph_edge(shown_, last) + 3.0)


def text_of(line: Line, side: RowKind) -> str:
    return "".join(
        clause.text(side) for clause in shown([line])[0].clauses
    )  # Chinese: no spaces between clauses


def right_click(shown_: CaptionWindow, pos: QPointF) -> None:
    shown_.mousePressEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonPress, pos, shown_.mapToGlobal(pos),
            Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )  # fmt: skip


def drag(shown_: CaptionWindow, start: QPointF, end: QPointF) -> None:
    mouse(shown_, "press", start)
    mouse(shown_, "move", QPointF((start.x() + end.x()) / 2, end.y()))
    mouse(shown_, "move", end)
    mouse(shown_, "release", end)


def qtest_drag(shown_: CaptionWindow, points: list[QPointF]) -> None:
    """A drag delivered through Qt's real mouse-test path."""
    QTest.mousePress(shown_, Qt.MouseButton.LeftButton, pos=points[0].toPoint())
    for position in points[1:]:
        QTest.mouseMove(shown_, position.toPoint())
    QTest.mouseRelease(shown_, Qt.MouseButton.LeftButton, pos=points[-1].toPoint())


def copied() -> str:
    return QGuiApplication.clipboard().text()


def after_the_drag(windows: CaptionWindows, shown_: CaptionWindow) -> str:
    """What a drag within a clause left, for an assertion that it pinned
    its phrase: what's held, the card, the sentence card and the window's
    place. These drags failed now and then in GitHub's whole-suite runs and
    never alone (polyglotic-hq 557, 566); this says which way one went."""
    held, found = shown_.held.selection, windows.card
    return (
        f"held {held} (one clause: {held.one_clause if held else None}),"
        f" card shown {found.isVisible() if found else None}"
        f" pinned {found.model.pinned if found else None},"
        f" window {shown_.geometry().getRect()}"
    )


@pytest.fixture(autouse=True)
def clipboard() -> None:
    QGuiApplication.clipboard().setText(UNTOUCHED)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_cross_caption_drag_only_copies(windows: CaptionWindows, layout: str) -> None:
    shown_ = in_layout(windows, LAYOUTS[layout])
    first, second = last_two(shown_)
    drag(shown_, point(shown_, first.key, SAID, 0), point(shown_, second.key, SAID, 1))
    held = shown_.held.selection
    assert held is not None and shown_.held.watching
    assert not card(windows).pinned  # a selection: no lookup
    assert shown_.canvas.selection is None
    lines = shown_.held.text().split("\n")
    meant = " ".join(c.text(MEANT) for c in shown([first])[0].clauses)
    assert lines == [
        text_of(first, SAID),
        meant,
        text_of(second, SAID)[:2],
    ]
    rects = held_rects(shown_.canvas.placed, held)
    assert rects  # drawn
    right_click(shown_, rects[-1].center())
    assert copied() == shown_.held.text()
    assert shown_.held.selection is not None  # kept: copy again, or Esc


def test_dragged_into_a_translation_keeps_its_partial_endpoint(
    windows: CaptionWindows,
) -> None:
    shown_ = window(windows)
    first, second = last_two(shown_)
    drag(shown_, point(shown_, first.key, SAID, 0), point(shown_, second.key, MEANT, 1))
    lines = shown_.held.text().split("\n")
    meant = " ".join(c.text(MEANT) for c in shown([first])[0].clauses)
    ends_in = shown([second])[0].clauses[0]  # the clause the drag ended in
    assert lines == [
        text_of(first, SAID), meant, ends_in.text(SAID), ends_in.text(MEANT)[:2]
    ]  # fmt: skip


def test_precise_drag_copy_in_both_windows(
    windows: CaptionWindows,
) -> None:
    """Forward and reverse caption-window drags survive both copy routes."""
    shown_ = window(windows)
    first, second = last_two(shown_)
    start = point(shown_, first.key, SAID, 0)
    end = point(shown_, second.key, MEANT, 1)
    gap = QPointF(end.x(), (start.y() + end.y()) / 2)
    qtest_drag(shown_, [start, gap, end])
    assert held_text(shown_) == (
        "我的电脑又卡了，我得重新启动。\n"
        "My computer froze again, I have to restart it.\n"
        "这个游戏的画面很漂亮，\nTh"
    )
    chosen = shown_.held.selection
    assert chosen is not None
    painted = held_rects(shown_.canvas.placed, chosen)
    assert_partial_endpoint_edges(shown_, chosen, painted)
    ctrl_c(shown_)
    assert copied() == held_text(shown_)

    qtest_drag(shown_, [end, gap, start])
    assert held_text(shown_) == (
        "我的电脑又卡了，我得重新启动。\n"
        "My computer froze again, I have to restart it.\n"
        "这个游戏的画面很漂亮，\nTh"
    )
    chosen = shown_.held.selection
    assert chosen is not None
    assert_partial_endpoint_edges(
        shown_, chosen, held_rects(shown_.canvas.placed, chosen)
    )
    QGuiApplication.clipboard().setText(UNTOUCHED)
    right_click(shown_, held_rects(shown_.canvas.placed, chosen)[-1].center())
    assert copied() == held_text(shown_)


@pytest.mark.parametrize("backwards", [False, True], ids=["forwards", "backwards"])
def test_gap_drag_preserves_precise_range_at_every_move(
    windows: CaptionWindows,
    backwards: bool,
) -> None:
    """1484's failing vertical slice: annotation and block gaps are carets.

    This deliberately samples while the button is down.  A regression in the
    missing-hit branch used to replace the cross-caption range with a phrase in
    the pressed row before release, so a release-only assertion missed it.
    """
    windows.set_look(replace(windows.look, reading_lines=("zh",)))
    shown_ = window(windows)
    QApplication.processEvents()
    shown_.canvas.repaint()
    first, second = last_two(shown_)
    assert text_of(first, SAID) == "我的电脑又卡了，我得重新启动。"
    assert text_of(second, SAID) == "这个游戏的画面很漂亮，但是操作有点难。"

    # The fixture's two newest captions must be wholly painted.  Font metrics
    # vary between CI images, so move the actual blocks below the clear band
    # instead of finding a convenient string which happens to remain visible.
    blocks = {
        line.key: rect
        for line, _, rect in shown_.canvas.placed
        if line.key in (first.key, second.key)
    }
    extra_height = max(
        0,
        int(shown_.canvas.clear_top - min(r.top() for r in blocks.values())) + 2,
    )
    if extra_height:
        shown_.resize(shown_.width(), shown_.height() + extra_height)
        QApplication.processEvents()
        shown_.canvas.repaint()
        blocks = {
            line.key: rect
            for line, _, rect in shown_.canvas.placed
            if line.key in (first.key, second.key)
        }
    assert all(
        rect.top() >= shown_.canvas.clear_top
        and rect.bottom() <= shown_.canvas.height()
        for rect in blocks.values()
    )
    first_row = shown_.canvas.row_of(first.key, 0, SAID)
    second_row = shown_.canvas.row_of(second.key, 0, SAID)
    assert first_row is not None and second_row is not None
    assert first_row.band > 0  # this move is through the real pinyin band
    # Use known glyph offsets in these real layout rows, in both directions;
    # neither endpoint depends on a global search through clipped captions.
    start = point(shown_, second.key, SAID, 2)
    end = point(shown_, first.key, SAID, 0)
    # A reading band stands over its text line, inside the row: the line is
    # set a band below the row's top (`caption_layout`), so the band's middle
    # is half a band above the line. Half a band above the row's top is the
    # gap over the band, with no character in it; there, on a Mac's fonts,
    # the nearest text was the caption before, by 0.15 px (polyglotic-hq 2250).
    first_line = blocks[first.key].y() + first_row.top + first_row.layout.lineAt(0).y()
    second_line = (
        blocks[second.key].y() + second_row.top + second_row.layout.lineAt(0).y()
    )
    over_pinyin = QPointF(point(shown_, first.key, SAID, 4))
    over_pinyin.setY(first_line - first_row.band / 2)
    second_pinyin = QPointF(start)
    second_pinyin.setY(second_line - second_row.band / 2)
    between = QPointF(
        point(shown_, second.key, SAID, 0).x(),
        (blocks[first.key].bottom() + blocks[second.key].top()) / 2,
    )
    assert blocks[first.key].bottom() < blocks[second.key].top()
    for key, position in ((second.key, start), (first.key, end)):
        hit = shown_.canvas.hit(position)
        assert hit is not None and hit[0].key == key
        assert blocks[key].contains(position)

    # Freeze the intended carets and their glyph geometry before the press.
    # These are deliberately not inferred from the selection produced by the
    # gesture: a wrong hit therefore cannot manufacture its own expectation.
    whole_range = (
        "我的电脑又卡了，我得重新启动。\n"
        "My computer froze again, I have to restart it.\n这个游"
    )
    if backwards:
        anchor = Place(second.key, 0, 3, SAID)
        press, release = start, end
        samples = (
            (
                over_pinyin,
                Selection(anchor, Place(first.key, 0, 4, SAID)),
                (
                    "又卡了，我得重新启动。\n"
                    "My computer froze again, I have to restart it.\n这个游"
                ),
            ),
            (
                between,
                Selection(anchor, Place(first.key, 1, 0, MEANT)),
                "I have to restart it.\n这个游",
            ),
            (end, Selection(anchor, Place(first.key, 0, 0, SAID)), whole_range),
        )
    else:
        anchor = Place(first.key, 0, 0, SAID)
        press, release = end, start
        samples = (
            (
                between,
                Selection(anchor, Place(first.key, 1, 1, MEANT)),
                "我的电脑又卡了，我得重新启动。\nMy computer froze again, I",
            ),
            (
                second_pinyin,
                Selection(anchor, Place(second.key, 0, 3, SAID)),
                whole_range,
            ),
            (start, Selection(anchor, Place(second.key, 0, 3, SAID)), whole_range),
        )
    QTest.mousePress(shown_, Qt.MouseButton.LeftButton, pos=press.toPoint())
    for position, expected, expected_text in samples:
        QTest.mouseMove(shown_, position.toPoint())
        QApplication.processEvents()
        chosen = shown_.held.selection
        assert chosen == expected
        assert held_text(shown_) == expected_text
        painted = held_rects(shown_.canvas.placed, chosen)
        assert_partial_endpoint_edges(shown_, expected, painted)
    QTest.mouseRelease(shown_, Qt.MouseButton.LeftButton, pos=release.toPoint())

    # Both real copy routes must use the exact range, not a snapped word.
    ctrl_c(shown_)
    assert copied() == samples[-1][2]
    QGuiApplication.clipboard().setText(UNTOUCHED)
    final_rects = held_rects(shown_.canvas.placed, samples[-1][1])
    right_click(shown_, final_rects[-1].center())
    assert copied() == samples[-1][2]


@pytest.mark.parametrize("backwards", [False, True], ids=["forwards", "backwards"])
def test_wrapped_row_one_third_word_to_row_two_second_word(
    windows: CaptionWindows, backwards: bool
) -> None:
    shown_, first, _ = founder_captions(windows)
    wrap_after(shown_, first, SAID, "It's like the perfect game to release ")
    start_char = FOUNDER_ORIGINAL.index("the perfect")
    end_char = FOUNDER_ORIGINAL.index("inner") + len("inner")
    start_place = Place(first, 0, start_char, SAID)
    end_place = Place(first, 0, end_char, SAID)
    expected_left = glyph_edge(shown_, start_place) - 3.0
    expected_right = glyph_edge(shown_, end_place) + 3.0
    positions = [
        point(shown_, first, SAID, start_char),
        point(shown_, first, SAID, end_char - 1),
    ]
    if backwards:
        positions.reverse()

    qtest_drag(shown_, positions)

    literal = "the perfect game to release the inner"
    assert held_text(shown_) == literal, (positions, shown_.held.selection)
    chosen = shown_.held.selection
    assert chosen is not None
    painted = held_rects(shown_.canvas.placed, chosen)
    assert len(painted) == 2
    assert painted[0].left() == pytest.approx(expected_left)
    assert painted[-1].right() == pytest.approx(expected_right)
    ctrl_c(shown_)
    assert copied() == literal


@pytest.mark.parametrize("backwards", [False, True], ids=["forwards", "backwards"])
def test_whole_caption_plus_the_next_captions_first_three_words(
    windows: CaptionWindows, backwards: bool
) -> None:
    shown_, first, second = founder_captions(windows)
    wrap_after(
        shown_,
        first,
        SAID,
        "It's like the perfect game to release the inner ",
        scroll=False,
    )
    end_char = len("Oh, I thought")
    expected_left = glyph_edge(shown_, Place(first, 0, 0, SAID)) - 3.0
    expected_right = glyph_edge(shown_, Place(second, 0, end_char, SAID)) + 3.0
    positions = [
        point(shown_, first, SAID, 0),
        point(shown_, second, SAID, end_char - 1),
    ]
    if backwards:
        positions.reverse()

    qtest_drag(shown_, positions)

    literal = (
        "It's like the perfect game to release the inner femininity.\n"
        "这就像是释放内在女性气质的完美游戏。\n"
        "Oh, I thought"
    )
    assert held_text(shown_) == literal
    chosen = shown_.held.selection
    assert chosen is not None
    painted = held_rects(shown_.canvas.placed, chosen)
    assert painted[0].left() == pytest.approx(expected_left)
    assert painted[-1].right() == pytest.approx(expected_right)
    ctrl_c(shown_)
    assert copied() == literal
    QGuiApplication.clipboard().setText(UNTOUCHED)
    right_click(shown_, painted[-1].center())
    assert copied() == literal


@pytest.mark.parametrize("backwards", [False, True], ids=["forwards", "backwards"])
def test_exactly_two_lines_from_the_first_character(
    windows: CaptionWindows, backwards: bool
) -> None:
    shown_, first, _ = founder_captions(windows)
    prefix = "It's like the perfect game to release the inner "
    wrap_after(shown_, first, SAID, prefix)
    shown_.resize(shown_.width(), shown_.height() + 160)
    QApplication.processEvents()
    shown_.canvas.repaint()
    original_row = shown_.canvas.row_of(first, 0, SAID)
    translation_row = shown_.canvas.row_of(first, 0, MEANT)
    assert original_row is not None and translation_row is not None
    original_end = original_row.layout.lineAt(0).textLength()
    translation_end = translation_row.layout.lineAt(0).textLength()
    translation_prefix = FOUNDER_TRANSLATION[:translation_end]
    assert FOUNDER_ORIGINAL[:original_end] == prefix
    assert translation_prefix == "这就像是释放内在女性气质的完美游戏。"
    expected_left = glyph_edge(shown_, Place(first, 0, 0, SAID)) - 3.0
    expected_right = glyph_edge(shown_, Place(first, 0, translation_end, MEANT)) + 3.0
    positions = [
        point(shown_, first, SAID, 0),
        point(shown_, first, SAID, original_end - 1),
        point(shown_, first, MEANT, translation_end - 1),
    ]
    if backwards:  # the same two lines, pressed on the translation's last character
        positions.reverse()
    qtest_drag(shown_, positions)

    literal = (
        "It's like the perfect game to release the inner femininity.\n"
        "这就像是释放内在女性气质的完美游戏。"
    )
    assert held_text(shown_) == literal
    chosen = shown_.held.selection
    assert chosen is not None
    expected = Selection(
        Place(first, 0, 0, SAID),
        Place(first, 0, translation_end, MEANT),
    )
    assert {chosen.anchor, chosen.focus} == {expected.anchor, expected.focus}
    painted = held_rects(shown_.canvas.placed, chosen)
    assert painted[0].left() == pytest.approx(expected_left)
    assert painted[-1].right() == pytest.approx(expected_right)
    ctrl_c(shown_)
    assert copied() == literal
    QGuiApplication.clipboard().setText(UNTOUCHED)
    right_click(shown_, painted[-1].center())
    assert copied() == literal


def test_punctuation_click_does_not_pin_a_lookup_or_start_a_window_move(
    windows: CaptionWindows,
) -> None:
    """Punctuation is a precise drag anchor, but is neither word nor chrome."""
    shown_, first, _ = founder_captions(windows)
    punctuation = point(shown_, first, SAID, len(FOUNDER_ORIGINAL) - 1)

    QTest.mouseClick(shown_, Qt.MouseButton.LeftButton, pos=punctuation.toPoint())
    assert not card(windows).pinned
    assert shown_._drag is None
    assert shown_.held.selection is None

    qtest_drag(shown_, [punctuation, point(shown_, first, SAID, 0)])
    assert held_text(shown_) == FOUNDER_ORIGINAL

    _, word = find(shown_, "perfect")
    QTest.mouseClick(shown_, Qt.MouseButton.LeftButton, pos=word.toPoint())
    assert card(windows).pinned

    blank = QPointF(shown_.width() - 40, shown_.height() / 2)
    QTest.mousePress(shown_, Qt.MouseButton.LeftButton, pos=blank.toPoint())
    assert shown_._drag is not None and not shown_._drag.edges
    QTest.mouseRelease(shown_, Qt.MouseButton.LeftButton, pos=blank.toPoint())
    edge = QPointF(shown_.width() - 1, shown_.height() - 1)
    QTest.mousePress(shown_, Qt.MouseButton.LeftButton, pos=edge.toPoint())
    assert shown_._drag is not None and shown_._drag.edges
    QTest.mouseRelease(shown_, Qt.MouseButton.LeftButton, pos=edge.toPoint())


def test_real_mouse_drag_across_sides_keeps_exact_partial_endpoints(
    windows: CaptionWindows,
) -> None:
    """1454's original real-mouse cross-side regression remains intact."""
    shown_ = window(windows)
    first, second = last_two(shown_)
    start = point(shown_, first.key, SAID, 0)
    end = point(shown_, second.key, MEANT, 1)
    gap = QPointF(end.x(), (start.y() + end.y()) / 2)
    literal = (
        "我的电脑又卡了，我得重新启动。\n"
        "My computer froze again, I have to restart it.\n"
        "这个游戏的画面很漂亮，\nTh"
    )
    qtest_drag(shown_, [start, gap, end])
    assert held_text(shown_) == literal
    chosen = shown_.held.selection
    assert chosen is not None
    assert_partial_endpoint_edges(
        shown_, chosen, held_rects(shown_.canvas.placed, chosen)
    )

    qtest_drag(shown_, [end, gap, start])
    assert held_text(shown_) == literal
    chosen = shown_.held.selection
    assert chosen is not None
    assert_partial_endpoint_edges(
        shown_, chosen, held_rects(shown_.canvas.placed, chosen)
    )


def test_single_clause_drag_only_copies(
    windows: CaptionWindows,
) -> None:
    shown_, shared = window(windows), card(windows)
    _, start = find(shown_, "画")
    _, end = find(shown_, "很漂亮")  # under 4: no sentence (522)
    drag(shown_, start, QPointF(end.x() + 4, end.y()))
    assert not shared.pinned, after_the_drag(windows, shown_)
    held = shown_.held.selection
    assert held is not None and held.one_clause
    selected = shown_.held.text()
    assert selected.startswith("画面")
    right_click(shown_, held_rects(shown_.canvas.placed, held)[0].center())
    assert copied() == selected


def test_a_click_still_looks_up_and_a_press_on_no_word_still_moves_it(
    windows: CaptionWindows,
) -> None:
    shown_, shared = window(windows), card(windows)
    _, at = find(shown_, "电脑")
    click(shown_, at)
    assert shared.pinned and shown_.held.selection is None
    mouse(shown_, "press", QPointF(shown_.width() - 40, shown_.height() / 2))
    assert shown_._drag is not None and shown_._selecting is None
    mouse(shown_, "release", QPointF(shown_.width() - 40, shown_.height() / 2))


def test_it_keeps_its_words_as_captions_arrive_and_the_window_resizes(
    windows: CaptionWindows,
) -> None:
    shown_ = window(windows)
    first, second = last_two(shown_)
    drag(shown_, point(shown_, first.key, SAID, 0), point(shown_, second.key, SAID, 1))
    held = shown_.held.text()
    for update in finished_updates(2, start=40):
        windows.apply(update)
    shown_.leaveEvent(None)  # the mouse went: what waited comes in
    QApplication.processEvents()
    shown_.setGeometry(480, 600, 640, 420)
    QApplication.processEvents()
    shown_.canvas.repaint()
    assert shown_.held.text() == held
    in_layout(windows, LAYOUTS["new, run on"])
    assert shown_.held.text() == held  # another layout: the same words
    selection = shown_.held.selection
    assert selection is not None
    assert held_rects(shown_.canvas.placed, selection)


def test_esc_and_a_click_elsewhere_let_go_of_it(
    windows: CaptionWindows, keys: Keys
) -> None:
    shown_ = window(windows)
    first, second = last_two(shown_)
    start = point(shown_, first.key, SAID, 0)
    end = point(shown_, second.key, SAID, 1)

    def select() -> None:
        drag(shown_, start, end)
        assert shown_.held.selection is not None

    select()
    QApplication.sendEvent(
        shown_,
        QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
        ),
    )
    assert shown_.held.selection is None  # Esc while this app has the keyboard
    select()
    keys.held.add("escape")
    shown_.held._look_at_keys()
    assert shown_.held.selection is None  # Esc over a game: read, not taken
    select()
    elsewhere = QWidget()
    QApplication.sendEvent(
        elsewhere,
        QMouseEvent(
            QEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(-500, -500),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        ),
    )  # fmt: skip
    assert shown_.held.selection is None  # a click on another of its windows
    elsewhere.deleteLater()
    select()
    click(shown_, QPointF(shown_.width() - 40, shown_.height() / 2))
    assert shown_.held.selection is None  # a click elsewhere in the window
    select()
    right_click(shown_, QPointF(shown_.width() - 40, end.y()))
    assert shown_.held.selection is None  # and a right-click: its caption, 333's
    select()
    shown_.set_locked(True)
    assert shown_.held.selection is None
    shown_.set_locked(False)


def test_a_click_on_another_app_lets_go_of_it(
    windows: CaptionWindows, keys: Keys, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown_ = window(windows)
    first, second = last_two(shown_)
    drag(shown_, point(shown_, first.key, SAID, 0), point(shown_, second.key, SAID, 1))
    monkeypatch.setattr(
        "polyglotic_desktop.ui_next.caption_selection.QCursor.pos",
        lambda: shown_.mapToGlobal(QPointF(10, 10).toPoint()),
    )
    keys.held.add("mouse")
    shown_.held._look_at_keys()
    assert shown_.held.selection is not None  # a click on the window itself
    away = shown_.geometry().bottomRight() + QPointF(300, 300).toPoint()
    monkeypatch.setattr(
        "polyglotic_desktop.ui_next.caption_selection.QCursor.pos", lambda: away
    )
    keys.held.add("mouse")
    shown_.held._look_at_keys()
    assert shown_.held.selection is None


def ctrl_c(to: QWidget) -> bool:
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier, "c"
    )
    return QApplication.sendEvent(to, event) and event.isAccepted()


def test_ctrl_c_copies_it_while_this_app_has_the_keyboard(
    windows: CaptionWindows,
) -> None:
    shown_ = window(windows)
    first, second = last_two(shown_)
    drag(shown_, point(shown_, first.key, SAID, 0), point(shown_, second.key, SAID, 1))
    somewhere = QWidget()
    ctrl_c(somewhere)
    assert copied() == shown_.held.text()
    QGuiApplication.clipboard().setText(UNTOUCHED)
    typing = QLineEdit("typed")
    typing.show()
    typing.setFocus()
    QApplication.processEvents()
    if QApplication.focusWidget() is typing:  # offscreen: focus where it can
        ctrl_c(typing)
        assert copied() != shown_.held.text()  # a text field's own Ctrl+C
    typing.close()
    typing.deleteLater()
    somewhere.deleteLater()


def test_with_a_selected_phrase_ctrl_c_copies_only_the_phrase(
    windows: CaptionWindows,
) -> None:
    """950: Ctrl+C copies the selected caption phrase even when a lookup card
    is pinned for it, yielding to the lookup card only when text is selected
    inside the lookup card itself."""
    shown_, shared = window(windows), card(windows)
    _, start = find(shown_, "画")
    _, end = find(shown_, "很漂亮")  # under 4: no sentence (522)
    drag(shown_, start, QPointF(end.x() + 4, end.y()))
    assert not shared.pinned, after_the_drag(windows, shown_)
    assert not shown_.held.copy_is_cards(), after_the_drag(windows, shown_)
    somewhere = QWidget()
    ctrl_c(somewhere)
    assert copied() == shown_.held.text()
    somewhere.deleteLater()


def test_the_place_under_the_mouse_is_between_characters_and_off_text_the_nearest(
    windows: CaptionWindows,
) -> None:
    shown_ = window(windows)
    _, second = last_two(shown_)
    at = point(shown_, second.key, SAID, 2)
    found = place_at(shown_.canvas.placed, at, shown_.canvas.clear_top)
    assert found is not None and (found.caption, found.side) == (second.key, SAID)
    assert found.char in (2, 3)
    below = place_at(
        shown_.canvas.placed,
        QPointF(at.x(), shown_.height() + 200),
        shown_.canvas.clear_top,
    )
    assert below is not None and below.caption == second.key
    assert place_at([], at, 0.0) is None


def test_a_selection_over_a_caption_gone_holds_the_rest(
    windows: CaptionWindows,
) -> None:
    shown_ = window(windows)
    first, second = last_two(shown_)
    gone = Selection(Place(-5, 0, 0, SAID), Place(second.key, 0, 1, SAID))
    shown_.held.hold(gone)
    assert shown_.held.text().split("\n")[-1] == text_of(second, SAID)[:1]
    shown_.held.clear()
    assert first.key < second.key


def test_nothing_selected_or_copied_is_logged(
    windows: CaptionWindows, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    shown_ = window(windows)
    first, second = last_two(shown_)
    drag(shown_, point(shown_, first.key, SAID, 0), point(shown_, second.key, SAID, 1))
    selection = shown_.held.selection
    assert selection is not None
    right_click(shown_, held_rects(shown_.canvas.placed, selection)[0].center())
    said = text_of(first, SAID)
    assert said and all(said not in record.getMessage() for record in caplog.records)


# -- character by character (polyglotic-hq 395) ----------------------------------------


def on(shown_: CaptionWindow, text: str) -> QPointF:
    """A point on the first character of `text` in the newest lines."""
    return find(shown_, text)[1]


def held_text(shown_: CaptionWindow) -> str:
    return shown_.held.text()


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_drag_selects_each_character_on_its_own(
    windows: CaptionWindows, layout: str
) -> None:
    """The user's preview-1 feedback (2026-11-16): "gang gang can't
    highlight individual gang, then can't highlight na individually - I
    want each character to be selectable one by one". 游戏 is one word of
    the split, as 刚刚 is: a drag selects 游, then 游戏, then 游戏的."""
    shown_, shared = in_layout(windows, LAYOUTS[layout]), card(windows)
    start = on(shown_, "游戏的")
    nudge = QPointF(drag_distance() + 1, 0)
    hit = shown_.canvas.hit(start + nudge)
    assert hit is not None and hit[1].row.text[hit[3]] == "游"  # still on 游
    pressed_on = shown_._marked_at(start)  # the word a press there selects from
    drag(shown_, start, start + nudge)
    # failed now and then in a GitHub shard, never alone (polyglotic-hq 566,
    # 576, 578): which way it went, and whether the press found the word
    assert held_text(shown_) == "游", (
        f"pressed on {pressed_on}; {after_the_drag(windows, shown_)}"
    )
    assert not shared.pinned  # a drag only selects for copying
    for to, wanted in (("戏的", "游戏"), ("的画", "游戏的")):
        drag(shown_, start, on(shown_, to) + QPointF(2, 0))
        assert held_text(shown_) == wanted
        held = shown_.held.selection
        assert held is not None
        right_click(shown_, held_rects(shown_.canvas.placed, held)[0].center())
        assert copied() == wanted


def test_from_the_middle_of_a_word_too(windows: CaptionWindows) -> None:
    """Its second character alone, then on into the next word: 戏, 戏的."""
    shown_ = window(windows)
    start = on(shown_, "戏的")
    drag(shown_, start, start + QPointF(drag_distance() + 1, 0))
    assert held_text(shown_) == "戏"
    drag(shown_, start, on(shown_, "的画") + QPointF(2, 0))
    assert held_text(shown_) == "戏的"


def test_an_english_word_a_letter_at_a_time(windows: CaptionWindows) -> None:
    shown_ = window(windows)
    start = on(shown_, "beautiful")
    drag(shown_, start, on(shown_, "autiful") + QPointF(1, 0))
    assert held_text(shown_) == "bea"


def test_copy_is_what_was_highlighted_punctuation_and_all(
    windows: CaptionWindows,
) -> None:
    """The lookup trims a phrase's punctuation; the copy doesn't."""
    shown_, shared = window(windows), card(windows)
    drag(shown_, on(shown_, "漂亮，"), on(shown_, "，") + QPointF(2, 0))
    assert held_text(shown_) == "漂亮，"
    assert not shared.pinned


def test_across_captions_it_starts_at_the_character_pressed_on(
    windows: CaptionWindows,
) -> None:
    """From 游, the first character of 游戏, back into the caption before:
    it ends after 游, not stretched to the end of its word."""
    shown_ = window(windows)
    marked, start = find(shown_, "游戏的")
    shown_row = shown_.canvas.shown_row(marked.key, marked.row)
    assert shown_row is not None
    text = shown_row[1].row.text
    keys = [line.key for line, _, _ in shown_.canvas.placed]
    before = keys[keys.index(marked.key) - 1]
    drag(shown_, start, point(shown_, before, SAID, 1))
    last = held_text(shown_).split(chr(10))[-1]
    assert last == text[: text.index("游") + 1]


def test_a_small_wobble_is_still_a_click(windows: CaptionWindows) -> None:
    shown_, shared = window(windows), card(windows)
    start = on(shown_, "游戏的")
    drag(shown_, start, start + QPointF(drag_distance() - 2, 0))
    assert shown_.held.selection is None  # a click: no selection
    assert shared.pinned and shared.model.word == "游戏"  # the word looked up


def test_a_double_click_selects_the_word(windows: CaptionWindows) -> None:
    shown_ = window(windows)
    at = on(shown_, "游戏的")
    click(shown_, at)
    shown_.mouseDoubleClickEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonDblClick, at, shown_.mapToGlobal(at),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )  # fmt: skip
    mouse(shown_, "release", at)
    assert held_text(shown_) == "游戏"
    assert shown_.held.watching


def test_a_double_click_is_one_lookup(
    windows: CaptionWindows, monkeypatch: pytest.MonkeyPatch
) -> None:
    """polyglotic-hq 400 (found by 397): with no double-click handler, Qt's
    own sent the press again and its release pinned the word twice - two
    lookups, the second turning a word assumed known new (#752), and two in
    DECISIONS #176 (d)'s count. Through Qt's own event handling."""
    shown_, shared = window(windows), card(windows)
    told = pinned_lookups(shared, monkeypatch)
    at = on(shown_, "游戏的")
    double_click(shown_, at)
    assert told == [True]
    assert shared.pinned and shared.model.word == "游戏"
    assert held_text(shown_) == "游戏"
