"""Small widgets today's dialogs share: a dialog whose wrapped text always
fits, a label, segmented choices and a button that opens one of our web
pages in the browser. From the proof of concept's
`ui/widgets.py`. (The new interface's own controls are `ui_next.controls`.)"""

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from polyglotic_desktop.dialog_widgets import TextDialog, keep_on_screen, page_button

__all__ = ["TextDialog", "keep_on_screen", "page_button"]


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    found = QLabel(text)
    if name:
        found.setObjectName(name)
    found.setWordWrap(wrap)
    return found


class Segmented(QWidget):
    """A row of choices, one at a time - for a handful that should all
    stay in view rather than in a dropdown. Each choice is a Tab stop."""

    changed = Signal(object)

    def __init__(
        self, options: Sequence[tuple[object, str]], value: object = None
    ) -> None:
        super().__init__()
        self._values = [v for v, _ in options]
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.setObjectName("Segmented")
        self.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground
        )  # the window's stylesheet
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.buttons: list[QPushButton] = []
        for i, (_, text) in enumerate(options):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, index=i: self._clicked(index))
            self.buttons.append(button)
            row.addWidget(button)
        self.set_value(value)

    def _clicked(self, index: int) -> None:
        self.set_value(self._values[index])  # a click on the chosen one keeps it
        self.changed.emit(self._values[index])

    def button_for(self, value: object) -> QPushButton | None:
        if value in self._values:
            return self.buttons[self._values.index(value)]
        return None

    def set_value(self, value: object) -> None:
        if value not in self._values:
            return
        chosen = self._values.index(value)
        for index, button in enumerate(self.buttons):
            button.setChecked(index == chosen)

    def value(self) -> object:
        for index, button in enumerate(self.buttons):
            if button.isChecked():
                return self._values[index]
        return None

    def choose(self, value: object) -> None:
        """Picks `value` as a click would."""
        self.set_value(value)
        self.changed.emit(value)
