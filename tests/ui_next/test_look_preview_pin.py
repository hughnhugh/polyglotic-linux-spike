"""Look's live preview stays in view while the learner scrolls its settings
(polyglotic-hq 1110; the founder, 2026-11-29: "Can we make the subtitle
preview box sticky at the top ... so we can see changes as we scroll down
and adjust other parameters"): pinned under the page's pinned line once
its foot scrolls under it, compact, nothing hidden under it, over all of
Look's tab (Fonts and Reset change it too) and only there, and not at all
in a view too short for it and a row of controls."""

import sys
from collections.abc import Callable, Iterator

import pytest
import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtGui import QAction, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from tests.budget_judge import sampled, within

from polyglotic_desktop.perf import budgets
from polyglotic_desktop.ui_next import style
from polyglotic_desktop.ui_next.caption_preview import FOOT, CaptionPreview
from polyglotic_desktop.ui_next.caption_surface import PAD
from polyglotic_desktop.ui_next.preview_pin import (
    EDGE,
    PINNED_SHARE,
    ROOM_FOR_CONTROLS,
    PreviewSlot,
)
from polyglotic_desktop.ui_next.settings_page import SettingsPage
from polyglotic_desktop.ui_next.views.caption_window import CaptionLook
from polyglotic_desktop.ui_next.views.panels import (
    LanguagesView,
    LookView,
    SessionLanguages,
    Timing,
    TimingView,
)

PAGES: list[SettingsPage] = []
STEP = 48
"""A wheel notch's scroll, px (`caption_surface.WHEEL_STEP`'s size)."""


@pytest.fixture(autouse=True)
def deleted() -> Iterator[None]:
    yield
    while PAGES:
        page = PAGES.pop()
        if shiboken6.isValid(page):
            page.close()
            shiboken6.delete(page)


def look_page(
    qapp: QApplication, height: int = 700, look: LookView | None = None
) -> SettingsPage:
    """Settings on Look, shown, `height` px tall; a tall part after the
    sections, so Look's tab can scroll wholly past."""
    actions = (QAction("Tell us"),)
    page = SettingsPage(
        [("margin", "Margin")],
        *actions,
        look=look or LookView(CaptionLook()),
        timing=TimingView(Timing()),
        speech=LanguagesView(SessionLanguages()),
    )
    page.keep = actions  # type: ignore[attr-defined]
    PAGES.append(page)
    page.resize(1300, height)
    page.show()
    page.show_section("look")
    assert page.look.preview_slot is not None  # Look's cards made, then after them:
    after = QWidget()
    after.setFixedHeight(3000)
    page.content.addWidget(after)
    settle(qapp)
    return page


def settle(qapp: QApplication) -> None:
    """Shown and laid out: its wrapped lines take a few passes."""
    for _ in range(4):
        qapp.processEvents()
        QTest.qWait(10)


def slot_of(page: SettingsPage) -> PreviewSlot:
    slot = page.look.preview_slot
    assert slot is not None
    return slot


def in_tab(page: SettingsPage, widget: QWidget) -> QPoint:
    """`widget`'s top left in Look's tab (the pin's container)."""
    return widget.mapTo(page.section["look"], QPoint(0, 0))


def at(page: SettingsPage, widget: QWidget, y: int = 0) -> int:
    """`widget`'s `y` in the page's view."""
    return widget.mapTo(page.viewport(), QPoint(0, y)).y()


def scroll(qapp: QApplication, page: SettingsPage, value: int) -> None:
    page.verticalScrollBar().setValue(value)
    settle(qapp)


def put(
    qapp: QApplication, page: SettingsPage, widget: QWidget, y: int, to: int
) -> None:
    """Scrolled so `widget`'s `y` is at `to` in the view."""
    for _ in range(5):
        now = at(page, widget, y)
        if now == to:
            return
        scroll(qapp, page, page.verticalScrollBar().value() + now - to)


def past_the_preview(qapp: QApplication, page: SettingsPage, by: int = 40) -> None:
    """Scrolled `by` px past the preview's foot: in Look's settings."""
    slot = slot_of(page)
    put(qapp, page, slot, slot.height(), -by)


def line(page: SettingsPage) -> int:
    """The view's pinned line: under the card's name, once that shows."""
    return page.pinned.height() if page.pinned.isVisible() else 0


def test_it_pins_once_its_foot_scrolls_under_the_pinned_line(
    qapp: QApplication,
) -> None:
    page = look_page(qapp)
    slot = slot_of(page)
    preview = page.look.preview
    assert preview is not None and preview.parentWidget() is slot.band
    assert not slot.pinned and not preview.compact
    assert slot.container is page.section["look"]  # over all of Look's tab
    assert slot.band.geometry().top() == in_tab(page, slot).y()  # in its room
    past_the_preview(qapp, page)
    assert page.pinned.isVisible() and page.pinned.title.text() == "Look"
    assert slot.pinned and preview.compact and preview.isVisible()
    assert at(page, slot.band) == line(page)  # under the card's name
    assert at(page, slot) + slot.height() < line(page)  # its room scrolled away
    # it moves with nothing while the settings scroll under it
    scroll(qapp, page, page.verticalScrollBar().value() + STEP)
    assert slot.pinned and at(page, slot.band) == line(page)


def test_it_goes_back_to_its_room_scrolled_back_and_leaves_at_the_tabs_end(
    qapp: QApplication,
) -> None:
    page = look_page(qapp)
    slot = slot_of(page)
    preview = page.look.preview
    assert preview is not None
    past_the_preview(qapp, page)
    assert slot.pinned
    scroll(qapp, page, 0)  # back up: in its room, full size
    assert not slot.pinned and not preview.compact
    tab = page.section["look"]
    room = in_tab(page, slot)
    assert slot.band.geometry() == QRect(0, room.y(), tab.width(), slot.height())
    assert preview.geometry() == QRect(room.x(), 0, slot.width(), slot.height())
    # the tab's end comes up under it: it's pushed up with it
    past_the_preview(qapp, page)
    put(qapp, page, tab, tab.height(), line(page) + slot.band.height() // 2)
    assert slot.pinned
    assert at(page, slot.band) + slot.band.height() == at(page, tab, tab.height())
    put(qapp, page, tab, tab.height(), -10)  # scrolled past: gone with it
    assert not slot.pinned
    assert at(page, slot.band) + slot.band.height() < 0


def test_it_stays_over_fonts_and_reset_and_leaves_at_the_tabs_end(
    qapp: QApplication,
) -> None:
    """Past the Look card - Fonts' rows, Reset - it stays pinned: they
    change it too (the founder: "see changes as we scroll down and adjust
    other parameters")."""
    page = look_page(qapp)
    slot = slot_of(page)
    past_the_preview(qapp, page)
    assert slot.pinned
    for card in (page.faces, page.reset):  # Fonts' first row, then Reset
        foot = at(page, slot.band) + slot.band.height()
        put(qapp, page, card, 0, foot + 10)
        assert slot.pinned and at(page, slot.band) == line(page), card.objectName()
        assert foot <= at(page, card) < page.viewport().height()  # in view, under it
        assert at(page, page.look, page.look.height()) < at(page, slot.band)
    tab = page.section["look"]
    put(qapp, page, tab, tab.height(), -10)  # the tab's content ended: gone
    assert not slot.pinned


@pytest.mark.parametrize("scale", [1.0, 2.0])
def test_pinned_it_is_compact_within_its_share(
    qapp: QApplication, scale: float
) -> None:
    """At most `PINNED_SHARE` of the view, its newest caption alone, a row
    of controls' room under it - at 100 % and Windows' 200 %."""
    before = style.windows_text_scale()
    style.use_text_scale(scale)
    try:
        page = look_page(qapp, height=760)
        slot = slot_of(page)
        preview = page.look.preview
        assert preview is not None
        past_the_preview(qapp, page)
        assert slot.pinned
        view = page.viewport().height()
        assert preview.height() <= PINNED_SHARE.value * view
        assert preview.height() < slot.height()
        assert slot.band.height() == preview.height() + EDGE
        newest = preview._captions_tall(preview.width(), newest=True)
        assert preview.panel_rect().height() <= newest + 0.5  # one caption
        assert len(preview.lines.lines) > 1  # of the two it shows in its room
        room = view - (at(page, slot.band) + slot.band.height())
        assert room >= style.px(ROOM_FOR_CONTROLS.value)
    finally:
        style.use_text_scale(before)


def test_no_pin_in_a_view_too_short_for_it_and_a_row_of_controls(
    qapp: QApplication,
) -> None:
    page = look_page(qapp, height=250)
    slot = slot_of(page)
    view = page.viewport().height()
    name = page.pinned.sizeHint().height()
    room = view - name - slot.pinned_height(view) - EDGE
    assert room < style.px(ROOM_FOR_CONTROLS.value)  # too short, as the rule has it
    past_the_preview(qapp, page)
    assert not slot.pinned
    assert at(page, slot.band) + slot.band.height() < 0  # scrolled away
    page.resize(1300, 800)  # room enough: it pins where it is
    qapp.processEvents()
    past_the_preview(qapp, page)
    assert slot.pinned


def test_focus_and_a_find_never_land_under_it(qapp: QApplication) -> None:
    page = look_page(qapp)
    slot = slot_of(page)
    slider = page.look.background
    page.activateWindow()
    past_the_preview(qapp, page)
    # a find, or a way in, to a setting under the pinned preview
    put(qapp, page, slider, 0, at(page, slot.band) + slot.band.height() // 2)
    assert slot.pinned
    page.ensureWidgetVisible(slider)
    settle(qapp)
    assert slot.pinned
    assert at(page, slider) >= at(page, slot.band) + slot.band.height()
    assert at(page, slider) >= page.clear_line()
    # Tab and Shift+Tab through Look's settings with it pinned
    page.look.background.setFocus()
    qapp.processEvents()
    for key in [Qt.Key.Key_Backtab] * 8 + [Qt.Key.Key_Tab] * 12:
        focused = page.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, key)
        qapp.processEvents()
        now = page.focusWidget()
        inner = page.widget()
        assert now is not None and inner is not None
        if not inner.isAncestorOf(now):
            continue  # the pinned sections over the view: never under anything
        if page.section["look"].isAncestorOf(now) and slot.pinned:
            under = at(page, slot.band) + slot.band.height()
            assert at(page, now) >= under, now.objectName()
        if page.pinned.isVisible():
            assert at(page, now) >= page.pinned.height(), now.objectName()


def test_its_look_is_the_same_pinned_or_not(qapp: QApplication) -> None:
    """Its newest caption drawn alike in its room and pinned, over the same
    still."""
    page = look_page(qapp)
    slot = slot_of(page)
    preview = page.look.preview
    assert preview is not None
    ink, engine = preview.surface.ink, preview.surface.engine.style

    def newest(picture: QImage) -> QImage:
        panel = preview.panel_rect()
        tall = int(preview._captions_tall(preview.width(), newest=True))
        foot = picture.height() - style.px(FOOT)
        side = PAD  # clear of the panel's rounded corners
        return picture.copy(
            QRect(
                int(panel.left()) + side,
                foot - tall + PAD,
                int(panel.width()) - 2 * side,
                tall - 2 * PAD,
            )
        )

    resting = newest(preview.grab().toImage())
    past_the_preview(qapp, page)
    assert slot.pinned
    pinned = newest(preview.grab().toImage())
    assert (preview.surface.ink, preview.surface.engine.style) == (ink, engine)
    assert resting.size() == pinned.size()
    same = sum(
        resting.pixel(x, y) == pinned.pixel(x, y)
        for y in range(resting.height())
        for x in range(resting.width())
    )
    assert same >= 0.99 * resting.width() * resting.height()


def test_a_screen_reader_meets_it_once_at_looks_top(qapp: QApplication) -> None:
    page = look_page(qapp)
    slot = slot_of(page)
    preview = page.look.preview
    assert preview is not None
    name = preview.accessibleName()
    tab = page.section["look"]

    def named() -> list[QWidget]:
        return [w for w in page.findChildren(QWidget) if w.accessibleName() == name]

    def in_order() -> bool:  # just before the Look card: Look's top
        children = [c for c in tab.children() if isinstance(c, QWidget)]
        return children.index(slot.band) + 1 == children.index(page.look)

    assert named() == [preview] and tab.isAncestorOf(preview)
    assert not slot.accessibleName() and in_order()
    past_the_preview(qapp, page)
    assert slot.pinned and named() == [preview]
    assert len(page.findChildren(CaptionPreview)) == 1  # one, never a copy
    scroll(qapp, page, 0)
    assert in_order()  # back in its place in the card's order


def test_other_sections_never_show_it(qapp: QApplication) -> None:
    page = look_page(qapp)
    past_the_preview(qapp, page)
    assert slot_of(page).pinned
    for key in ("links", "readings", "timing", "app"):
        page.show_section(key)
        qapp.processEvents()
        assert not any(p.isVisible() for p in page.findChildren(CaptionPreview))


class Paints(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.count = 0

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def test_pinned_and_left_alone_it_draws_nothing(qapp: QApplication) -> None:
    """Idle: no timer, no repaint."""
    page = look_page(qapp)
    past_the_preview(qapp, page)
    preview = page.look.preview
    assert preview is not None and slot_of(page).pinned
    QTest.qWait(100)
    paints = Paints()
    preview.installEventFilter(paints)
    slot_of(page).band.installEventFilter(paints)
    QTest.qWait(400)
    assert paints.count == 0


def _timed(name: str, take: object) -> None:
    print(f"\n1110 {name}: {take}", file=sys.stderr)


@pytest.mark.timing
def test_scrolling_with_it_pinned_within_a_frame(qapp: QApplication) -> None:
    """Each wheel notch through Look's settings with the preview pinned:
    within a frame (`budgets.FRAME`); at rest beside it, for the record."""
    page = look_page(qapp)
    bar = page.verticalScrollBar()

    def notches() -> list[Callable[[], object]]:
        def down() -> None:
            bar.setValue(bar.value() + STEP)

        def up() -> None:
            bar.setValue(bar.value() - STEP)

        return [down, up] * 4

    scroll(qapp, page, STEP)  # at rest, its room in view
    assert not slot_of(page).pinned
    resting = sampled(qapp, notches())
    past_the_preview(qapp, page, by=2 * STEP)
    assert slot_of(page).pinned
    within(budgets.FRAME, lambda: sampled(qapp, notches()))
    pinned = sampled(qapp, notches())
    assert slot_of(page).pinned
    _timed("scroll at rest", resting.describe())
    _timed("scroll pinned", pinned.describe())


@pytest.mark.timing
def test_a_drag_step_with_it_pinned_within_a_frame(qapp: QApplication) -> None:
    """Each mouse move of a drag of "Panel: how solid" with the preview
    pinned and in view, as at rest: within a frame."""
    page = look_page(qapp)
    values = iter(range(10, 100))
    slider = page.look.background

    def step() -> None:
        slider.setValue(next(values))

    resting = sampled(qapp, [step] * 8)
    page.ensureWidgetVisible(slider)
    qapp.processEvents()
    assert slot_of(page).pinned
    within(budgets.FRAME, lambda: sampled(qapp, [step] * 8))
    pinned = sampled(qapp, [step] * 8)
    _timed("drag at rest", resting.describe())
    _timed("drag pinned", pinned.describe())
