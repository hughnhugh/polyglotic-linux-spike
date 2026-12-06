"""A kept session's transcript and its learner-written details."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import (
    QDateTime,
    QLocale,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
    QTime,
    QTimeZone,
    Signal,
)
from PySide6.QtGui import QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from polyglotic_desktop.core.learning.saved_words import SavedWord
from polyglotic_desktop.core.learning.sentences import SavedSentence
from polyglotic_desktop.ports.history import SessionHeader, SessionIndex, SessionLine
from polyglotic_desktop.ui_next.line_actions import edited_mark


def _tr(text: str) -> str:
    return QApplication.translate("SessionPage", text)


class _SavedLineDelegate(QStyledItemDelegate):
    """Paint a saved-line dot at the transcript's fixed right edge."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        super().paint(painter, option, index)
        if not index.data(Qt.ItemDataRole.UserRole + 1):
            return
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(option.palette.text())
        painter.drawEllipse(
            option.rect.right() - 12, option.rect.center().y() - 3, 6, 6
        )
        painter.restore()


class SessionPage(QWidget):
    """A kept transcript.

    The archive remains the authority for the heard text.  Corrections are
    rendered from ``line_edits`` and the editor only writes that side table.
    ``sentence_edit_wanted`` is the seam used by Learning to update the saved
    copy; keeping it a signal avoids making this page depend on Learning.
    """

    sentence_save_wanted = Signal(str, int, str, str)
    sentence_edit_wanted = Signal(str, int, str, str)
    back_wanted = Signal()

    def __init__(
        self,
        archive: SessionIndex,
        header: SessionHeader,
        *,
        at_line: int | None = None,
        saved_lines: Callable[[str], Sequence[int]] | None = None,
        saved_sentences: Sequence[SavedSentence] = (),
        new_words: Sequence[SavedWord] = (),
        now: datetime | Callable[[], datetime] | None = None,
        zone: QTimeZone | None = None,
    ) -> None:
        super().__init__()
        self.archive, self.header = archive, header
        self._clock = now or (lambda: datetime.now(UTC))
        self._zone = zone or QTimeZone.systemTimeZone()
        self._offsets: dict[int, int] = {}
        self._saved_lines = saved_lines
        layout = QVBoxLayout(self)
        navigation = QHBoxLayout()
        self.back = QPushButton(QApplication.translate("TranscriptWindow", "Back"))
        self.back.clicked.connect(self.back_wanted)
        navigation.addWidget(self.back)
        navigation.addStretch()
        layout.addLayout(navigation)
        self.title = QLineEdit(header.title)
        self.title.setAccessibleName(_tr("Session name"))
        self.title.editingFinished.connect(
            lambda: archive.update_session(header.id, title=self.title.text())
        )
        layout.addWidget(self.title)
        self.status = QLabel(self._session_status(header))
        layout.addWidget(self.status)
        self.find_box = QLineEdit()
        self.find_box.setAccessibleName(_tr("Find in transcript"))
        self.find_box.setPlaceholderText(_tr("Find in transcript"))
        self.find_box.hide()
        self.count = QLabel()
        self.count.hide()
        layout.addWidget(self.find_box)
        layout.addWidget(self.count)
        self.transcript = QListWidget()
        self.transcript.setAccessibleName(_tr("Transcript"))
        self.transcript.setUniformItemSizes(True)
        self.transcript.setItemDelegate(_SavedLineDelegate(self.transcript))
        layout.addWidget(self.transcript, 3)
        self._lines = (
            archive.open_at(header.id, 0, limit=100_000) if header.keep else []
        )
        self._lines_by_number = {row.number: row for row in self._lines}
        self._indexes_by_number = {
            row.number: index for index, row in enumerate(self._lines)
        }
        self._marks = archive.marks(header.id)
        numbers = (
            saved_lines(header.id)
            if saved_lines is not None
            else tuple(mark.line for mark in self._marks)
        )
        self._marked_lines = tuple(dict.fromkeys(numbers))
        marked_set = set(self._marked_lines)
        self._showing_heard: set[int] = set()
        if header.keep:
            # Let Qt allocate the bulk list in C++; constructing and inserting
            # 4,000 Python item wrappers one at a time misses the first-paint
            # budget even though QListWidget itself remains virtualised.
            self.transcript.addItems(self._line_texts())
            for index, row in enumerate(self._lines):
                item = self.transcript.item(index)
                fixed = row.edited_original or row.edited or ""
                item.setData(
                    Qt.ItemDataRole.UserRole, (row.original, fixed, row.number)
                )
                if row.number in marked_set:
                    item.setData(Qt.ItemDataRole.UserRole + 1, True)
                if fixed:
                    item.setToolTip(
                        _tr("Line as heard: {line}").format(line=row.original)
                    )
        line_actions = QHBoxLayout()
        self.show_as_heard = QPushButton(_tr("Show as heard"))
        self.show_as_heard.setEnabled(False)
        self.edit_line = QPushButton(_tr("Edit"))
        self.edit_line.setEnabled(False)
        line_actions.addWidget(self.show_as_heard)
        line_actions.addWidget(self.edit_line)
        line_actions.addStretch()
        layout.addLayout(line_actions)
        self.transcript.currentRowChanged.connect(self._selected)
        self.show_as_heard.clicked.connect(self._toggle_heard)
        self.edit_line.clicked.connect(self._open_editor)
        self.saved = QListWidget()
        self.saved.setAccessibleName(_tr("Saved from this session"))
        # The saved list is one card per mark only when Learning gave none.
        self._saved_from_marks = not saved_sentences
        if saved_sentences:
            self.saved.addItems(
                [
                    self._two_line(sentence.original, sentence.translation)
                    for sentence in saved_sentences
                ]
            )
        else:
            for mark in self._marks:
                suffix = (
                    f" · {edited_mark()}"
                    if self._line(mark.line).edited_original is not None
                    else ""
                )
                if mark.kind == "sentence":
                    line = self._line(mark.line)
                    text = self._two_line(
                        line.edited_original or line.edited or line.original,
                        line.edited_translation or line.translation,
                    )
                else:
                    word = next(
                        (
                            item
                            for item in new_words
                            if str(item.entry_id) == mark.saved_id
                        ),
                        None,
                    )
                    text = self._two_line(
                        word.headword if word is not None else mark.saved_id,
                        word.meaning if word is not None else "",
                    )
                self.saved.addItem(text + suffix)
        layout.addWidget(QLabel(_tr("Saved from this session")))
        layout.addWidget(self.saved)
        self.new_words = QListWidget()
        self.new_words.setAccessibleName(_tr("New words from this session"))
        self.new_words.addItems([word.headword for word in new_words])
        layout.addWidget(QLabel(_tr("New words from this session")))
        layout.addWidget(self.new_words)
        # Do not reserve a transcript-sized blank panel.  A populated panel is
        # secondary and may receive at most one share against transcript's 3.
        self.new_words.setVisible(bool(new_words))
        self.new_words.setMaximumHeight(max(1, self.height() // 3))
        self.editor = QWidget()
        editor_layout = QVBoxLayout(self.editor)
        self.editor_original = QLineEdit()
        self.editor_original.setAccessibleName(_tr("Fixed line"))
        self.editor_translation = QLineEdit()
        self.editor_translation.setAccessibleName(_tr("Fixed translation"))
        self.as_heard = QLabel()
        self.fix_transcript = QCheckBox(_tr("Also fix it in the transcript"))
        self.fix_transcript.setChecked(True)
        self.save_edit = QPushButton(_tr("Save edit"))
        for widget in (
            self.editor_original,
            self.editor_translation,
            self.as_heard,
            self.fix_transcript,
            self.save_edit,
        ):
            editor_layout.addWidget(widget)
        self.editor.hide()
        self.save_edit.clicked.connect(self._save_edit)
        layout.addWidget(self.editor)
        self.notes = QPlainTextEdit(header.notes)
        self.notes.setAccessibleName(_tr("Session note"))
        self.notes.setPlaceholderText(_tr("Add a note"))
        self.notes.textChanged.connect(
            lambda: archive.update_session(header.id, notes=self.notes.toPlainText())
        )
        layout.addWidget(self.notes)
        self.key_words = QLineEdit(header.key_words)
        self.key_words.setAccessibleName(_tr("Key words"))
        self.key_words.setPlaceholderText(_tr("Key words"))
        self.key_words.editingFinished.connect(
            lambda: archive.update_session(header.id, key_words=self.key_words.text())
        )
        layout.addWidget(self.key_words)
        suggestion = next(
            (
                word.strip('.,!?;:()[]"')
                for word in (
                    self.transcript.item(0).data(Qt.ItemDataRole.UserRole)[0].split()
                    if self.transcript.count()
                    else []
                )
                if word.strip('.,!?;:()[]"')
            ),
            "",
        )
        suggested = QHBoxLayout()
        self.suggested_key_word = QLabel(suggestion)
        self.keep_suggested = QPushButton(_tr("Keep key word"))
        self.keep_suggested.clicked.connect(self._keep_suggested)
        suggested.addWidget(self.suggested_key_word)
        suggested.addWidget(self.keep_suggested)
        layout.addLayout(suggested)
        # Only once the row is in the page: a parentless widget made visible
        # is shown as a window of its own and takes the focus (2040).
        self.keep_suggested.setVisible(bool(suggestion))
        self.find_box.textChanged.connect(self._find)
        QShortcut(QKeySequence.StandardKey.Find, self, self._show_find)
        self.find_box.returnPressed.connect(self._find_next)
        QShortcut(QKeySequence("E"), self, self._open_editor)
        QShortcut(QKeySequence("["), self, lambda: self.step_saved(-1))
        QShortcut(QKeySequence("]"), self, lambda: self.step_saved(1))
        QShortcut(QKeySequence.StandardKey.Back, self, self.back_wanted.emit)
        self._found: list[int] = []
        self._found_at = -1
        if at_line is not None:
            self.open_at_line(at_line)

    def open_at_line(self, number: int) -> bool:
        """Select and tint an archive line without changing its durable identity."""
        index = self._indexes_by_number.get(number, -1)
        if index < 0:
            return False
        item = self.transcript.item(index)
        item.setBackground(QColor("#fff1a8"))
        self.transcript.setCurrentRow(index)
        self.transcript.scrollToItem(item)
        return True

    def refresh_saved_marks(self) -> None:
        """Re-read saved lines after a save/unsave and repaint their edge marks."""
        numbers = (
            self._saved_lines(self.header.id)
            if self._saved_lines is not None
            else tuple(mark.line for mark in self._marks)
        )
        marked = tuple(dict.fromkeys(numbers))
        marked_set = set(marked)
        for number, index in self._indexes_by_number.items():
            item = self.transcript.item(index)
            was_marked = bool(item.data(Qt.ItemDataRole.UserRole + 1))
            is_marked = number in marked_set
            if was_marked == is_marked:
                continue
            item.setData(Qt.ItemDataRole.UserRole + 1, is_marked)
        self._marked_lines = marked

    def step_saved(self, direction: int) -> None:
        """Step to the previous/next saved line, wrapping at either end."""
        if not self._marked_lines:
            return
        current = self.transcript.currentItem()
        number = (
            current.data(Qt.ItemDataRole.UserRole)[2] if current is not None else None
        )
        try:
            at = self._marked_lines.index(number)
        except ValueError:
            at = -1 if direction > 0 else 0
        self.open_at_line(
            self._marked_lines[(at + direction) % len(self._marked_lines)]
        )

    def _line(self, number: int) -> SessionLine:
        return self._lines_by_number[number]

    def _paint_line(self, item: QListWidgetItem, number: int) -> None:
        row = self._line(number)
        fixed = row.edited_original or row.edited
        showing_heard = number in self._showing_heard
        text = row.original if showing_heard or not fixed else fixed
        item.setText(self._line_text(row, text, as_heard=showing_heard))
        # Both forms are kept on the item so Find never needs an archive query.
        item.setData(Qt.ItemDataRole.UserRole, (row.original, fixed or "", number))
        if fixed:
            item.setToolTip(_tr("Line as heard: {line}").format(line=row.original))

    def _line_text(
        self, row: SessionLine, text: str | None = None, *, as_heard: bool = False
    ) -> str:
        fixed = row.edited_original or row.edited
        shown = text if text is not None else fixed or row.original
        mark = f" · {edited_mark()}" if fixed else ""
        local = self._local_datetime(row.at)
        minute = (local.year, local.month, local.day, local.hour, local.minute)
        previous_minute: tuple[int, int, int, int, int] | None = None
        index = self._indexes_by_number.get(row.number, 0)
        if index > 0:
            previous = self._local_datetime(self._lines[index - 1].at)
            previous_minute = (
                previous.year,
                previous.month,
                previous.day,
                previous.hour,
                previous.minute,
            )
        clock = QLocale().toString(
            QTime(local.hour, local.minute), QLocale.FormatType.ShortFormat
        )
        time = clock if minute != previous_minute else ""
        translation = (
            row.translation if as_heard else row.edited_translation or row.translation
        )
        prefix = f"{time}    " if time else " " * (len(clock) + 4)
        return f"{prefix}{shown}{mark}\n        {translation}"

    def _line_texts(self) -> list[str]:
        """Format the initial transcript once, formatting a clock only per minute."""
        result: list[str] = []
        previous_minute: tuple[int, int, int, int, int] | None = None
        locale = QLocale()
        for row in self._lines:
            at = self._local_datetime(row.at)
            minute = (at.year, at.month, at.day, at.hour, at.minute)
            clock = locale.toString(
                QTime(at.hour, at.minute),
                QLocale.FormatType.ShortFormat,
            )
            time = clock if minute != previous_minute else ""
            fixed = row.edited_original or row.edited
            shown = fixed or row.original
            mark = f" · {edited_mark()}" if fixed else ""
            translation = row.edited_translation or row.translation
            prefix = f"{time}    " if time else " " * (len(clock) + 4)
            result.append(f"{prefix}{shown}{mark}\n        {translation}")
            previous_minute = minute
        return result

    @staticmethod
    def _two_line(original: str, translation: str) -> str:
        return f"{original}\n{translation}" if translation else original

    def _session_status(self, header: SessionHeader) -> str:
        if not header.keep:
            return _tr("This session wasn't kept")
        started = self._on_clock(header.started_at)
        locale = QLocale()
        return " ".join(
            (
                locale.toString(
                    started.date(),
                    QLocale.FormatType.LongFormat,
                ),
                locale.toString(
                    started.time(),
                    QLocale.FormatType.ShortFormat,
                ),
            )
        )

    def _on_clock(self, at: str) -> QDateTime:
        moment = datetime.fromisoformat(at).astimezone(UTC)
        return QDateTime.fromSecsSinceEpoch(int(moment.timestamp()), self._zone)

    def _local_datetime(self, at: str) -> datetime:
        """Convert transcript instants using the offset at that exact minute."""
        moment = datetime.fromisoformat(at).astimezone(UTC)
        minute = int(moment.timestamp()) // 60
        offset = self._offsets.get(minute)
        if offset is None:
            utc = QDateTime.fromSecsSinceEpoch(int(moment.timestamp()), QTimeZone.utc())
            offset = self._zone.offsetFromUtc(utc)
            self._offsets[minute] = offset
        return moment.replace(tzinfo=None) + timedelta(seconds=offset)

    def _selected(self, index: int) -> None:
        if index < 0:
            self.show_as_heard.setEnabled(False)
            self.edit_line.setEnabled(False)
            return
        number = self.transcript.item(index).data(Qt.ItemDataRole.UserRole)[2]
        fixed = self._line(number).edited_original or self._line(number).edited
        self.show_as_heard.setEnabled(bool(fixed))
        self.show_as_heard.setText(
            _tr("Show the fix")
            if number in self._showing_heard
            else _tr("Show as heard")
        )
        self.edit_line.setEnabled(True)

    def _toggle_heard(self) -> None:
        item = self.transcript.currentItem()
        if item is None:
            return
        number = item.data(Qt.ItemDataRole.UserRole)[2]
        if number in self._showing_heard:
            self._showing_heard.remove(number)
        else:
            self._showing_heard.add(number)
        self._paint_line(item, number)
        self._selected(self.transcript.currentRow())

    def _open_editor(self) -> None:
        item = self.transcript.currentItem()
        if item is None:
            return
        row = self._line(item.data(Qt.ItemDataRole.UserRole)[2])
        # Selecting Edit also saves the occurrence; Learning makes this
        # idempotent when it was already saved.
        self.sentence_save_wanted.emit(
            row.session_id, row.number, row.original, row.translation
        )
        self.editor_original.setText(row.edited_original or row.original)
        self.editor_translation.setText(row.edited_translation or row.translation)
        self.as_heard.setText(_tr("As heard: {line}").format(line=row.original))
        self.editor.setProperty("line_number", row.number)
        self.fix_transcript.setChecked(True)
        self.editor.show()
        self.editor_original.setFocus()

    def _save_edit(self) -> None:
        number = self.editor.property("line_number")
        if number is None:
            return
        row = self._line(int(number))
        original, translation = (
            self.editor_original.text(),
            self.editor_translation.text(),
        )
        self.sentence_edit_wanted.emit(
            row.session_id, row.number, original, translation
        )
        if self.fix_transcript.isChecked():
            self.archive.edit_line(
                row.session_id,
                row.number,
                original,
                translation,
                datetime.now(UTC).isoformat(),
            )
            replacement = type(row)(
                row.session_id,
                row.number,
                row.at,
                row.original,
                row.translation,
                row.edited,
                original,
                translation,
                datetime.now(UTC).isoformat(),
            )
            self._lines[self._lines.index(row)] = replacement
            self._lines_by_number[row.number] = replacement
            self._paint_line(self.transcript.currentItem(), row.number)
            self._mark_saved_cards(row.number, original, translation)
        else:
            self.transcript.currentItem().setText(
                self.transcript.currentItem().text() + _tr(" · edited copy")
            )
            self.transcript.currentItem().setToolTip(
                _tr("The saved copy was edited; the transcript stays as heard.")
            )
            for index, mark in enumerate(self._marks):
                if mark.line == row.number:
                    self.saved.item(index).setText(
                        self.saved.item(index).text() + _tr(" · edited copy")
                    )
        self.editor.hide()

    def _mark_saved_cards(self, number: int, original: str, translation: str) -> None:
        """Show a fix on the line's saved cards at once, as a reopen would."""
        if not self._saved_from_marks:
            return
        suffix = f" · {edited_mark()}"
        for index, mark in enumerate(self._marks):
            if mark.line != number:
                continue
            card = self.saved.item(index)
            if mark.kind == "sentence":
                card.setText(self._two_line(original, translation) + suffix)
            elif not card.text().endswith(suffix):
                card.setText(card.text() + suffix)

    def _keep_suggested(self) -> None:
        word = self.suggested_key_word.text()
        words = [x.strip() for x in self.key_words.text().split(",") if x.strip()]
        if word and word not in words:
            words.append(word)
            self.key_words.setText(", ".join(words))
            self.archive.update_session(self.header.id, key_words=self.key_words.text())
        self.keep_suggested.hide()

    def _show_find(self) -> None:
        self.find_box.show()
        self.count.show()
        self.find_box.setFocus()

    def _find(self, query: str) -> None:
        found = (
            [
                i
                for i in range(self.transcript.count())
                if any(
                    query.casefold() in text.casefold()
                    for text in self.transcript.item(i).data(Qt.ItemDataRole.UserRole)[
                        :2
                    ]
                )
            ]
            if query
            else []
        )
        self.count.setText(_tr("{count} lines").format(count=len(found)))
        if (
            found
            and bool(
                self._line(
                    self.transcript.item(found[0]).data(Qt.ItemDataRole.UserRole)[2]
                ).edited_original
                or self._line(
                    self.transcript.item(found[0]).data(Qt.ItemDataRole.UserRole)[2]
                ).edited
            )
            and query.casefold()
            in self.transcript.item(found[0])
            .data(Qt.ItemDataRole.UserRole)[0]
            .casefold()
        ):
            self.count.setText(
                _tr("{count} lines · in the line as heard").format(count=len(found))
            )
        self._found, self._found_at = found, 0 if found else -1
        if found:
            self.transcript.setCurrentRow(found[0])

    def _find_next(self) -> None:
        if self._found:
            self._found_at = (self._found_at + 1) % len(self._found)
            self.transcript.setCurrentRow(self._found[self._found_at])
