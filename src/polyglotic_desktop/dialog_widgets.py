"""Small controls shared by dialogs on both sides of the interface migration.

These controls live outside both interface generations so migrated dialogs and
their remaining compatibility callers use one implementation without creating a
cross-generation dependency.
"""

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

BASE_TEXT_PX = 13
"""The interface's base text at a text-size factor of 1.0, in px.

The new interface's stylesheet (``ui_next.style.stylesheet``, ``px(13)``)
styles these dialogs, but this generation-neutral module cannot import it.
"""
BACK = 2
WINDOW_FRAME = 40
"""Room for the title bar and borders when fitting inside the work area."""
MIN_SCROLL = 120
"""The least scrollable explanation left visible on the shortest screen."""


def keep_on_screen(window: QWidget) -> None:
    """Move a visible window as little as keeps its frame on the work area."""
    screen = window.screen()
    if screen is None or not window.isVisible():
        return
    area = screen.availableGeometry()
    frame = window.frameGeometry()
    left = max(area.left(), min(frame.left(), area.right() + 1 - frame.width()))
    top = max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height()))
    if (left, top) != (frame.left(), frame.top()):
        window.move(left, top)


class TextDialog(QDialog):
    """A dialog of wrapped paragraphs that is never shorter than they need.

    Qt sizes a dialog from its widgets' size hints, and a word-wrapped label's
    hint guesses a width. A long paragraph in a dialog with a fixed minimum
    width can consequently be cut off at the bottom: the Consent explanation
    once showed four of its nine lines (project 135, 2026-11-07). Once the
    dialog has its width, its layout knows the height the text really needs, so
    this class grows the dialog to that height. It also stays at least as wide
    as its widgets require (polyglotic-hq 213).

    The whole frame remains on the screen's work area, above the taskbar. Qt
    places a dialog for its first size; after wrapped text makes it taller, it
    can extend below that area (polyglotic-hq 203). The dialog is moved up, not
    shrunk. A screen too short for a dialog is a fit-test failure, while a long
    dialog such as Consent scrolls only its designated body.

    ``set_least_width`` scales its nominal width with the interface text size,
    because keeping 520 px fixed made Consent scroll at Normal text size on a
    1920 x 1080 screen (decision 0244; polyglotic-hq 524). The scaled width is
    still bounded by the screen work area.
    """

    _least_width = 0

    def set_least_width(self, width: int) -> None:
        """Set a scaled lower width, capped at 90% of the screen work area."""
        self._least_width = width
        self._keep_least_width()

    def at_text_size(self, width: int) -> int:
        """Scale a width at factor 1.0 for this dialog's styled text size."""
        font = self.font()
        size = font.pixelSize() if font.pixelSize() > 0 else font.pointSizeF() / 0.75
        return round(width * max(1.0, size / BASE_TEXT_PX))

    def _keep_least_width(self) -> None:
        if not self._least_width:
            return
        width = self.at_text_size(self._least_width)
        screen = self.screen()
        if screen is not None:
            width = min(width, screen.availableGeometry().width() * 9 // 10)
        # Never go below what the contents need (`_fit_height`, or Consent's
        # agreement checkbox). The work-area cap governs only our preferred
        # text-fit width, not Qt's minimum for an actual control.
        self.setMinimumWidth(max(self.minimumWidth(), width))

    def showEvent(self, event: QShowEvent) -> None:
        # Styling has supplied the final font now; placement follows after Qt
        # has reacted to the scaled width.
        self._keep_least_width()
        super().showEvent(event)
        QTimer.singleShot(0, self, self.keep_on_screen)

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest and self.isVisible():
            # Refit after text changes. Without this, a multiline status update
            # can keep the height of its previous text (polyglotic-hq 269).
            self._fit_height()
        return handled

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_height()

    def _fit_height(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        widest = layout.totalMinimumSize().width()
        if widest > self.minimumWidth():
            # Qt treats a dialog minimum width as its layout's minimum. Raising
            # it here keeps controls such as the level scheme's longest name
            # intact instead of accepting Qt's initial two-thirds-screen width.
            narrower = self.width() < widest
            self.setMinimumWidth(widest)
            if narrower:
                # A resize follows; calculate height then, at the new width.
                return
        needed = layout.totalHeightForWidth(self.width())
        if needed > self.height():
            self.setMinimumHeight(needed)
        if self.isVisible():
            self.keep_on_screen()

    def keep_on_screen(self) -> None:
        """Move this dialog only as far as needed to remain on the work area."""
        keep_on_screen(self)


def page_button(text: str, url: str, name: str) -> QPushButton:
    """Make a non-default button which opens one of the app's web pages.

    Papers open in the browser rather than being duplicated in the app, so the
    app and site cannot present different text (polyglotic-hq 185). The button
    must never become Enter's default action: Consent once opened with focus on
    a page link, making Enter open the browser instead of continuing
    (polyglotic-hq 203). Space and a click still activate the link.
    """
    button = QPushButton(text)
    button.setObjectName(name)
    button.setProperty("url", url)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(QApplication.translate("Pages", "Opens in your browser"))
    button.setAutoDefault(False)
    button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
    return button


def add_step(layout: QVBoxLayout, number: int) -> QLabel:
    """Add the quiet, screen-reader-visible position in the three-step run."""
    step = QLabel(
        QCoreApplication.translate("FirstRun", "Step {number} of 3").format(
            number=number
        )
    )
    step.setObjectName("first_run.step")
    step.setProperty("role", "Faint")
    layout.addWidget(step)
    return step


def add_back(dialog: QDialog, buttons: QDialogButtonBox) -> QPushButton:
    """Add the first-run Back button without making it the keyboard default."""
    back = buttons.addButton(
        QCoreApplication.translate("FirstRun", "Back"),
        QDialogButtonBox.ButtonRole.ResetRole,
    )
    back.setObjectName("first_run.back")
    back.setAutoDefault(False)
    back.setDefault(False)
    back.clicked.connect(lambda: dialog.done(BACK))
    back.hide()
    return back


def asked(dialog: QDialog, back: QPushButton, with_back: bool) -> int:
    """Show a first-run dialog with Back available when appropriate."""
    back.setVisible(with_back)
    if dialog.focusWidget() is back:
        back.clearFocus()
    return dialog.exec()
