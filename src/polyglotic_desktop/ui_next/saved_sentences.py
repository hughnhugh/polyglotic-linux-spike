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
  translation, and a line with its category, who said it and when; the line
  actions with their keys, and Move to…. `SHOWN` at first, then Show more.

Read when the card is first shown, not at the start (`Vocabulary`'s
sentences are read when first wanted). Holds caption text: never log it.
"""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime

import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from polyglotic_desktop.core.learning.saved_words import CategoryId
from polyglotic_desktop.core.learning.sentences import SavedSentence, SentenceId
from polyglotic_desktop.core.learning.vocabulary import Vocabulary
from polyglotic_desktop.core.listening.caption_model import Words
from polyglotic_desktop.core.shared import EntryId
from polyglotic_desktop.core.shared.tunables import tunable
from polyglotic_desktop.perf import spans
from polyglotic_desktop.ports.history import SessionIndex, SessionLine
from polyglotic_desktop.ui_next import style
from polyglotic_desktop.ui_next.controls import Card, Combo, Flow, label
from polyglotic_desktop.ui_next.glyphs import icon
from polyglotic_desktop.ui_next.line_actions import (
    LINE_ACTION_ICON_PX,
    LineActionKey,
    LineSpeaker,
    by_key,
    listen_action,
)
from polyglotic_desktop.ui_next.line_actions import (
    actions as declared_line_actions,
)
from polyglotic_desktop.ui_next.list_keys import (
    UndoStack,
    apply_row_selection,
    copy_sentences_to_clipboard,
    focus_is_typing,
    handle_sentence_list_key,
    remove_sentence_rows_with_undo,
)
from polyglotic_desktop.ui_next.saved_sentence_row import SentenceRow, saved_when
from polyglotic_desktop.ui_next.saved_sentence_view import SavedSentenceView
from polyglotic_desktop.ui_next.selection_reading import SelectionReading
from polyglotic_desktop.ui_next.word_speech import WordSpeech

SHOWN = 20
"""Sentences listed at first, and how many more Show more adds."""
SEARCH_AFTER_MS = 150
"""The search runs this long after the last key (as Your words')."""
OPENED_LIT_SEC = tunable(
    "words.opened_sentence_lit",
    2.0,
    "seconds",
    (0.5, 10.0),
    source=(
        "1744: the sentence the Saved toast's Open in Polyglotic lands on is lit "
        "as long as the Change link's (CROSSWALK row 64, about 2 s): long "
        "enough to find on a full page, gone before it reads as a state"
    ),
)


def _tr(text: str) -> str:
    return QApplication.translate("SavedSentences", text)


def _trn(text: str, n: int) -> str:
    return QApplication.translate("SavedSentences", text, None, n)


def found_said(found: int, total: int, searching: bool) -> str:
    """The line under the filters: how many sentences, or how many match."""
    if searching:
        return _trn("{found} of %Ln saved sentence(s)", total).format(found=found)
    return _trn("%Ln saved sentence(s)", total)


class _Filter(Combo):
    """A filter's box, as wide as its widest choice draws. Qt sizes a box
    to its contents by each choice's ink (`QFontMetrics.boundingRect`) but
    draws it by its advance, wider in Korean's Malgun Gothic: "모든 저장한
    단어" ran 2 px past the box's text room (polyglotic-hq 472)."""

    def __init__(self) -> None:
        super().__init__()
        self.before_use: Callable[[], None] | None = None
        """Builds an expensive list of choices when the learner first opens
        the box or moves into it by keyboard, not when it is shown; armed
        again whenever those choices may have changed (polyglotic-hq 1067)."""

    def _build(self) -> None:
        before, self.before_use = self.before_use, None
        if before is not None:
            before()

    def showPopup(self) -> None:
        self._build()
        super().showPopup()

    def focusInEvent(self, event: QFocusEvent) -> None:
        self._build()  # arrow keys and type-ahead choose without the list
        super().focusInEvent(event)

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

    listen_wanted = Signal(str, str)
    """Listen on a sentence with its own recorded clip (its id, what was
    said): `main` plays the clip, the PC's voice if it's gone (1128)."""

    def __init__(
        self,
        vocabulary: Callable[[], Vocabulary],
        speech: WordSpeech | None = None,
        language: str = "",
    ) -> None:
        super().__init__(
            _tr("Saved sentences"),
            _tr("Save a caption to keep it here"),
        )
        self.setObjectName("words.sentences")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.vocabulary = vocabulary
        self.line_action_factory: Callable[..., object] = declared_line_actions
        self.speech = speech
        self.reading: SelectionReading | None = None
        self.language = language
        self.has_clip: Callable[[str], bool] = lambda _sentence_id: False
        self.clip_speaker: LineSpeaker | None = None
        """Whether a sentence has its own recorded clip (`main`, 1128)."""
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
            _tr("Save a caption to keep it here"),
            "Dim",
            wrap=True,
        )
        self.empty.setObjectName("words.sentences_empty")
        self.add(self.empty)
        self.menu: QMenu | None = None
        self._opened_word: EntryId | None = None
        self._row_list: list[SentenceRow] = []
        self._view = SavedSentenceView()
        self._selection = self._view.selection
        self._undo = UndoStack()
        self.on_before_restore: Callable[[], None] | None = None
        self.on_refreshed: Callable[[], None] | None = None

    def use_undo(self, stack: UndoStack) -> None:
        """Share the page's undo stack so Ctrl+Z reaches sentence and word removals."""
        self._undo = stack

    def selected_sentences(self) -> list[SavedSentence]:
        """Currently selected sentences in display order."""
        return self._view.selected(self._row_list)

    def reveal_after_layout(
        self, area: QScrollArea, row: SentenceRow, *, centre: bool = False
    ) -> None:
        """Reveal a current row after queued layouts, never a replaced surface;
        `centre`: in the middle of the view if it fits."""
        self._view.reveal_after_layout(area, row, centre=centre)

    def select_newest(self) -> SentenceRow | None:
        """Select the newest save, wherever the learner's sort puts it.

        Opening Saved sentences is an explicit destination, so filters that
        could hide the save are cleared.  The chosen sort is kept.
        """
        vocabulary = self.vocabulary()
        newest = vocabulary.sentences[0] if vocabulary.sentences else None
        if newest is None:
            self._set_pending_selection([], False)
            self.refresh()
            return None
        return self.select_sentence(newest.id)

    def select_sentence(self, saved: str) -> SentenceRow | None:
        """Select one save, as `select_newest` (the Saved toast's Open in
        Polyglotic, 1744): None if it isn't saved here."""
        sentence_id = SentenceId(saved)
        vocabulary = self.vocabulary()
        if vocabulary.sentence(sentence_id) is None:
            return None
        self._opened_word = None
        self.search.clear()
        self._searching.stop()
        for combo in (self.category, self.word):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        found = vocabulary.find_sentences()
        if self.sort.currentData() == "oldest":
            found.reverse()
        at = next(i for i, item in enumerate(found) if item.sentence.id == sentence_id)
        self.shown = max(self.shown, at + 1)
        self._set_pending_selection([sentence_id], True)
        self.refresh()
        return next(
            (row for row in self._row_list if row.sentence_id == sentence_id), None
        )

    def light(self, row: SentenceRow) -> None:
        """Light `row` as a hover does for `OPENED_LIT_SEC`, so the eye finds
        the sentence just opened (1744)."""

        def lit(on: bool) -> None:  # a stylesheet property, as `selected`
            if shiboken6.isValid(row):
                row.setProperty("lit", on)
                row.style().unpolish(row)
                row.style().polish(row)

        lit(True)
        QTimer.singleShot(round(OPENED_LIT_SEC.value * 1000), lambda: lit(False))

    def copy_selected(self) -> bool:
        """Copy selected sentences to the clipboard with a themed toast."""
        return copy_sentences_to_clipboard(self, self.selected_sentences())

    def open_word(self, entry_id: EntryId) -> None:
        """Show the saved sentences containing an opened word, newest first."""
        self._opened_word = entry_id
        self._fill_filters(self.vocabulary())
        # Opening a word is not the filter's lazy first use: its choice must
        # be present now so the closed box can name what was opened.
        self._fill_word_filter()
        at = self.word.findData(entry_id)
        self.word.blockSignals(True)
        self.word.setCurrentIndex(at)
        self.word.blockSignals(False)
        if self.title is not None:
            self.title.setText(
                _tr("Heard in: {word}").format(word=self.word.currentText())
            )
        self.refresh()

    def close_word(self) -> None:
        """Return from a word's Heard in list to all saved sentences."""
        self._opened_word = None
        self.word.setCurrentIndex(0)
        if self.title is not None:
            self.title.setText(_tr("Saved sentences"))
        self.refresh()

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

    history_lines: SessionIndex | None = None
    """History's lines, when History is on (`main`, 1888): the editor then
    fixes, and restores, a sentence's transcript line with it."""

    def use_history_lines(self, lines: SessionIndex | None) -> None:
        """Let the editor fix each sentence's kept transcript line too."""
        self.history_lines = lines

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

    @staticmethod
    def _set_row_selected(row: QWidget, on: bool) -> None:
        if isinstance(row, SentenceRow):
            row.set_selected(on)

    def _row_clicked(self, row: SentenceRow, shift: bool, ctrl: bool) -> None:
        self._view.cancel_queued_reveal()
        try:
            index = self._row_list.index(row)
        except ValueError:
            return
        changed = self._selection.click(
            index, len(self._row_list), shift=shift, ctrl=ctrl
        )
        apply_row_selection(
            self,
            self._row_list,
            self._selection,
            changed,
            self._set_row_selected,
            focus_current=False,
        )

    def _stop_speech(self) -> None:
        if self.reading is not None:
            self.reading.stop()
        if self.speech is not None:
            self.speech.stop()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        chosen = [i for i in self._selection.ordered() if i < len(self._row_list)]
        typed = QKeySequence(event.keyCombination())
        found = [a.key for a in declared_line_actions() if a.shortcut == typed]
        if found and chosen and not event.isAutoRepeat() and not focus_is_typing():
            at = self._selection.current
            one = self._row_list[at if at in chosen else chosen[0]]
            acts: dict[LineActionKey, Callable[[], None]] = {
                LineActionKey.SAVE: lambda: self._remove_rows(
                    [self._row_list[i] for i in chosen]
                ),
                LineActionKey.LISTEN: one.play.click,
                LineActionKey.EDIT: one.edit.click,
                LineActionKey.SHOW_IN_TRANSCRIPT: one.show_in_transcript.click,
            }  # Copy's Ctrl+C: `handle_sentence_list_key`, as for a list
            if found[0] in acts:
                acts[found[0]]()
                event.accept()
                return
        if handle_sentence_list_key(
            self,
            event,
            self._row_list,
            self._selection,
            self._undo,
            self._set_row_selected,
            on_stop_speech=self._stop_speech,
            on_copy=self.copy_selected,
            on_remove=lambda idxs: self._remove_rows(
                [self._row_list[i] for i in idxs], focus_next=True
            ),
            on_play=lambda i: self._play(self._row_list[i]),
        ):
            event.accept()
            return
        super().keyPressEvent(event)

    # -- the filters -------------------------------------------------------------

    def _fill_filters(self, vocabulary: Vocabulary) -> None:
        """The categories to filter by, keeping the current choice. The saved
        words, hundreds of them, are only made ready: a box showing "All
        saved words" until the learner opens it (`_fill_word_filter`), about
        8 ms of Words' first show at 30,000 words met (polyglotic-hq 1067).
        A chosen word no longer saved goes back to all of them, as before."""
        self._fill_filter(
            self.category,
            _tr("All categories"),
            [(c.name, c.id) for c in vocabulary.categories],
        )
        chosen = self.word.currentData()
        if self.word.count() == 0 or (
            chosen is not None and vocabulary.saved_word(chosen) is None
        ):
            self._fill_filter(self.word, _tr("All saved words"), [])
        self.word.before_use = self._fill_word_filter

    def _fill_word_filter(self) -> None:
        """The saved words to filter by, built when the box is first used
        after a change, keeping the current choice."""
        vocabulary = self.vocabulary()
        self._fill_filter(
            self.word,
            _tr("All saved words"),
            sorted((w.headword, w.entry_id) for w in vocabulary.saved_words),
        )

    @staticmethod
    def _fill_filter(
        combo: _Filter, first: str, choices: Sequence[tuple[str, object]]
    ) -> None:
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
            missing_open_word = (
                self._opened_word is not None
                and self.word.findData(self._opened_word) < 0
            )
            if missing_open_word:
                word = self._opened_word
            found = vocabulary.find_sentences(query, category, word)
            empty_open_word = self._opened_word is not None and not found
            if self.sort.currentData() == "oldest":
                found = list(reversed(found))
            total = len(vocabulary.sentences)
            searching = bool(query.strip()) or category is not None or word is not None
            self._list([f.sentence for f in found[: self.shown]], vocabulary)
            self.said.setText(found_said(len(found), total, searching))
            self.said.setVisible(total > 0)
            self.more.setVisible(len(found) > self.shown)
            self.empty.setText(
                _tr("No saved sentences with this word yet")
                if empty_open_word
                else _tr(
                    "No saved sentences yet. Select several words in the caption "
                    "window, then choose a category."
                )
            )
            self.empty.setVisible(total == 0 or empty_open_word)
            for each in (
                self.search,
                self.category,
                self.word,
                self.sort,
            ):
                each.setVisible(total > 0)
            if self.on_refreshed is not None:
                self.on_refreshed()

    def _list(self, sentences: Sequence[SavedSentence], vocabulary: Vocabulary) -> None:
        snap = self._view.snapshot(self._row_list)
        if self.reading is not None:
            for old in self._rows():
                self.reading.stop_for(old)
        focused = QApplication.focusWidget()
        if focused is not None and self.rows.isAncestorOf(focused):
            # Hiding a focused row hands focus to the next one, and the
            # page's scroll area scrolls to each in turn: Undo's refresh
            # walked the page away from where it was (1744). The card holds
            # focus while the rows are replaced; `snap` gives it back.
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        while self.list.count():
            item = self.list.takeAt(0)
            gone = item.widget() if item is not None else None
            if gone is not None:  # gone from sight now, deleted soon after
                gone.hide()
                gone.deleteLater()
        self._row_list = []
        selected_indices: list[int] = []
        current_index: int | None = None
        opener = self.transcript_opener  # Show in transcript: `main`'s, or none
        for index, sentence in enumerate(sentences):
            category = vocabulary.category(sentence.category_id)
            row = SentenceRow(
                sentence,
                category.name if category else "",
                category.color if category else style.current()["BORDER"],
                saved_when(sentence.saved_at),
                self.rows,
                self.speech,
                self.language,
                self.transcript_opener is not None,
            )
            row.on_click = self._row_clicked
            row.play.clicked.connect(lambda _=False, r=row: self._play(r))
            row.edit.clicked.connect(lambda _=False, r=row: self._edit(r))
            row.move_to.clicked.connect(
                lambda _=False, r=row: self._move_menu(r.sentence_id, r)
            )
            row.remove.clicked.connect(lambda _=False, r=row: self._remove(r))
            at, number = sentence.session_id, sentence.line_number
            if opener is not None and at is not None and number is not None:
                row.show_in_transcript.clicked.connect(
                    lambda _=False, o=opener, s=at, n=number: o(s, n)
                )
            self.list.addWidget(row)
            self._row_list.append(row)
            if sentence.id in snap.keep_ids:
                selected_indices.append(index)
            if sentence.id == snap.focus_id:
                current_index = index
            row.show()
        changed = self._selection.reset(
            len(self._row_list), selected_indices, current_index
        )
        apply_row_selection(
            self,
            self._row_list,
            self._selection,
            changed,
            self._set_row_selected,
            focus_current=snap.want_focus,
        )

    def _edit(self, row: SentenceRow) -> None:
        """The one editor for a saved sentence (1888, rows 32, 33 and 102):
        both sides, what was heard beneath, and - when History keeps its
        line - "Also fix it in the transcript", ticked each time. Save on
        Ctrl+Enter, Cancel on Esc; Back to as heard once it was edited."""
        sentence = row.sentence
        history = self.history_lines
        line = self._kept_line(sentence)
        dialog = QDialog(self)
        dialog.setObjectName("words.sentence_editor")
        dialog.setWindowTitle(by_key(declared_line_actions(), LineActionKey.EDIT).name)
        form = QFormLayout(dialog)
        original = QLineEdit(sentence.original)
        original.setObjectName("words.sentence_editor.original")
        translation = QLineEdit(sentence.translation)
        translation.setObjectName("words.sentence_editor.translation")
        form.addRow(_tr("Sentence"), original)
        form.addRow(_tr("Translation"), translation)
        said = _tr("As heard: {sentence}").format(sentence=sentence.heard_original)
        heard = label(said, "Faint", wrap=True)
        heard.setObjectName("words.sentence_editor.heard")
        form.addRow(heard)
        fix: QCheckBox | None = None
        if line is not None:
            fix = QCheckBox(_tr("Also fix it in the transcript"))
            fix.setObjectName("words.sentence_editor.fix_transcript")
            fix.setChecked(True)
            form.addRow(fix)
        restored = False
        if sentence.edited:
            back = QPushButton(_tr("Back to as heard"))
            back.setObjectName("words.sentence_editor.back")

            def back_to_as_heard() -> None:
                nonlocal restored
                self._back_to_as_heard(sentence, line)
                restored = True
                dialog.reject()

            back.clicked.connect(back_to_as_heard)
            form.addRow(back)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)  # and Esc, as every dialog
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(keys), dialog, dialog.accept)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            edited = self.vocabulary().edit_sentence(
                sentence.id, original.text(), translation.text()
            )
            ticked = fix is not None and fix.isChecked()
            if history is not None and line is not None and ticked:
                history.edit_line(  # beside the heard line, never over it
                    line.session_id,
                    line.number,
                    edited.original,
                    edited.translation,
                    datetime.now(UTC).isoformat(),
                )
        elif not restored:
            return
        self.refresh()

    def _kept_line(self, sentence: SavedSentence) -> SessionLine | None:
        """The sentence's transcript line, when History is on, still keeps
        it, and the sentence is that whole line as heard: a swept or deleted
        session has none to fix, and a sentence over several captions or a
        part of one can't be written into one line without changing what
        the others, or the rest of it, said."""
        history = self.history_lines
        session, number = sentence.session_id, sentence.line_number
        if history is None or session is None or number is None:
            return None
        try:
            found = history.open_at(session, number, limit=1)
        except RuntimeError:  # the store's integrity error: no such session
            return None
        if not found or found[0].number != number:
            return None
        line = found[0]
        whole = line.original.strip() == sentence.heard_original.strip()
        return line if whole else None

    def _back_to_as_heard(
        self, sentence: SavedSentence, line: SessionLine | None
    ) -> None:
        """Restore the sentence and its transcript line together (row 102)."""
        self.vocabulary().restore_as_heard(sentence.id)
        history = self.history_lines
        if history is not None and line is not None and line.edited_at is not None:
            history.restore_line(line.session_id, line.number)

    def _play(self, row: SentenceRow) -> None:
        """The one Listen: the sentence's own recorded clip if it has one,
        else Say it in the PC's voice (1124 and 1128)."""
        if self.has_clip(row.sentence_id):
            if self.reading is not None:
                self.reading.stop()
            if self.speech is not None:
                self.speech.stop()
            if self.clip_speaker is not None:
                self.clip_speaker.listen(
                    row.sentence.original, self.language, row.sentence_id
                )
            else:
                self.listen_wanted.emit(row.sentence_id, row.sentence.original)
            return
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
            playing = (
                self.reading is not None and self.reading.reads(row, row.side)
            ) or (
                self.clip_speaker is not None
                and self.clip_speaker.playing(
                    row.sentence.original, self.language, row.sentence_id
                )
            )
            listen = listen_action(playing)
            if row.play.accessibleName() != listen.name:
                colour = row.play.palette().color(row.play.foregroundRole()).name()
                row.play.setIcon(icon(listen.icon, colour, LINE_ACTION_ICON_PX.value))
                row.play.setToolTip(listen.tooltip)
                row.play.setAccessibleName(listen.name)

    transcript_opener: Callable[[str, int], bool] | None = None

    def use_transcript_opener(self, opener: Callable[[str, int], bool] | None) -> None:
        """Show in transcript opens a kept session (id) at a line (1887)."""
        changed, self.transcript_opener = opener is not self.transcript_opener, opener
        if changed and self._row_list:
            self.refresh()

    def _said_now(self, owner: object, words: dict[int, list[Words]]) -> None:
        if isinstance(owner, SentenceRow):
            owner.light(words)

    def _set_pending_selection(self, ids: list[SentenceId], focus: bool) -> None:
        self._view.request(ids, focus)

    def _remove(self, row: SentenceRow) -> None:
        """Remove without moving the sentence that was directly below it."""
        self._remove_rows([row], focus_next=False)

    def _remove_rows(
        self, target_rows: Sequence[SentenceRow], *, focus_next: bool = True
    ) -> None:
        """Remove one or more sentence rows as a single undoable step while
        keeping viewport scroll in place."""
        remove_sentence_rows_with_undo(
            self,
            self.list,
            self._row_list,
            self._selection,
            self._undo,
            self.vocabulary(),
            target_rows,
            lambda r: r.sentence,
            self._set_row_selected,
            lambda r: self.reading.stop_for(r) if self.reading is not None else None,
            lambda n: _trn("%Ln sentence(s) removed — Undo", n),
            self._set_pending_selection,
            lambda: self._view.pending_ids is not None,
            self.refresh,
            focus_next=focus_next,
            before_restore=self.on_before_restore,
        )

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
