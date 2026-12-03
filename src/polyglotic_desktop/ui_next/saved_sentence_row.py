"""A rendered, selectable row in the Saved sentences list."""

from collections.abc import Callable
from datetime import datetime
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from polyglotic_desktop.core.learning.sentences import SavedSentence
from polyglotic_desktop.core.listening.caption_model import Words
from polyglotic_desktop.core.listening.display import RowKind
from polyglotic_desktop.core.listening.read_aloud import Stretch
from polyglotic_desktop.ui_next.controls import label
from polyglotic_desktop.ui_next.line_actions import (
    LineActionKey,
    by_key,
    edited_mark,
    tool_button,
)
from polyglotic_desktop.ui_next.line_actions import actions as declared_line_actions
from polyglotic_desktop.ui_next.list_keys import (
    attach_row_clicks,
    copy_sentences_to_clipboard,
    set_widget_selected,
)
from polyglotic_desktop.ui_next.selection_reading import SAID_NOW
from polyglotic_desktop.ui_next.views.sentences import SideAloud
from polyglotic_desktop.ui_next.word_speech import WordSpeech


def _tr(text: str) -> str:
    return QApplication.translate("SavedSentences", text)


def saved_when(at: datetime) -> str:
    """When it was saved in local time, in the tester-requested fixed form."""
    return at.astimezone().strftime("%Y-%m-%d %H:%M")


class SentenceRow(QWidget):
    """One sentence: what was said, its translation, and its category, who
    said it and when - with Move to… and Remove."""

    def __init__(
        self,
        sentence: SavedSentence,
        category: str,
        colour: str,
        when: str,
        parent: QWidget,
        speech: WordSpeech | None = None,
        language: str = "",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("words.sentence")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._selected = False
        self.setProperty("selected", False)
        self.on_click: Callable[[SentenceRow, bool, bool], None] | None = None
        self.sentence = sentence
        self.sentence_id = sentence.id
        self.speech = speech
        self.language = language
        self.side = SideAloud(
            RowKind.ORIGINAL,
            language,
            (Stretch(sentence.original, 0),),
            ((0, Words(RowKind.ORIGINAL, 0, 0, len(sentence.original))),),
        )
        column = QVBoxLayout(self)
        # Let the selection wash use the old padding, rather than nesting it
        # inside a second margin: words and actions still meet the card edges.
        column.setContentsMargins(0, 5, 0, 5)
        column.setSpacing(2)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.original = label(sentence.original, wrap=True)
        self.original.setObjectName("words.sentence_original")
        line.addWidget(self.original, 1)
        self.edited = label(edited_mark(), "Faint")
        self.edited.setObjectName("words.sentence_edited")
        self.edited.setVisible(sentence.edited)
        line.addWidget(self.edited, 0, Qt.AlignmentFlag.AlignTop)
        self.play = QPushButton(_tr("Play"))
        self.play.setObjectName("words.sentence_play")
        self.play.setProperty("kind", "ghost")
        self.play.setAccessibleName(_tr("Play saved sentence aloud"))
        self.move_to = QPushButton(_tr("Move to…"))
        self.move_to.setObjectName("words.sentence_move")
        self.move_to.setProperty("kind", "ghost")
        self.remove = QPushButton(_tr("Remove"))
        self.remove.setObjectName("words.sentence_remove")
        self.remove.setProperty("kind", "ghost")
        self.edit = QPushButton()
        self.edit.setObjectName("words.sentence_edit")
        self.edit.setProperty("kind", "ghost")
        for button in (self.play, self.edit, self.move_to, self.remove):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            line.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        declared = declared_line_actions(
            saved=True,
            has_line=sentence.session_id is not None
            and sentence.line_number is not None,
            from_current_session=False,
        )
        self.play.setText(by_key(declared, LineActionKey.LISTEN).name)
        self.play.setToolTip(by_key(declared, LineActionKey.LISTEN).tooltip)
        self.edit.setText(by_key(declared, LineActionKey.EDIT).name)
        self.edit.setToolTip(by_key(declared, LineActionKey.EDIT).tooltip)
        self.remove.setText(by_key(declared, LineActionKey.SAVE).name)
        self.remove.setToolTip(by_key(declared, LineActionKey.SAVE).tooltip)
        self.copy = tool_button(
            by_key(declared, LineActionKey.COPY),
            self,
            self._copy_sentence,
            object_prefix="words.sentence",
        )
        self.show_in_transcript = tool_button(
            by_key(declared, LineActionKey.SHOW_IN_TRANSCRIPT),
            self,
            lambda: None,
            object_prefix="words.sentence",
        )
        for tool in (self.copy, self.show_in_transcript):
            line.addWidget(tool, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(line)
        self.translation: QLabel | None = None
        if sentence.translation:
            self.translation = label(sentence.translation, "Dim", wrap=True)
            self.translation.setObjectName("words.sentence_translation")
            column.addWidget(self.translation)
        self.heard = label(
            _tr("As heard: {sentence}").format(sentence=sentence.heard_original),
            "Faint",
            wrap=True,
        )
        self.heard.setObjectName("words.sentence_heard")
        self.heard.setVisible(sentence.edited)
        column.addWidget(self.heard)
        about_line = QHBoxLayout()
        about = " · ".join(p for p in (category, *sentence.speakers, when) if p)
        self.about = label(about, "Faint", wrap=True)
        self.about.setObjectName("words.sentence_about")
        self.about.setStyleSheet(f"QLabel {{ border-left: 3px solid {colour}; padding-left: 6px; }}")  # fmt: skip
        about_line.addWidget(self.about, 1)
        column.addLayout(about_line)
        self._click_filter = attach_row_clicks(
            self,
            (self.original, self.edited, self.translation, self.heard, self.about),
            lambda shift, ctrl: (
                self.on_click(self, shift, ctrl) if self.on_click is not None else None
            ),
        )

    @property
    def selected(self) -> bool:
        return self._selected

    def set_selected(self, on: bool) -> None:
        self._selected = on
        set_widget_selected(self, on)

    def _copy_sentence(self) -> None:
        copy_sentences_to_clipboard(self, (self.sentence,))

    def light(self, words: dict[int, list[Words]]) -> None:
        """Light the characters Say it reports as being spoken now."""
        spans = sorted(
            (word.start, word.end)
            for places in words.values()
            for word in places
            if word.side is RowKind.ORIGINAL
        )
        if not spans:
            self.original.setText(self.sentence.original)
            return
        start, end = min(a for a, _ in spans), max(b for _, b in spans)
        text = self.sentence.original
        colour = SAID_NOW.name()
        self.original.setText(
            escape(text[:start])
            + f'<span style="background-color:{colour}">{escape(text[start:end])}</span>'
            + escape(text[end:])
        )
