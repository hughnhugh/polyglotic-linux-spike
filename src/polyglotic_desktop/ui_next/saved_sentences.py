"""Words' Saved sentences (polyglotic-hq 459; the user, 2026-11-14:
"filtering for a given save word or plain text search, matching on both
original / translation texts ... search from how they learnt it").

A card in each language's section of Words, after Saved words:
- **the search** - "Search saved sentences": a sentence with
  most of the query's words (each Chinese character a word) in what was
  said or its translation, best first (`Vocabulary.find_sentences`);
- **the filters** - a category (shared with saved words), and a saved
  word: only the sentences it's in;
- **the sentences**, newest first with no search: each what was said, its
  translation, and a line with its category, who said it and when; Move
  to… (a category) and Remove. `SHOWN` at first, then Show more.

Read when the card is first shown, not at the start (`Vocabulary`'s
sentences are read when first wanted). Holds caption text: never log it.
"""

from collections.abc import Callable, Sequence
from datetime import datetime
from html import escape

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from polyglotic_desktop.core.learning.saved_words import CategoryId
from polyglotic_desktop.core.learning.sentences import SavedSentence, SentenceId
from polyglotic_desktop.core.learning.vocabulary import Vocabulary
from polyglotic_desktop.core.listening.caption_model import Words
from polyglotic_desktop.core.listening.display import RowKind
from polyglotic_desktop.core.listening.read_aloud import Stretch
from polyglotic_desktop.core.shared import EntryId
from polyglotic_desktop.perf import spans
from polyglotic_desktop.ui_next import style
from polyglotic_desktop.ui_next.controls import Card, Combo, Flow, label
from polyglotic_desktop.ui_next.selection_reading import SAID_NOW, SelectionReading
from polyglotic_desktop.ui_next.views.sentences import SideAloud
from polyglotic_desktop.ui_next.word_speech import WordSpeech

SHOWN = 20
"""Sentences listed at first, and how many more Show more adds."""
SEARCH_AFTER_MS = 150
"""The search runs this long after the last key (as Your words')."""


def _tr(text: str) -> str:
    return QApplication.translate("SavedSentences", text)


def _trn(text: str, n: int) -> str:
    return QApplication.translate("SavedSentences", text, None, n)


def found_said(found: int, total: int, searching: bool) -> str:
    """The line under the filters: how many sentences, or how many match."""
    if searching:
        return _trn("{found} of %Ln saved sentence(s)", total).format(found=found)
    return _trn("%Ln saved sentence(s)", total)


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
        column.setContentsMargins(0, 4, 0, 4)
        column.setSpacing(2)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.original = label(sentence.original, wrap=True)
        self.original.setObjectName("words.sentence_original")
        line.addWidget(self.original, 1)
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
        for button in (self.play, self.move_to, self.remove):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            line.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(line)
        if sentence.translation:
            self.translation = label(sentence.translation, "Dim", wrap=True)
            self.translation.setObjectName("words.sentence_translation")
            column.addWidget(self.translation)
        about_line = QHBoxLayout()
        about = " · ".join(p for p in (category, *sentence.speakers, when) if p)
        self.about = label(about, "Faint", wrap=True)
        self.about.setObjectName("words.sentence_about")
        self.about.setStyleSheet(f"QLabel {{ border-left: 3px solid {colour}; padding-left: 6px; }}")  # fmt: skip
        about_line.addWidget(self.about, 1)
        column.addLayout(about_line)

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


class _Filter(Combo):
    """A filter's box, as wide as its widest choice draws. Qt sizes a box
    to its contents by each choice's ink (`QFontMetrics.boundingRect`) but
    draws it by its advance, wider in Korean's Malgun Gothic: "모든 저장한
    단어" ran 2 px past the box's text room (polyglotic-hq 472)."""

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        metrics = self.fontMetrics()
        texts = [self.itemText(i) for i in range(self.count())]
        if not texts:
            return hint
        drawn = max(metrics.horizontalAdvance(t) for t in texts)
        ink = max(metrics.boundingRect(t).width() for t in texts)
        return QSize(hint.width() + max(0, drawn - ink), hint.height())


class SavedSentences(Card):
    """The Saved sentences card of one language's Words. `vocabulary` gives
    that language's vocabulary."""

    def __init__(
        self,
        vocabulary: Callable[[], Vocabulary],
        speech: WordSpeech | None = None,
        language: str = "",
    ) -> None:
        super().__init__(
            _tr("Saved sentences"),
            _tr(
                "Text you selected and saved from captions, with its translation. "
                "Search either language."
            ),
        )
        self.setObjectName("words.sentences")
        self.vocabulary = vocabulary
        self.speech = speech
        self.reading: SelectionReading | None = None
        self.language = language
        if speech is not None:
            speech.changed.connect(self._speech_changed)
        self.shown = SHOWN
        filters = Flow()
        self.search = QLineEdit()
        self.search.setObjectName("words.sentence_search")
        self.search.setPlaceholderText(_tr("Search saved sentences"))
        self.search.setAccessibleName(_tr("Search saved sentences"))
        self.search.setClearButtonEnabled(True)
        clear = self.search.findChild(QToolButton)
        if clear is not None:
            clear.setAccessibleName(_tr("Clear search"))
            clear.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._searching = QTimer(self, singleShot=True, interval=SEARCH_AFTER_MS)
        self._searching.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _: self._searching.start())
        self.category = _Filter()
        self.category.setSizeAdjustPolicy(Combo.SizeAdjustPolicy.AdjustToContents)
        self.category.setObjectName("words.sentence_category")
        self.category.setAccessibleName(_tr("Filter by category"))
        self.category.currentIndexChanged.connect(lambda _: self.refresh())
        self.sort = _Filter()
        self.sort.setObjectName("words.sentence_sort")
        self.sort.setAccessibleName(_tr("Newest first"))
        self.sort.addItem(_tr("Newest first"), "newest")
        self.sort.addItem(_tr("Oldest first"), "oldest")
        self.sort.currentIndexChanged.connect(lambda _: self.refresh())
        self.word = _Filter()
        self.word.setSizeAdjustPolicy(Combo.SizeAdjustPolicy.AdjustToContents)
        self.word.setObjectName("words.sentence_word")
        self.word.setAccessibleName(_tr("Filter by saved word"))
        self.word.currentIndexChanged.connect(lambda _: self.refresh())
        filters.add_widget(self.search, 1)
        filters.addWidget(self.category)
        filters.addWidget(self.word)
        filters.addWidget(self.sort)
        self.add(filters)
        self.said = label("", "Dim", wrap=True)
        self.said.setObjectName("words.sentences_said")
        self.add(self.said)
        self.rows = QWidget()
        self.rows.setObjectName("words.sentence_rows")
        self.list = QVBoxLayout(self.rows)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(6)
        self.add(self.rows)
        self.more = QPushButton(_tr("Show more"))
        self.more.setObjectName("words.sentences_more")
        self.more.setProperty("kind", "ghost")
        self.more.clicked.connect(self._show_more)
        line = QHBoxLayout()
        line.addWidget(self.more)
        line.addStretch(1)
        self.add(line)
        self.empty = label(
            _tr(
                "No saved sentences yet. Select several words in the caption "
                "window, then choose a category."
            ),
            "Dim",
            wrap=True,
        )
        self.empty.setObjectName("words.sentences_empty")
        self.add(self.empty)
        self.menu: QMenu | None = None

    def use_speech(self, speech: WordSpeech) -> None:
        """Use the app-wide speaker for rows made now and on later refreshes."""
        if self.speech is speech:
            return
        if self.speech is not None:
            self.speech.changed.disconnect(self._speech_changed)
        self.speech = speech
        speech.changed.connect(self._speech_changed)
        for row in self._rows():
            row.speech = speech

    def use_say_it(self, reading: SelectionReading) -> None:
        """Read saved sentences through the app-wide Say it path."""
        if self.reading is reading:
            return
        if self.reading is not None:
            self.reading.changed.disconnect(self._reading_changed)
            self.reading.lit.disconnect(self._said_now)
        self.reading = reading
        reading.changed.connect(self._reading_changed)
        reading.lit.connect(self._said_now)

    def stop_own(self) -> None:
        """Stop Say it only if it reads one of these rows."""
        if self.reading is None:
            return
        for row in self._rows():
            self.reading.stop_for(row)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if self.reading is not None:
                self.reading.stop()
            if self.speech is not None:
                self.speech.stop()
            event.accept()
            return
        super().keyPressEvent(event)

    # -- the filters -------------------------------------------------------------

    def _fill_filters(self, vocabulary: Vocabulary) -> None:
        """The categories and saved words to filter by, the choices kept."""
        for combo, first, choices in (
            (
                self.category,
                _tr("All categories"),
                [(c.name, c.id) for c in vocabulary.categories],
            ),
            (
                self.word,
                _tr("All saved words"),
                sorted((w.headword, w.entry_id) for w in vocabulary.saved_words),
            ),
        ):
            chosen = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(first, None)
            for text, value in choices:
                combo.addItem(text, value)
            at = combo.findData(chosen) if chosen is not None else 0
            combo.setCurrentIndex(max(at, 0))
            combo.blockSignals(False)

    # -- the list ----------------------------------------------------------------

    def refresh(self) -> None:
        """The sentences the search and filters find, `shown` of them."""
        with spans.span("words.sentences"):
            vocabulary = self.vocabulary()
            self._fill_filters(vocabulary)
            query = self.search.text()
            category: CategoryId | None = self.category.currentData()
            word: EntryId | None = self.word.currentData()
            found = vocabulary.find_sentences(query, category, word)
            if self.sort.currentData() == "oldest":
                found = list(reversed(found))
            total = len(vocabulary.sentences)
            searching = bool(query.strip()) or category is not None or word is not None
            self._list([f.sentence for f in found[: self.shown]], vocabulary)
            self.said.setText(found_said(len(found), total, searching))
            self.said.setVisible(total > 0)
            self.more.setVisible(len(found) > self.shown)
            self.empty.setVisible(total == 0)
            for each in (
                self.search,
                self.category,
                self.word,
                self.sort,
            ):
                each.setVisible(total > 0)

    def _list(self, sentences: Sequence[SavedSentence], vocabulary: Vocabulary) -> None:
        if self.reading is not None:
            for old in self._rows():
                self.reading.stop_for(old)
        while self.list.count():
            item = self.list.takeAt(0)
            gone = item.widget() if item is not None else None
            if gone is not None:  # gone from sight now, deleted soon after
                gone.hide()
                gone.deleteLater()
        for sentence in sentences:
            category = vocabulary.category(sentence.category_id)
            row = SentenceRow(
                sentence,
                category.name if category else "",
                category.color if category else style.current()["BORDER"],
                _when(sentence.saved_at),
                self.rows,
                self.speech,
                self.language,
            )
            row.play.clicked.connect(lambda _=False, r=row: self._play(r))
            row.move_to.clicked.connect(
                lambda _=False, r=row: self._move_menu(r.sentence_id, r)
            )
            row.remove.clicked.connect(lambda _=False, r=row: self._remove(r))
            self.list.addWidget(row)
            row.show()

    def _play(self, row: SentenceRow) -> None:
        if self.reading is not None:
            if self.speech is not None:
                self.speech.stop()
            self.reading.toggle(row, row.side)

    def _speech_changed(self) -> None:
        self._reading_changed()

    def _rows(self) -> list[SentenceRow]:
        """The list's sentence rows, in order."""
        rows: list[SentenceRow] = []
        for at in range(self.list.count()):
            item = self.list.itemAt(at)
            row = item.widget() if item is not None else None
            if isinstance(row, SentenceRow):
                rows.append(row)
        return rows

    def _reading_changed(self) -> None:
        for row in self._rows():
            playing = self.reading is not None and self.reading.reads(row, row.side)
            row.play.setText(_tr("Stop") if playing else _tr("Play"))
            row.play.setAccessibleName(
                _tr("Stop saved sentence")
                if playing
                else _tr("Play saved sentence aloud")
            )

    def _said_now(self, owner: object, words: dict[int, list[Words]]) -> None:
        if isinstance(owner, SentenceRow):
            owner.light(words)

    def _remove(self, row: SentenceRow) -> None:
        """Remove without moving the sentence that was directly below it.

        Rebuilding the rows changes the page's height.  Moving the page by the
        removed row's height after that layout pass keeps both the viewport and
        the item under the pointer in place, including in a 1,000-row list.
        """
        if self.reading is not None:
            self.reading.stop_for(row)
        page = self.parentWidget()
        while page is not None and not hasattr(page, "verticalScrollBar"):
            page = page.parentWidget()
        bar = page.verticalScrollBar() if page is not None else None
        before = bar.value() if bar is not None else 0
        self.list.removeWidget(row)
        row.hide()
        self.vocabulary().unsave_sentence(row.sentence_id)
        row.deleteLater()
        if bar is not None:
            # Restore after the replacement rows have their final geometry.
            QTimer.singleShot(0, lambda: bar.setValue(before))

    def _show_more(self) -> None:
        self.shown += SHOWN
        self.refresh()

    def _move_menu(self, sentence_id: SentenceId, row: SentenceRow) -> None:
        vocabulary = self.vocabulary()
        menu = QMenu(self)
        for category in vocabulary.categories:

            def move(_: bool = False, chosen: CategoryId = category.id) -> None:
                vocabulary.move_sentence(sentence_id, chosen)

            menu.addAction(category.name, move)
        self.menu = menu
        menu.popup(row.move_to.mapToGlobal(row.move_to.rect().bottomLeft()))


def _when(at: datetime) -> str:
    """When it was saved in local time, in the tester-requested fixed form."""
    return at.astimezone().strftime("%Y-%m-%d %H:%M")
