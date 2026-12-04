"""The lightweight native companion panel for one caption window."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap, QShowEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from polyglotic_desktop.core.shared.tunables import tunable
from polyglotic_desktop.ui_next import style
from polyglotic_desktop.ui_next.controls import Flow
from polyglotic_desktop.ui_next.glyphs import icon
from polyglotic_desktop.ui_next.line_actions import (
    LINE_ACTION_ICON_PX,
    LineActionKey,
    by_key,
    tool_button,
)
from polyglotic_desktop.ui_next.line_actions import (
    actions as declared_line_actions,
)

PANEL_WIDTH_PX = tunable(
    "caption_side_panel_width",
    380,
    "px",
    (280, 520),
    source="1190: room for panel controls and saved rows without a horizontal scroll",
)


def _source_icon(color: str) -> QIcon:
    """A source's hue as a mark, leaving its name in accessible theme text."""
    mark = QPixmap(10, 10)
    mark.fill(QColor(color))
    return QIcon(mark)


def panel_geometry(
    caption: QRect, available: QRect, wayland: bool = False
) -> tuple[QRect, QRect, str]:
    """Return the grown window and child rectangles without moving captions."""
    width = PANEL_WIDTH_PX.value
    if caption.right() + width <= available.right():
        return (
            caption.adjusted(0, 0, width, 0),
            QRect(caption.width(), 0, width, caption.height()),
            "right",
        )
    if wayland:
        return (
            caption.adjusted(0, 0, 0, caption.height()),
            QRect(0, caption.height(), width, caption.height()),
            "below",
        )
    if caption.left() - width >= available.left():
        return (
            caption.adjusted(-width, 0, 0, 0),
            QRect(0, 0, width, caption.height()),
            "left",
        )

    # Neither side has all the room. Prefer the roomier side, then move the
    # combined rectangle just enough to keep the drawer on this screen.
    side = (
        "right"
        if available.right() - caption.right() >= caption.left() - available.left()
        else "left"
    )
    grown = (
        caption.adjusted(0, 0, width, 0)
        if side == "right"
        else caption.adjusted(-width, 0, 0, 0)
    )
    if side == "right" and grown.right() > available.right():
        grown.moveRight(available.right())
    elif side == "left" and grown.left() < available.left():
        grown.moveLeft(available.left())
    panel = (
        QRect(caption.width(), 0, width, caption.height())
        if side == "right"
        else QRect(0, 0, width, caption.height())
    )
    return grown, panel, side


@dataclass(frozen=True, slots=True)
class SavedPanelLine:
    """One saved occurrence; presentation remains owned by ``line_actions``."""

    key: int
    text: str
    source: str = ""
    source_color: str = ""


@dataclass(frozen=True, slots=True)
class TranscriptPanelLine:
    """One chronological transcript occurrence and its source."""

    key: int
    text: str
    source: str
    source_color: str = ""


class SavedLineRow(QWidget):
    """Compact saved line with the four actions that apply in this surface."""

    KEYS = (
        LineActionKey.LISTEN,
        LineActionKey.COPY,
        LineActionKey.SHOW_IN_TRANSCRIPT,
        LineActionKey.SAVE,
    )

    def __init__(
        self,
        line: SavedPanelLine,
        invoke: Callable[[LineActionKey, int], None],
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        row = QVBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 4)
        words = QVBoxLayout()
        if line.source:
            source_row = QHBoxLayout()
            source_row.setContentsMargins(0, 0, 0, 0)
            if line.source_color:
                mark = QLabel(self)
                mark.setPixmap(_source_icon(line.source_color).pixmap(8, 8))
                mark.setAccessibleName(line.source)
                source_row.addWidget(mark)
            source = QLabel(line.source, self)
            source.setObjectName("side_panel.saved.source")
            source_row.addWidget(source)
            source_row.addStretch(1)
            words.addLayout(source_row)
        label = QLabel(line.text, self)
        label.setWordWrap(True)
        words.addWidget(label)
        row.addLayout(words)
        actions = QHBoxLayout()
        actions.addStretch(1)
        declared = declared_line_actions(saved=True)
        self.buttons: dict[LineActionKey, QToolButton] = {}
        for key in self.KEYS:
            action = next(item for item in declared if item.key is key)

            def click(_checked: bool = False, action_key: LineActionKey = key) -> None:
                invoke(action_key, line.key)

            button = tool_button(
                action,
                self,
                click,
                object_prefix="side_panel.action",
            )
            self.buttons[key] = button
            # Use the panel's normal text ink, rather than the platform's
            # pre-stylesheet palette, so every glyph clears 3:1 on its surface.
            button.setProperty("iconColour", style.current()["TEXT"])
            button.setIcon(
                icon(action.icon, style.current()["TEXT"], LINE_ACTION_ICON_PX.value)
            )
            actions.addWidget(button)
        row.addLayout(actions)


def _tr(text: str) -> str:
    return QCoreApplication.translate("SidePanel", text)


class SidePanel(QWidget):
    """Saved and Transcript, attached outside its caption rectangle."""

    open_saved_wanted = Signal()
    pop_out_wanted = Signal()
    close_wanted = Signal()

    def __init__(
        self,
        parent: QWidget,
        invoke_line_action: Callable[[LineActionKey, int], None] | None = None,
    ) -> None:
        super().__init__(parent)
        # Match mouse-opened settings surfaces: if this child receives a native
        # handle on Windows, Qt maps this to WS_EX_NOACTIVATE.
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("caption_window.side_panel")
        theme = style.current()
        self.setStyleSheet(
            f"""
#caption_window\\.side_panel {{ background: {theme["BG"]}; color: {theme["TEXT"]}; }}
#caption_window\\.side_panel QWidget {{ color: {theme["TEXT"]}; font-size: 13px; }}
#caption_window\\.side_panel QPushButton, #caption_window\\.side_panel QToolButton {{
  background: {theme["SURFACE_2"]}; border: none; border-radius: 6px; padding: 3px 6px;
}}
#caption_window\\.side_panel QPushButton:hover, #caption_window\\.side_panel QToolButton:hover {{ background: {theme["SURFACE_3"]}; }}
#caption_window\\.side_panel QPushButton:checked {{ border: 1px solid {theme["ACCENT"]}; }}
#caption_window\\.side_panel QTabWidget::pane {{ border: none; }}
#caption_window\\.side_panel QTabWidget, #caption_window\\.side_panel QTabBar {{ background: {theme["BG"]}; }}
#caption_window\\.side_panel QTabBar::tab {{ color: {theme["TEXT"]}; padding: 5px 10px; }}
#caption_window\\.side_panel QTabBar::tab:selected {{ border-bottom: 2px solid {theme["ACCENT"]}; }}
#caption_window\\.side_panel QLineEdit {{ background: {theme["SURFACE_2"]}; border: 1px solid {theme["BORDER"]}; border-radius: 6px; padding: 4px 7px; }}
#caption_window\\.side_panel QLineEdit {{ placeholder-text-color: {theme["TEXT_DIM"]}; }}
#caption_window\\.side_panel QListWidget {{ background: {theme["SURFACE_2"]}; border: 1px solid {theme["BORDER"]}; border-radius: 6px; }}
#caption_window\\.side_panel QListWidget::item {{ padding: 3px 5px; }}
#caption_window\\.side_panel QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
#caption_window\\.side_panel QScrollBar::handle:vertical {{ background: {theme["SURFACE_3"]}; border-radius: 3px; min-height: 30px; }}
#caption_window\\.side_panel QScrollBar::handle:vertical:hover {{ background: {theme["TEXT_FAINT"]}; }}
#caption_window\\.side_panel QScrollBar::add-line, #caption_window\\.side_panel QScrollBar::sub-line,
#caption_window\\.side_panel QScrollBar::add-page, #caption_window\\.side_panel QScrollBar::sub-page {{ background: none; height: 0; }}
"""
        )
        self._invoke_line_action = invoke_line_action or (lambda _action, _key: None)
        self.setFixedWidth(PANEL_WIDTH_PX.value)
        outer = QVBoxLayout(self)
        header = QHBoxLayout()
        header.addWidget(QLabel(_tr("This session"), self))
        header.addStretch(1)
        self.close_button = QToolButton(self)
        self.close_button.setText("×")
        self.close_button.setAccessibleName(_tr("Close panel"))
        self.close_button.clicked.connect(self.close_wanted)
        header.addWidget(self.close_button)
        outer.addLayout(header)
        destinations = QHBoxLayout()
        self.open_saved = QPushButton(_tr("Open in Polyglotic"), self)
        self.open_saved.setProperty("kind", "small")
        self.open_saved.clicked.connect(self.open_saved_wanted)
        destinations.addWidget(self.open_saved)
        self.pop_out = QPushButton(_tr("Pop out"), self)
        self.pop_out.setProperty("kind", "small")
        self.pop_out.clicked.connect(self.pop_out_wanted)
        destinations.addWidget(self.pop_out)
        destinations.addStretch(1)
        outer.addLayout(destinations)
        self.filters = QWidget(self)
        self.filters.setObjectName("side_panel.filters")
        # A row that wraps (354): All and each source's name fit the panel's
        # fixed width in every language - Polish's needed 380 px of 362, and
        # the lab's minimum-size check failed - on as many lines as they need.
        self.filter_row = Flow(self.filters, spacing=6, line_spacing=6)
        outer.addWidget(self.filters)
        self._source = ""
        self._sources: tuple[tuple[str, str], ...] = ()
        self._saved_rows: Sequence[str | SavedPanelLine] = ()
        self._transcript_rows: Sequence[str | TranscriptPanelLine] = ()
        self._save_key = by_key(
            declared_line_actions(), LineActionKey.SAVE
        ).shortcut.toString()
        self.tabs = QTabWidget(self)
        self.tabs.tabBar().setDrawBase(False)
        self.saved = QListWidget(self.tabs)
        self.saved.setAccessibleName(_tr("Saved"))
        self.saved.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._transcript_page = QWidget(self.tabs)
        transcript_layout = QVBoxLayout(self._transcript_page)
        self.find_field = QLineEdit(self._transcript_page)
        self.find_field.setPlaceholderText(_tr("Find in transcript"))
        self.find_field.setAccessibleName(_tr("Find in transcript"))
        transcript_layout.addWidget(self.find_field)
        self.transcript = QListWidget(self._transcript_page)
        self.transcript.setAccessibleName(_tr("Transcript"))
        self.transcript.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._transcript_following = True
        transcript_layout.addWidget(self.transcript)
        self.tabs.addTab(self.saved, _tr("Saved"))
        self.tabs.addTab(self._transcript_page, _tr("Transcript"))
        self.tabs.currentChanged.connect(self._scroll_to_latest_if_visible)
        outer.addWidget(self.tabs)
        self.hide()

    def set_sources(self, sources: Sequence[tuple[str, str]]) -> None:
        """Offer All and one named, coloured source when there is a choice."""
        value = tuple(sources)
        if value == self._sources:
            return
        self._sources = value
        if self._source and self._source not in {name for name, _ in value}:
            self._source = ""
        while self.filter_row.count():
            item = self.filter_row.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.filters.setVisible(len(value) >= 2)
        if len(value) < 2:
            return
        for name, color in (("", ""), *value):
            button = QPushButton(name if name else _tr("All"), self.filters)
            button.setObjectName(
                "side_panel.filter.all" if not name else "side_panel.filter.source"
            )
            button.setCheckable(True)
            button.setChecked(name == self._source)
            if color:
                button.setIcon(_source_icon(color))
            button.clicked.connect(lambda _=False, source=name: self._filter(source))
            self.filter_row.add_widget(button, stretch=1)  # fills its line

    def _filter(self, source: str) -> None:
        self._source = source
        sources = self._sources
        # Force the same source model to rebuild its checked buttons.
        self._sources = ()
        self.set_sources(sources)
        self._show_saved()
        self._show_transcript()

    def toggle_saved(self) -> None:
        if self.isVisible() and self.tabs.currentIndex() == 0:
            self.hide()
            return
        self.tabs.setCurrentIndex(0)
        self.show()
        self.raise_()

    def set_saved(
        self, rows: Sequence[str | SavedPanelLine], save_key: str | None = None
    ) -> None:
        self._saved_rows = rows
        if save_key is not None:
            self._save_key = save_key
        self._show_saved()

    def _show_saved(self) -> None:
        rows = self._saved_rows
        self.saved.clear()
        if rows:
            shown = [
                value
                for value in rows
                if not self._source
                or (isinstance(value, SavedPanelLine) and value.source == self._source)
            ]
            for ordinal, value in enumerate(shown):
                line = (
                    value
                    if isinstance(value, SavedPanelLine)
                    else SavedPanelLine(ordinal, value)
                )
                item = QListWidgetItem(self.saved)
                widget = SavedLineRow(line, self._invoke_line_action, self.saved)
                hint = widget.sizeHint()
                item.setSizeHint(QSize(hint.width(), hint.height() + 6))
                self.saved.addItem(item)
                self.saved.setItemWidget(item, widget)
        else:
            key = f" ({self._save_key})" if self._save_key else ""
            self.saved.addItem(_tr("Save a caption to keep it here") + key)

    def set_transcript(self, rows: Sequence[str | TranscriptPanelLine]) -> None:
        self._transcript_rows = rows
        self._show_transcript()

    def _show_transcript(self) -> None:
        bar = self.transcript.verticalScrollBar()
        if bar.maximum() > 0:
            self._transcript_following = bar.value() >= bar.maximum()
        rows = self._transcript_rows
        selected = [
            row
            for row in rows
            if not self._source
            or (isinstance(row, TranscriptPanelLine) and row.source == self._source)
        ]
        display: list[str] = []
        previous = ""
        for row in selected:
            if isinstance(row, str):
                display.append(row)
                continue
            heading = f"{row.source}\n" if row.source != previous else ""
            display.append(heading + row.text)
            previous = row.source
        # A live caption normally extends the session by one line.  Preserve
        # the existing items in that case: clearing and rebuilding hundreds
        # of native list items made the caption arrival pay for all history.
        common = min(self.transcript.count(), len(display))
        first_changed = next(
            (
                index
                for index in range(common)
                if self.transcript.item(index).text() != display[index]
            ),
            common,
        )
        while self.transcript.count() > first_changed:
            self.transcript.takeItem(self.transcript.count() - 1)
        rows_added = first_changed < len(display)
        if rows_added:
            self.transcript.addItems(display[first_changed:])
        if rows_added:
            self._scroll_to_latest_if_visible()

    def _scroll_to_latest_if_visible(self, _index: int = -1) -> None:
        if (
            self._transcript_following
            and self.isVisible()
            and self.tabs.currentWidget() is self._transcript_page
        ):
            self.transcript.scrollToBottom()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._scroll_to_latest_if_visible()
