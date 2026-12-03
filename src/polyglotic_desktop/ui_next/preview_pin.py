"""Look's live preview, pinned at the top of Settings while the learner
scrolls Look's settings under it - the Look card's, then Fonts' and
Reset's, which change it too (polyglotic-hq 1110; the founder, 2026-11-29:
"Can we make the subtitle preview box sticky at the top ... so we can see
changes as we scroll down and adjust other parameters").

One preview, never a copy: `PreviewSlot` keeps the preview's room in the
Look card, and the preview stands on a `PreviewBand` over that room - a
child of its container (the Look tab's section on Settings, `contain`;
else its card), so a screen reader meets it once, at Look's top, and the
container clips it as a block clips CSS's sticky. Once the preview's foot would
scroll under the page's pinned line (its sections, and the card's name
under them: 470), the band holds the preview there, compact - its newest
caption alone, at most `PINNED_SHARE` of the view's height - with the
page's colour behind it and a thin edge under it, while the settings
scroll under it; the container's end pushes it up and away, and scrolling
back sets it in its room again. A view too short to keep a row of
controls under it (`ROOM_FOR_CONTROLS`) doesn't pin it.

The page places it as it scrolls (`SettingsPage._place_pinned`) and keeps
the control focus or a find goes to clear of it (`clear_line`). Nothing
runs while nothing moves: no timer, no polling.
"""

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QColor, QMoveEvent, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QWidget

from polyglotic_desktop.core.shared.tunables import tunable
from polyglotic_desktop.ui_next import style
from polyglotic_desktop.ui_next.caption_preview import CaptionPreview

PINNED_SHARE = tunable(
    "settings.look_preview.pinned_share",
    0.3,
    "share of the page's view height",
    (0.15, 0.5),
    source=(
        "polyglotic-hq 1110: the pinned preview takes at most this much of "
        "the view, so on a 1366 x 768 laptop at 150 % about two thirds stay "
        "for the settings it shows"
    ),
)
CLEAR_GAP = tunable(
    "settings.clear_of_pinned",
    12,
    "px at 100 % text size",
    (0, 48),
    source=(
        "polyglotic-hq 1110: kept between what's pinned and a control Tab or "
        "a find scrolls to, about a card's own 10-14 px spacing"
    ),
)
ROOM_FOR_CONTROLS = tunable(
    "settings.look_preview.room_for_controls",
    120,
    "px at 100 % text size",
    (48, 480),
    source=(
        "polyglotic-hq 1110: one of Look's rows - its title, its line and its "
        "slider - under the pinned preview; a shorter view doesn't pin it"
    ),
)
EDGE = 1  # constant: a hairline, as the app's borders
"""The pinned band's edge under the preview, px: a hairline, as the
app's borders (`style`'s 1px solid BORDER)."""


class PreviewBand(QWidget):
    """What the preview stands on: over its room at rest, drawing nothing;
    pinned, the page's colour behind the compact preview, the full width of
    its container, so nothing scrolling under shows through its corners,
    and a thin edge under it."""

    def __init__(self, preview: CaptionPreview, container: QWidget) -> None:
        super().__init__(container)
        self.setObjectName("look.preview_band")
        self.preview = preview
        preview.setParent(self)
        self.pinned = False

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self.pinned:
            return
        theme = style.current()
        painter = QPainter(self)
        foot = self.height() - EDGE
        painter.fillRect(
            QRect(0, 0, self.width(), foot), QColor(style.page_colour(theme))
        )
        painter.fillRect(QRect(0, foot, self.width(), EDGE), QColor(theme["BORDER"]))
        painter.end()


class PreviewSlot(QWidget):
    """The preview's room in its card, as tall as the preview: the preview
    stands there at rest; pinned (`place`), the room stays, so nothing under
    it moves. It draws nothing and has no name: the preview is the one a
    screen reader meets."""

    def __init__(self, preview: CaptionPreview, card: QWidget) -> None:
        super().__init__()
        self.setObjectName("look.preview_slot")
        self.preview = preview
        self.container = card
        """What the pinned preview stays within, and its band's parent:
        its card, until `contain`."""
        self.band = PreviewBand(preview, card)
        self.setSizePolicy(preview.sizePolicy())
        self.pinned = False
        """The preview is on its band at the view's pinned line, or pushed
        up by its container's end - not in its room."""
        self._placed: tuple[QWidget, int] | None = None
        """`place`'s last view and line."""
        # after the preview's own (it subscribed first): its captions laid out
        stop = preview.view.subscribe(self._follow_look)
        self.destroyed.connect(lambda *_: stop())

    def contain(self, container: QWidget) -> None:
        """Pinned, it stays within `container` - one holding its card (the
        Look tab's section) - its band a child of it, at Look's top in its
        order."""
        self._rest()
        self.container = container
        self.band.setParent(container)
        self._order()
        self.band.show()
        self._rest()

    def sizeHint(self) -> QSize:
        return self.preview.sizeHint()

    def minimumSizeHint(self) -> QSize:
        return self.preview.minimumSizeHint()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        if not self.pinned:
            self._rest()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.pinned:  # its width followed; where it is, the next `place`
            self._stand(self.band.y(), self.preview.height())
        else:
            self._rest()

    def pinned_height(self, view: int) -> int:
        """The compact preview's height in a view `view` px tall: its newest
        caption's, at most `PINNED_SHARE` of the view and never over its
        room."""
        natural = self.preview.compact_height(self.width())
        share = int(PINNED_SHARE.value * view)
        return max(1, min(natural, share, self.height()))

    def place(self, viewport: QWidget, line: int) -> None:
        """Pinned at `line` (the view's pinned line: `viewport`'s y under
        whatever else is pinned) while its foot is scrolled under where the
        compact preview would end, pushed up by its container's end; else
        in its room - and in its room where the view can't keep a row of
        controls under it."""
        self._placed = (viewport, line)
        if not self.isVisible():
            self._rest()
            return
        top = self.mapTo(viewport, QPoint(0, 0)).y()
        box_top = top - self._in_container().y()
        end = box_top + self.container.height()
        tall = self.pinned_height(viewport.height())
        under = viewport.height() - line - tall - EDGE
        if (
            top + self.height() >= line + tall
            or end <= line
            or under < style.px(ROOM_FOR_CONTROLS.value)
        ):
            self._rest()
            return
        at = min(line, end - tall - EDGE)
        if not self.pinned:
            self.pinned = self.band.pinned = True
            self.preview.set_compact(True)
            self.band.raise_()  # over the settings scrolling under it
        self._stand(at - box_top, tall)

    def _follow_look(self) -> None:
        """The look changed: pinned, placed again - its newest caption's
        height may have (its font, what it shows)."""
        if self.pinned and self._placed is not None:
            self.place(*self._placed)

    def clear_line(self, viewport: QWidget) -> int | None:
        """The y in `viewport` under the pinned band, with `CLEAR_GAP`; None
        at rest."""
        if not self.pinned or not self.band.isVisible():
            return None
        foot = self.band.mapTo(viewport, QPoint(0, self.band.height())).y()
        return foot + style.px(CLEAR_GAP.value)

    def _in_container(self) -> QPoint:
        """Its top left in its container's coordinates."""
        return self.mapTo(self.container, QPoint(0, 0))

    def _stand(self, y: int, tall: int) -> None:
        x = self._in_container().x()
        self.band.setGeometry(0, y, self.container.width(), tall + EDGE)
        self.preview.setGeometry(x, 0, self.width(), tall)

    def _rest(self) -> None:
        """In its room, at its full size: as it was before it could pin."""
        if self.pinned:
            self.pinned = self.band.pinned = False
            self.preview.set_compact(False)
            self._order()
        if not self.container.isAncestorOf(self):
            return  # not in its card yet
        at = self._in_container()
        self.band.setGeometry(0, at.y(), self.container.width(), self.height())
        self.preview.setGeometry(at.x(), 0, self.width(), self.height())

    def _order(self) -> None:
        """The band just before its container's child holding the room (the
        room itself, or Look's card), as a screen reader reads them: met at
        Look's top."""
        holding: QWidget | None = self
        while holding is not None and holding.parentWidget() is not self.container:
            holding = holding.parentWidget()
        if holding is not None:
            self.band.stackUnder(holding)
