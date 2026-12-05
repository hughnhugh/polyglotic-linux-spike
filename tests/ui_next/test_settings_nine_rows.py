"""Settings is one column of rows a learner reads at a glance (crosswalk
row 42; DECISIONS #301, the founder, 2026-12-03: "the settings can be just
about completely flattened"): App language, Light/dark/system, App text
size, Caption contrast, Keyboard shortcuts, Keep sessions, Recording mode,
Own-speech appearance, Readings and links. No search field, no preset band,
no More list. Recording mode has no setting on this build: its row waits
for one (`settings_page.ROW_PROVIDERS`).

Each test drives the real page: clicks and keys on what's shown."""

from collections.abc import Iterator

import pytest
import shiboken6
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QLineEdit,
    QSlider,
    QWidget,
)
from tests.budget_judge import Sampled, sampled, within
from tests.ui.fakes import MemorySettingsStore

from polyglotic_desktop.core.listening.sources import SourceId
from polyglotic_desktop.main import Panels
from polyglotic_desktop.perf.budgets import Budget
from polyglotic_desktop.ui.recorded_captions import MIC
from polyglotic_desktop.ui.settings import Settings
from polyglotic_desktop.ui_next import settings_page
from polyglotic_desktop.ui_next.caption_windows import CaptionWindows
from polyglotic_desktop.ui_next.controls import Card
from polyglotic_desktop.ui_next.main_window import MainWindow
from polyglotic_desktop.ui_next.settings_page import SECTIONS, SettingsPage
from polyglotic_desktop.ui_next.views.caption_window import CaptionLook
from polyglotic_desktop.ui_next.views.panels import (
    LanguagesView,
    LookView,
    SessionLanguages,
)

FIRST_SHOW = Budget("settings_first_show", 37.5, "Settings' first show: its rows")
"""Crosswalk row 42: "First show within 37.5 ms"."""

ROWS = (
    ("settings.row.app_language", "App language"),
    ("settings.row.light_dark", "Light or dark"),
    ("settings.row.text_size", "App text size"),
    ("settings.row.caption_contrast", "Caption contrast"),
    ("settings.row.keyboard_shortcuts", "Keyboard shortcuts"),
    ("settings.row.keep_sessions", "Keep sessions"),
    ("settings.row.own_speech", "Own-speech appearance"),
    ("settings.row.readings_links", "Readings and links"),
)
"""The rows shown, top to bottom: row 42's nine, Recording mode left out
until its setting is on this build."""

MADE: list[QWidget] = []


@pytest.fixture(autouse=True)
def deleted() -> Iterator[None]:
    """Each page deleted at the end of its test, its panels with it."""
    yield
    while MADE:
        made = MADE.pop()
        if shiboken6.isValid(made):
            made.close()
            shiboken6.delete(made)


def page_with(look: LookView | None = None) -> SettingsPage:
    action = QAction("Tell us")
    page = SettingsPage(
        [("margin", "Margin")],
        action,
        [("de", "Deutsch")],
        look=look or LookView(CaptionLook()),
        speech=LanguagesView(SessionLanguages()),
    )
    page.keep = action  # type: ignore[attr-defined]  # alive as long as it
    page.resize(900, 700)  # the main window's room for a page
    MADE.append(page)
    return page


def shown(qapp: QApplication, page: SettingsPage) -> SettingsPage:
    """`page` in a real main window, as `main` holds it (beside Home, its
    entry at the sidebar's foot), opened by a click on that entry."""
    window = MainWindow(QAction("Quit"))
    MADE.append(window)
    window.add_page("home", "Home", QWidget())
    window.add_page("settings", "Settings", page, "foot")
    window.resize(1100, 740)
    window.show()
    qapp.processEvents()
    QTest.mouseClick(window.nav_buttons["settings"], Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert window.current == "settings" and page.isVisible()
    return page


def visible_rows(page: SettingsPage) -> list[QWidget]:
    found = [
        w
        for w in page.findChildren(QWidget)
        if w.objectName().startswith("settings.row.") and w.isVisible()
    ]
    return sorted(found, key=lambda w: w.mapTo(page, QPoint(0, 0)).y())


@pytest.mark.row(42)
def test_settings_shows_the_rows_in_order_and_nothing_else(
    qapp: QApplication,
) -> None:
    page = shown(qapp, page_with())
    rows = visible_rows(page)
    assert [(r.objectName(), r.title.text()) for r in rows] == list(ROWS)  # type: ignore[attr-defined]
    # nothing else: every card shown is a row or in one
    for card in page.findChildren(Card):
        if card.isVisible():
            assert any(r is card or r.isAncestorOf(card) for r in rows), (
                card.objectName()
            )
    # the head is the title alone: no sections' tabs, no dropdown of them
    tabs = page.findChild(QWidget, "settings.sections")
    picker = page.findChild(QWidget, "settings.section_picker")
    assert tabs is not None and not tabs.isVisible()
    assert picker is not None and not picker.isVisible()


@pytest.mark.row(42)
def test_no_search_field_and_no_more_list(qapp: QApplication) -> None:
    page = shown(qapp, page_with())
    rows = page.findChild(QWidget, "settings.rows")
    assert rows is not None and rows.isVisible()
    assert not [e for e in rows.findChildren(QLineEdit) if e.isVisible()]
    for edit in page.findChildren(QLineEdit):
        if edit.isVisible():
            words = f"{edit.placeholderText()} {edit.accessibleName()}".lower()
            assert "search" not in words and "find" not in words
    for widget in page.findChildren(QWidget):
        if widget.isVisible():
            name = widget.objectName().lower()
            assert "search" not in name and ".more" not in name, name
    for button in page.findChildren(QAbstractButton):
        if button.isVisible():
            assert not button.text().startswith("More"), button.text()


def test_start_at_sign_in_and_notices_sit_in_app_language(
    qapp: QApplication,
) -> None:
    page = page_with()
    page.offer_start_at_sign_in(False)  # the OS can, for this copy
    page.set_notices("Some notices.")
    shown(qapp, page)
    row = page.findChild(QWidget, "settings.row.app_language")
    assert row is not None and row.isVisible()
    start = page.findChild(QAbstractButton, "settings.start_at_sign_in")
    notices = page.findChild(QAbstractButton, "settings.notices")
    assert start is not None and notices is not None
    assert start.isVisible() and row.isAncestorOf(start)
    assert notices.isVisible() and row.isAncestorOf(notices)
    chosen: list[bool] = []
    page.start_at_sign_in_chosen.connect(chosen.append)
    QTest.mouseClick(start, Qt.MouseButton.LeftButton)
    assert chosen == [True]
    titles: list[str] = []

    def read_and_close() -> None:
        dialog = QApplication.activeModalWidget()
        assert dialog is not None
        titles.append(dialog.windowTitle())
        dialog.close()

    QTimer.singleShot(0, read_and_close)
    QTest.mouseClick(notices, Qt.MouseButton.LeftButton)
    assert titles == ["Third-party notices"]


def test_caption_contrast_row_moves_every_caption_window(
    qapp: QApplication,
) -> None:
    settings = Settings(MemorySettingsStore({}))
    windows = CaptionWindows(None, MIC)
    try:
        windows.set_captioned([("one", SourceId("one")), ("two", SourceId("two"))])
        panels = Panels(settings, windows)
        page = shown(qapp, page_with(panels.look))
        row = page.findChild(QWidget, "settings.row.caption_contrast")
        sliders = [s for s in row.findChildren(QSlider) if s.isVisible()] if row else []
        assert len(sliders) == 1  # one slider
        slider = sliders[0]
        slider.setFocus()
        QTest.keyClick(slider, Qt.Key.Key_End)  # crisp: as far as it goes
        assert sorted(windows.windows) == ["one", "two"]
        assert [w.look.contrast for w in windows.windows.values()] == [100, 100]
        QTest.keyClick(slider, Qt.Key.Key_Home)  # soft
        assert [w.look.contrast for w in windows.windows.values()] == [-100, -100]
        panels.save_look()  # as once it settles
        assert settings.value.caption_contrast == -100
    finally:
        windows.close()


@pytest.mark.timing
@pytest.mark.row(42)
def test_first_show_within_37_5_ms(qapp: QApplication) -> None:
    def take() -> Sampled:
        pages = [page_with() for _ in range(5)]  # made unseen, as at the start
        return sampled(qapp, [page.show for page in pages], warm=False)

    within(FIRST_SHOW, take)


def test_first_show_builds_no_former_section(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = page_with()
    calls: list[str] = []
    original = page._make

    def counted(key: str) -> None:
        calls.append(key)
        original(key)

    monkeypatch.setattr(page, "_make", counted)
    shown(qapp, page)
    assert calls == []


def test_all_settings_reaches_every_former_section_and_back(
    qapp: QApplication,
) -> None:
    """1870 r2: the former sections stay one click away until the later
    rounds retire them - All settings, at the rows' foot, lists every one
    (Hotkeys is a row now: Keyboard shortcuts); each opens with one click;
    Back to Settings is the rows."""
    page = shown(qapp, page_with())
    rows = page.findChild(QWidget, "settings.rows")
    every = page.findChild(QAbstractButton, "settings.all_settings")
    back = page.findChild(QAbstractButton, "settings.back_to_rows")
    assert rows is not None and every is not None and back is not None
    assert every.isVisible() and rows.isAncestorOf(every)
    assert not back.isVisible()
    former = [k for k in SECTIONS if k not in settings_page.IN_ROWS]

    def listed() -> list[QAbstractButton]:
        found = [
            b
            for b in rows.findChildren(QAbstractButton)
            if b.objectName().startswith("settings.former.") and b.isVisible()
        ]
        return sorted(found, key=lambda b: b.mapTo(rows, QPoint(0, 0)).toTuple())

    assert listed() == []  # folded away until asked for
    for key in former:
        QTest.mouseClick(every, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        names = [b.objectName().removeprefix("settings.former.") for b in listed()]
        assert sorted(names) == sorted(former), names
        (opens,) = [b for b in listed() if b.objectName().endswith(f".{key}")]
        QTest.mouseClick(opens, Qt.MouseButton.LeftButton)  # one click
        qapp.processEvents()
        assert page.section[key].isVisible() and not rows.isVisible(), key
        assert not any(page.section[k].isVisible() for k in former if k != key)
        assert back.isVisible()
        QTest.mouseClick(back, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert rows.isVisible() and not back.isVisible(), key
        assert visible_rows(page)[0].objectName() == ROWS[0][0]
        if listed():  # the list stays open, as the learner left it
            QTest.mouseClick(every, Qt.MouseButton.LeftButton)
            qapp.processEvents()


@pytest.mark.parametrize("size", [(1100, 740), (900, 600)])
def test_a_way_in_to_hotkeys_lands_on_the_keyboard_shortcuts_row(
    qapp: QApplication, size: tuple[int, int]
) -> None:
    """The tray's hotkey-conflict item (`main.open_hotkeys_settings`, 966)."""
    page = shown(qapp, page_with())
    page.window().resize(*size)
    qapp.processEvents()
    page.show_section("look")  # somewhere else first
    page.show_section("hotkeys")  # what the opener calls
    qapp.processEvents()
    row = page.rows["keyboard_shortcuts"]
    view = page.viewport()
    top = row.mapTo(view, QPoint(0, 0)).y()
    assert row.isVisible() and 0 <= top <= view.height() // 4, top
    first = min(
        card.mapTo(view, QPoint(0, 0)).y()
        for card in page.section["hotkeys"].findChildren(Card)
        if card.isVisible()
    )
    assert first < view.height() // 2, first  # a Hotkeys card, not only the title


def test_a_way_in_to_hotkeys_lands_there_when_the_window_was_hidden(
    qapp: QApplication,
) -> None:
    """From the tray the main window is hidden: the opener calls `go_to`,
    `show_section("hotkeys")`, then shows the window (`main.py:4393-4395`)."""
    page = page_with()
    window = MainWindow(QAction("Quit"))
    MADE.append(window)
    window.add_page("home", "Home", QWidget())
    window.add_page("settings", "Settings", page, "foot")
    window.resize(900, 600)
    window.go_to("settings")
    page.show_section("hotkeys")
    window.show()
    qapp.processEvents()
    top = page.rows["keyboard_shortcuts"].mapTo(page.viewport(), QPoint(0, 0)).y()
    assert 0 <= top <= page.viewport().height() // 4, top
