"""The caption side panel's geometry and keyboard behaviour, offscreen."""

from functools import partial
from typing import cast

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QWidget
from tests.budget_judge import sampled, within

from polyglotic_desktop.perf import budgets
from polyglotic_desktop.ui_next import style
from polyglotic_desktop.ui_next.panel import (
    SavedPanelLine,
    SidePanel,
    TranscriptPanelLine,
    panel_geometry,
)


def _caption_on_screen(grown: QRect, side: str, width: int) -> QRect:
    if side == "left":
        return grown.adjusted(width, 0, 0, 0)
    if side == "below":
        return grown.adjusted(0, 0, 0, -grown.height() // 2)
    return grown.adjusted(0, 0, -width, 0)


def test_grows_right_without_moving_the_caption() -> None:
    caption = QRect(100, 120, 640, 240)
    grown, panel, side = panel_geometry(caption, QRect(0, 0, 1920, 1080))
    assert side == "right"
    assert _caption_on_screen(grown, side, panel.width()) == caption
    assert panel.left() == caption.width()


def test_grows_left_without_moving_the_caption() -> None:
    caption = QRect(900, 120, 640, 240)
    grown, panel, side = panel_geometry(caption, QRect(0, 0, 1600, 1080))
    assert side == "left"
    assert _caption_on_screen(grown, side, panel.width()) == caption
    assert panel.left() == 0


def test_drawer_is_clamped_inside_each_screen_edge_when_neither_side_fits() -> None:
    available = QRect(1600, 100, 1000, 700)
    for caption in (QRect(1600, 120, 700, 240), QRect(1900, 120, 700, 240)):
        grown, panel, side = panel_geometry(caption, available)
        drawer_left = grown.left() + panel.left()
        assert drawer_left >= available.left()
        assert drawer_left + panel.width() - 1 <= available.right()
        assert side in {"left", "right"}


def test_wayland_grows_below_without_moving_the_caption() -> None:
    caption = QRect(500, 100, 500, 240)
    grown, panel, side = panel_geometry(caption, QRect(0, 0, 1100, 800), wayland=True)
    assert side == "below"
    assert _caption_on_screen(grown, side, panel.width()) == caption
    assert panel.top() == caption.height()


def test_panel_is_a_child_not_an_independent_window(qapp: QApplication) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    assert panel.parentWidget() is parent
    assert not panel.isWindow()
    assert panel.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert panel.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_typing_stays_in_transcript_find(qapp: QApplication) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    parent.show()
    panel.tabs.setCurrentIndex(1)
    panel.show()
    panel.find_field.setFocus()
    qapp.processEvents()
    QTest.keyClicks(panel.find_field, "needle")
    QTest.keyClick(panel.find_field, Qt.Key.Key_A)
    assert panel.find_field.hasFocus()
    assert panel.find_field.text() == "needlea"
    parent.close()


def test_saved_rows_take_their_four_labels_from_line_actions(
    qapp: QApplication,
) -> None:
    from polyglotic_desktop.ui_next.line_actions import LineActionKey, actions
    from polyglotic_desktop.ui_next.panel import SavedPanelLine
    from polyglotic_desktop.ui_next.panel.side_panel import SavedLineRow

    called: list[tuple[LineActionKey, int]] = []
    parent = QWidget()
    panel = SidePanel(parent, lambda action, key: called.append((action, key)))
    panel.set_saved([SavedPanelLine(42, "Made-up saved sentence")])
    row = cast(SavedLineRow, panel.saved.itemWidget(panel.saved.item(0)))
    expected = {action.key: action.name for action in actions(saved=True)}
    assert {key: button.accessibleName() for key, button in row.buttons.items()} == {
        LineActionKey.LISTEN: expected[LineActionKey.LISTEN],
        LineActionKey.COPY: expected[LineActionKey.COPY],
        LineActionKey.SHOW_IN_TRANSCRIPT: expected[LineActionKey.SHOW_IN_TRANSCRIPT],
        LineActionKey.SAVE: expected[LineActionKey.SAVE],
    }
    row.buttons[LineActionKey.LISTEN].click()
    assert called == [(LineActionKey.LISTEN, 42)]


def test_saved_row_wraps_above_four_visible_high_contrast_actions(
    qapp: QApplication,
) -> None:
    from polyglotic_desktop.ui_next.panel.side_panel import SavedLineRow

    parent = QWidget()
    panel = SidePanel(parent)
    panel.set_saved(
        [SavedPanelLine(1, "A long sentence that must wrap all the way through okay?")]
    )
    row = cast(SavedLineRow, panel.saved.itemWidget(panel.saved.item(0)))
    row.resize(340, row.sizeHint().height())
    row.show()
    qapp.processEvents()
    assert len(row.buttons) == 4
    assert all(
        button.geometry().right() <= row.width() for button in row.buttons.values()
    )
    assert all(
        button.property("iconColour") == style.current()["TEXT"]
        for button in row.buttons.values()
    )
    label = row.findChild(QLabel)
    assert label is not None and label.text().endswith("okay?")


def test_panel_updates_the_whole_supplied_session_without_rebuilding(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    panel.set_transcript([f"line {n}" for n in range(1_000)])
    identity = id(panel.transcript)
    panel.set_transcript([f"line {n}" for n in range(1_001)])
    assert id(panel.transcript) == identity
    assert panel.transcript.count() == 1_001


def test_live_transcript_opens_at_latest_and_follows_until_scrolled_back(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    parent.resize(500, 300)
    panel = SidePanel(parent)
    panel.setGeometry(0, 0, 380, 300)
    panel.set_transcript([f"line {n}" for n in range(80)])
    panel.tabs.setCurrentIndex(1)
    panel.show()
    parent.show()
    qapp.processEvents()
    bar = panel.transcript.verticalScrollBar()
    assert bar.value() == bar.maximum()
    bar.setValue(0)
    panel.set_transcript([f"line {n}" for n in range(81)])
    assert bar.value() == 0
    bar.setValue(bar.maximum())
    panel.set_transcript([f"line {n}" for n in range(82)])
    assert bar.value() == bar.maximum()
    parent.close()


def test_transcript_scrolls_only_for_new_rows_while_its_tab_is_visible(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    scrolls = 0

    def count_scrolls() -> None:
        nonlocal scrolls
        scrolls += 1

    panel.transcript.scrollToBottom = count_scrolls  # type: ignore[method-assign]
    panel.set_transcript(["first"])
    parent.show()
    panel.show()
    panel.set_transcript(["first", "second"])
    assert scrolls == 0

    panel.tabs.setCurrentIndex(1)
    assert scrolls == 1
    panel.set_transcript(["first", "second"])
    assert scrolls == 1
    panel.set_transcript(["first", "second", "third"])
    assert scrolls == 2
    parent.close()


def test_following_scrolls_to_latest_when_hidden_panel_is_shown(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    panel.tabs.setCurrentIndex(1)
    panel.set_transcript([f"line {n}" for n in range(80)])
    parent.show()
    panel.show()
    qapp.processEvents()
    bar = panel.transcript.verticalScrollBar()
    assert bar.value() == bar.maximum()
    parent.close()


def test_transcript_scrollbar_uses_the_panel_theme(qapp: QApplication) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    sheet = panel.styleSheet()
    assert "QScrollBar::handle:vertical" in sheet
    assert f"background: {style.current()['SURFACE_3']}" in sheet
    assert "QScrollBar::add-line" in sheet


def test_several_sources_offer_named_filters_and_filter_both_tabs(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    panel.set_sources((("Browser", "#4dd0e1"), ("You", "#7c9cff")))
    panel.set_transcript(
        [
            TranscriptPanelLine(1, "first", "Browser"),
            TranscriptPanelLine(2, "reply", "You"),
            TranscriptPanelLine(3, "next", "Browser"),
        ]
    )
    panel.set_saved(
        [
            SavedPanelLine(1, "first", "Browser"),
            SavedPanelLine(2, "reply", "You"),
        ]
    )
    buttons: list[QAbstractButton] = []
    for n in range(panel.filter_row.count()):
        item = panel.filter_row.itemAt(n)
        assert item is not None
        button = item.widget()
        assert isinstance(button, QAbstractButton)
        buttons.append(button)
    assert [button.text() for button in buttons] == ["All", "Browser", "You"]
    assert buttons[1].icon().isNull() is False
    assert buttons[2].icon().isNull() is False
    assert [panel.transcript.item(n).text() for n in range(3)] == [
        "Browser\nfirst",
        "You\nreply",
        "Browser\nnext",
    ]
    buttons[2].click()
    qapp.processEvents()
    checked = [
        button
        for button in panel.findChildren(QAbstractButton)
        if button.objectName().startswith("side_panel.filter") and button.isChecked()
    ]
    assert [button.text() for button in checked] == ["You"]
    assert panel.transcript.count() == 1
    assert panel.transcript.item(0).text() == "You\nreply"
    assert panel.saved.count() == 1
    saved = panel.saved.itemWidget(panel.saved.item(0))
    assert saved is not None
    source = saved.findChild(QLabel, "side_panel.saved.source")
    assert source is not None
    assert source.text() == "You"


def test_long_source_names_wrap_inside_the_panel_s_width(qapp: QApplication) -> None:
    """The train's lab in Polish (w1j_side_all, side_one, side_saved): All and
    three sources needed 380 px of the panel's 362, and the minimum-size check
    failed. The row wraps instead, and the panel keeps its width."""
    parent = QWidget()
    panel = SidePanel(parent)
    panel.set_sources(
        (
            ("Przeglądarka internetowa", "#4dd0e1"),
            ("Odtwarzacz wideo", "#7c9cff"),
            ("Komunikator głosowy", "#ffb74d"),
        )
    )
    parent.resize(900, 500)
    parent.show()
    panel.show()
    qapp.processEvents()
    try:
        layout = panel.layout()
        assert layout is not None
        inner = panel.contentsRect().width()
        margins = layout.contentsMargins()
        room = inner - margins.left() - margins.right()
        assert panel.filters.minimumSizeHint().width() <= room
        assert layout.minimumSize().width() <= panel.width()
        chips = [
            button
            for button in panel.filters.findChildren(QAbstractButton)
            if button.isVisible()
        ]
        assert len(chips) == 4
        for chip in chips:
            assert chip.geometry().right() < panel.filters.width()
            assert chip.width() >= chip.minimumSizeHint().width()
        assert len({chip.y() for chip in chips}) >= 2  # on more than one line
    finally:
        parent.close()


def test_one_source_has_no_filter(qapp: QApplication) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    panel.set_sources((("Browser", "#4dd0e1"),))
    assert panel.filters.isHidden()


def test_empty_saved_prompt_keeps_the_supplied_save_key_after_refresh(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    panel.set_saved([], "Ctrl+Shift+S")
    panel.set_sources((("Browser", "#4dd0e1"), ("You", "#7c9cff")))
    panel._filter("You")
    assert panel.saved.item(0).text().endswith("(Ctrl+Shift+S)")


def test_idle_build_and_open_stay_within_their_budgets(qapp: QApplication) -> None:
    parent = QWidget()
    parent.resize(960, 300)
    parent.show()
    made: list[SidePanel] = []

    def build() -> None:
        if made:
            made.pop().deleteLater()
            qapp.sendPostedEvents()
        made.append(SidePanel(parent))

    within(budgets.FRAME, lambda: sampled(qapp, [build] * 12))
    panel = made[-1]
    within(
        budgets.CLICK,
        lambda: sampled(
            qapp, [partial(panel.setVisible, bool(n % 2)) for n in range(12)]
        ),
    )
    parent.close()


def test_live_append_at_300_lines_stays_within_open_panel_budget(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    rows = [f"line {n}" for n in range(300)]
    panel.set_transcript(rows)
    panel.show()
    additions = [rows + [f"new line {n}"] for n in range(12)]
    within(
        budgets.NEW_CAPTION_WITH_TRANSCRIPT,
        lambda: sampled(
            qapp, [partial(panel.set_transcript, value) for value in additions]
        ),
    )
    parent.close()


def test_three_source_filter_and_live_append_stay_within_budgets(
    qapp: QApplication,
) -> None:
    parent = QWidget()
    panel = SidePanel(parent)
    sources = (("Browser", "#4dd0e1"), ("Player", "#a5d66f"), ("You", "#7c9cff"))
    rows = [
        TranscriptPanelLine(n, f"line {n}", sources[n % 3][0], sources[n % 3][1])
        for n in range(300)
    ]
    panel.set_sources(sources)
    panel.set_transcript(rows)
    panel.show()
    within(
        budgets.DISPLAY_CHANGE,
        lambda: sampled(
            qapp, [partial(panel._filter, sources[n % 3][0]) for n in range(12)]
        ),
    )
    panel._filter("")
    additions = [
        rows + [TranscriptPanelLine(300 + n, "new", "Browser")] for n in range(12)
    ]
    within(
        budgets.NEW_CAPTION_WITH_TRANSCRIPT,
        lambda: sampled(
            qapp, [partial(panel.set_transcript, value) for value in additions]
        ),
    )
    parent.close()
