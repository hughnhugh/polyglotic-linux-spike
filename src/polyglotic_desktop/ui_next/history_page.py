"""The kept-session index shown from Learning > History."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import ClassVar, cast

from PySide6.QtCore import (
    QDate,
    QDateTime,
    QLocale,
    Qt,
    QTime,
    QTimer,
    QTimeZone,
    Signal,
)
from PySide6.QtGui import QCloseEvent, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from polyglotic_desktop.core.history import KeepFor, Retention
from polyglotic_desktop.core.learning.vocabulary import (
    Changed,
    Vocabulary,
    VocabularyChanged,
)
from polyglotic_desktop.core.shared import LearningEvent
from polyglotic_desktop.ports.history import SessionHeader, SessionIndex
from polyglotic_desktop.ui_next.controls import Combo
from polyglotic_desktop.ui_next.languages import language_name
from polyglotic_desktop.ui_next.os_words import pc_or_mac
from polyglotic_desktop.ui_next.session_page import SessionPage
from polyglotic_desktop.ui_next.toast import show_toast


def _tr(text: str) -> str:
    return QApplication.translate("HistoryPage", text)


def _trn(text: str, n: int) -> str:
    return QApplication.translate("HistoryPage", text, None, n)


class HistoryPage(QWidget):
    """A cheap, item-view-backed list: Qt creates only visible row delegates."""

    session_wanted = Signal(str)
    _shared_display_cache: ClassVar[
        dict[tuple[SessionHeader, str, int, str], tuple[str, str, str, str]]
    ] = {}

    def __init__(
        self,
        archive: SessionIndex,
        *,
        saved_lines: Callable[[str], Sequence[int]] | None = None,
        vocabulary: Vocabulary | None = None,
        retention_changed: Callable[[Retention], None] | None = None,
        retention: Retention | None = None,
        now: datetime | Callable[[], datetime] | None = None,
        zone: QTimeZone | None = None,
        start_captioning: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.archive = archive
        self._vocabulary = vocabulary
        self._saved_lines = (
            vocabulary.saved_sentence_lines if vocabulary is not None else saved_lines
        )
        if vocabulary is not None:
            vocabulary.subscribe(self._learning_changed)
        self.session: SessionPage | None = None
        self._return: Callable[[], None] | None = None
        self._editing = False
        self._retention = retention or Retention()
        self._retention_changed = retention_changed
        self._clock = (
            (lambda: datetime.now(UTC))
            if now is None
            else now
            if callable(now)
            else lambda: now
        )
        self._zone = zone or QTimeZone.systemTimeZone()
        self._titles: dict[str, str] = {}
        self._headers_by_id: dict[str, SessionHeader] = {}
        self._display_day: QDate | None = None
        self._day_timer = QTimer(self)
        self._day_timer.setInterval(60_000)
        self._day_timer.timeout.connect(self._refresh_day)
        self._day_timer.start()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack)
        self.index = QWidget()
        self.stack.addWidget(self.index)
        layout = QVBoxLayout(self.index)
        title = QHBoxLayout()
        title.addWidget(QLabel(_tr("History")))
        title.addStretch()
        self.kept = QLabel()
        title.addWidget(self.kept)
        self.change = QPushButton(_tr("Change"))
        title.addWidget(self.change)
        layout.addLayout(title)
        self.search = QLineEdit()
        self.search.setAccessibleName(_tr("Search history"))
        self.search.setPlaceholderText(
            _tr("Search names, notes, key words and transcript")
        )
        layout.addWidget(self.search)
        self.search_match = QLabel()
        self.search_match.hide()
        layout.addWidget(self.search_match)
        self.keep_for = Combo()
        choices = (
            (KeepFor.FOREVER, _tr("Until you delete them")),
            (KeepFor.DAYS_30, _trn("%n days", 30)),
            (KeepFor.DAYS_7, _trn("%n days", 7)),
            (KeepFor.NEVER, _tr("Don't keep")),
        )
        for value, words in choices:
            self.keep_for.addItem(words, value)
        # The saved choice, shown without being written back.
        self.keep_for.blockSignals(True)
        self.keep_for.setCurrentIndex(self.keep_for.findData(self._retention.keep_for))
        self.keep_for.blockSignals(False)
        self._show_keep_choice()
        self.keep_for.hide()
        self.change.clicked.connect(self.keep_for.show)
        layout.addWidget(self.keep_for)
        self.space = QLabel()
        self.space.setObjectName("history.space_used")
        layout.addWidget(self.space)
        self.keep_question = QWidget()
        question = QHBoxLayout(self.keep_question)
        question.setContentsMargins(0, 0, 0, 0)
        question.addWidget(QLabel(_tr("Delete the sessions already kept?")))
        self.delete_existing = QPushButton(_tr("Delete them"))
        self.keep_existing = QPushButton(_tr("Keep them"))
        question.addWidget(self.delete_existing)
        question.addWidget(self.keep_existing)
        question.addStretch()
        self.keep_question.hide()
        layout.addWidget(self.keep_question)
        actions = QHBoxLayout()
        self.rename = QPushButton(_tr("Rename"))
        self.delete = QPushButton(_tr("Delete"))
        self.keep = QPushButton(_tr("Keep"))
        for button in (self.rename, self.delete, self.keep):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.list = QListWidget()
        self.list.setAccessibleName(_tr("Sessions"))
        self.list.setUniformItemSizes(True)
        layout.addWidget(self.list)
        self.empty = QWidget()
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.addWidget(QLabel(_tr("Your captioned sessions will appear here.")))
        self.start_captioning = QPushButton(_tr("Start captioning"))
        empty_layout.addWidget(self.start_captioning)
        empty_layout.addStretch()
        self.empty.hide()
        layout.addWidget(self.empty)
        if start_captioning is not None:
            self.start_captioning.clicked.connect(start_captioning)
        self.search.textChanged.connect(self.refresh)
        self.rename.clicked.connect(self.rename_current)
        self.delete.clicked.connect(self.delete_current)
        self.keep.clicked.connect(self.keep_current)
        self.keep_for.currentIndexChanged.connect(self._keep_choice_changed)
        self.delete_existing.clicked.connect(self._delete_existing)
        self.keep_existing.clicked.connect(self._keep_existing)
        self.list.itemChanged.connect(self._renamed)
        self.list.itemDelegate().closeEditor.connect(self._editor_closed)
        self.list.itemActivated.connect(self._activate_session)
        self.list.currentItemChanged.connect(self._selection_changed)
        self.refresh()

    def _selection_changed(self) -> None:
        """Only offer actions which apply to the selected learner-facing row."""
        session_id = self._selected_id()
        header = self._headers_by_id.get(session_id or "")
        selected = header is not None
        self.rename.setVisible(selected)
        self.delete.setVisible(selected)
        self.keep.setVisible(
            header is not None
            and not header.keep
            and self.keep_for.currentData() in (KeepFor.DAYS_7, KeepFor.DAYS_30)
        )

    def _show_keep_choice(self) -> None:
        keep_for = self.keep_for.currentData()
        self.kept.setText(
            _tr("Kept until you delete them")
            if keep_for is KeepFor.FOREVER
            else _tr("Not kept")
            if keep_for is KeepFor.NEVER
            else _trn("Kept for %n days", keep_for.value)
        )

    def _learning_changed(self, event: LearningEvent | VocabularyChanged) -> None:
        """Repaint only the open transcript when its saved sentences change."""
        if (
            isinstance(event, VocabularyChanged)
            and event.what is Changed.SENTENCES
            and self.session is not None
            and self.stack.currentWidget() is self.session
        ):
            self.session.refresh_saved_marks()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._vocabulary is not None:
            self._vocabulary.unsubscribe(self._learning_changed)
            self._vocabulary = None
        super().closeEvent(event)

    def _activate_session(self, item: QListWidgetItem) -> None:
        session_id = item.data(Qt.ItemDataRole.UserRole)
        if not session_id:
            return
        self.session_wanted.emit(session_id)
        self.open_session(session_id)

    def open_session(
        self,
        session_id: str,
        line: int | None = None,
        *,
        return_to: Callable[[], None] | None = None,
    ) -> bool:
        """Open a kept transcript, optionally at one durable line.

        ``return_to`` lets Words or a caption-window list restore its own page;
        without one, Back restores this index's selection and scroll.
        """
        header = next(
            (
                item
                for item in self.archive.list_sessions(limit=1000)
                if item.id == session_id
            ),
            None,
        )
        if header is None:
            return False
        selected = self._selected_id()
        scroll = self.list.verticalScrollBar().value()
        old = self.session
        session = SessionPage(
            self.archive,
            header,
            at_line=line,
            saved_lines=self._saved_lines,
            now=self._clock,
            zone=self._zone,
            saved_sentences=(
                self._vocabulary.sentences_saved_in(header.id)
                if self._vocabulary is not None
                else ()
            ),
            new_words=(
                self._vocabulary.words_first_saved_between(
                    datetime.fromisoformat(header.started_at),
                    datetime.fromisoformat(header.ended_at or header.started_at),
                )
                if self._vocabulary is not None
                else ()
            ),
        )
        session.back_wanted.connect(self._back)
        self.session = session
        self._return = return_to
        self.stack.addWidget(session)
        self.stack.setCurrentWidget(session)
        if old is not None:
            self.stack.removeWidget(old)
            old.deleteLater()
        self._index_location = (selected, scroll)
        return line is None or session.transcript.currentRow() >= 0

    def _back(self) -> None:
        callback, self._return = self._return, None
        if callback is not None:
            callback()
            return
        self.stack.setCurrentWidget(self.index)
        selected, scroll = getattr(self, "_index_location", (None, 0))
        if selected is not None:
            for row in range(self.list.count()):
                item = self.list.item(row)
                if item.data(Qt.ItemDataRole.UserRole) == selected:
                    self.list.setCurrentItem(item)
                    break
        self.list.verticalScrollBar().setValue(scroll)

    def _selected_id(self) -> str | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_F2:
            self.rename_current()
            return
        super().keyPressEvent(event)

    def rename_current(self) -> None:
        item = self.list.currentItem()
        if item is not None and item.data(Qt.ItemDataRole.UserRole):
            self.list.blockSignals(True)
            item.setText(self._titles[item.data(Qt.ItemDataRole.UserRole)])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            self.list.blockSignals(False)
            self._editing = True
            # A uniform display row is deliberately compact, but Qt otherwise
            # gives its inline editor that same height and clips large fonts.
            self.list.setUniformItemSizes(False)
            self.list.editItem(item)
            editor = self.list.findChild(QLineEdit)
            if editor is not None:
                editor.setAccessibleName(_tr("Session name"))
                self.list.blockSignals(True)
                item.setSizeHint(editor.sizeHint())
                self.list.blockSignals(False)

    def _renamed(self, item: QListWidgetItem) -> None:
        session_id = item.data(Qt.ItemDataRole.UserRole)
        if session_id and self._editing:
            # The editable text is only the name; the row is rebuilt once its editor closes.
            self.archive.update_session(session_id, title=item.text())

    def _editor_closed(self) -> None:
        """Rebuild the edited row whether the name was kept (Enter) or left (Esc)."""
        if not self._editing:
            return
        session_id = self._selected_id()
        self._editing = False
        self.list.setUniformItemSizes(True)
        self.refresh()
        for row in range(self.list.count()):
            if self.list.item(row).data(Qt.ItemDataRole.UserRole) == session_id:
                self.list.setCurrentRow(row)
                break

    def delete_current(self) -> None:
        session_id = self._selected_id()
        if session_id is None:
            return
        header = next(
            x for x in self.archive.list_sessions(limit=1000) if x.id == session_id
        )
        lines = (
            self.archive.open_at(session_id, 0, limit=100_000) if header.keep else []
        )
        self.archive.delete_session(session_id)
        self.refresh()

        def undo() -> None:
            self.archive.restore_session(header, lines)
            self.refresh()

        show_toast(_tr("Session deleted — Undo"), self, action=undo)

    def keep_current(self) -> None:
        session_id = self._selected_id()
        if session_id is not None:
            self.archive.set_session_kept(session_id)
            self.refresh()

    def _keep_choice_changed(self) -> None:
        self._show_keep_choice()
        self._selection_changed()
        if self.keep_for.currentData() is KeepFor.NEVER:
            has_sessions = bool(self.archive.list_sessions(limit=1))
            self.keep_question.setVisible(has_sessions)
            if not has_sessions:
                self._apply_retention(KeepFor.NEVER)
        else:
            self.keep_question.hide()

    def _apply_retention(self, keep_for: KeepFor) -> None:
        self._retention = Retention(keep_for, self._retention.never_keep_from)
        if self._retention_changed is not None:
            self._retention_changed(self._retention)
            return
        setter = getattr(self.archive, "set_retention", None)
        if setter is not None:
            setter(self._retention, datetime.now(UTC), delete_existing=False)

    def _delete_existing(self) -> None:
        for header in self.archive.list_sessions(limit=1000):
            if not header.keep:
                self.archive.delete_session(header.id)
        self.keep_question.hide()
        self._apply_retention(KeepFor.NEVER)
        self.refresh()

    def _keep_existing(self) -> None:
        self.keep_question.hide()
        self._apply_retention(KeepFor.NEVER)

    @staticmethod
    def _formatted_size(size: int) -> str:
        units = ((1_000_000_000, "GB"), (1_000_000, "MB"), (1_000, "kB"))
        divisor, unit = next(((n, word) for n, word in units if size >= n), units[-1])
        value = size / divisor
        decimals = 1 if value < 10 else 0
        return f"{QLocale().toString(value, 'f', decimals)} {unit}"

    def refresh(self) -> None:
        self.space.setText(
            pc_or_mac(
                _tr("History uses {size} on this PC"),
                _tr("History uses {size} on this Mac"),
            ).format(
                size=self._formatted_size(
                    self.archive.space_used()
                    if hasattr(self.archive, "space_used")
                    else 0
                )
            )
        )
        query = self.search.text().strip().casefold()
        line_matches = self.archive.search_lines(query, limit=1000) if query else []
        line_ids = {line.session_id for line in line_matches}
        # "As heard" is meaningful only when there is a fix to contrast it
        # with.  An ordinary, unedited transcript hit needs no qualifier.
        heard = any(
            line.matched in {"original", "translation"}
            and bool(line.edited_original or line.edited_translation or line.edited)
            for line in line_matches
        )
        fixed = any(
            line.matched in {"edited", "edited_original", "edited_translation"}
            for line in line_matches
        )
        match_words = (
            _tr("In the line as heard and the fix")
            if heard and fixed
            else _tr("In the line as heard")
            if heard
            else _tr("In the fix")
            if fixed
            else ""
        )
        self.search_match.setText(match_words)
        self.search_match.setVisible(bool(match_words))
        self.list.blockSignals(True)
        self.list.clear()
        self._titles.clear()
        previous_day = ""
        locale = QLocale()
        time_cache: dict[tuple[int, int], str] = {}
        language_cache: dict[str, str] = {}
        today = self._on_clock(self._clock()).date()
        self._display_day = today
        display_context = (
            locale.name(),
            today.toJulianDay(),
            cast(bytes, self._zone.id().data()).decode("ascii", errors="replace"),
        )
        rows: list[tuple[str, str | None]] = []
        shown_headers: list[SessionHeader] = []
        headers = self.archive.list_sessions(limit=1000)
        self._headers_by_id = {header.id: header for header in headers}
        for header in headers:
            haystack = f"{header.title} {header.notes} {header.key_words}".casefold()
            if query and query not in haystack and header.id not in line_ids:
                continue
            shown_headers.append(header)
            cache_key = (header, *display_context)
            display = self._shared_display_cache.get(cache_key)
            if display is None:
                local_started = self._on_clock(
                    datetime.fromisoformat(header.started_at)
                )
                local_day = local_started.date()
                day = local_day.toString(Qt.DateFormat.ISODate)
                day_heading = self._day_heading(local_day, today)
                duration = (
                    _tr("{minutes} min").format(minutes=header.duration_minutes)
                    if header.duration_minutes
                    else ""
                )
                time_key = (local_started.time().hour(), local_started.time().minute())
                if time_key not in time_cache:
                    time_cache[time_key] = locale.toString(
                        QTime(*time_key), QLocale.FormatType.ShortFormat
                    )
                if header.languages not in language_cache:
                    language_cache[header.languages] = self._language_names(
                        header.languages
                    )
                title = header.title or _tr("Untitled")
                details = " · ".join(
                    filter(
                        None,
                        (
                            time_cache[time_key],
                            title,
                            header.source_id,
                            duration,
                            language_cache[header.languages],
                        ),
                    )
                )
                counts = []
                if header.saved_count:
                    counts.append(_trn("%n saved", header.saved_count))
                if header.new_word_count:
                    counts.append(_trn("%n new word(s)", header.new_word_count))
                display = (day, day_heading, " · ".join((details, *counts)), title)
                if len(self._shared_display_cache) >= 4096:
                    self._shared_display_cache.clear()
                self._shared_display_cache[cache_key] = display
            day, day_heading, row_text, title = display
            if day != previous_day:
                rows.append((day_heading, None))
                previous_day = day
            rows.append((row_text, header.id))
            self._titles[header.id] = title
        rows = self._bracket_overlaps(rows, shown_headers)
        self.list.addItems([text for text, _ in rows])
        for index, (_, session_id) in enumerate(rows):
            item = self.list.item(index)
            if session_id is None:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            else:
                item.setData(Qt.ItemDataRole.UserRole, session_id)
        self.list.blockSignals(False)
        self.list.setVisible(bool(headers))
        self.empty.setVisible(not headers)
        self._selection_changed()

    def _refresh_day(self) -> None:
        """Refresh relative headings after the named zone crosses midnight."""
        if self._on_clock(self._clock()).date() != self._display_day:
            self.refresh()

    @staticmethod
    def _language_names(codes: str) -> str:
        return ", ".join(
            language_name(code.strip()) for code in codes.split(",") if code.strip()
        )

    @staticmethod
    def _day_heading(day: QDate, today: QDate) -> str:
        if day == today:
            return _tr("Today")
        if day == today.addDays(-1):
            return _tr("Yesterday")
        return QLocale().toString(day, QLocale.FormatType.LongFormat)

    @staticmethod
    def _overlaps(newer: SessionHeader, older: SessionHeader) -> bool:
        """Whether two source runs share time (touching endpoints do not)."""
        if not newer.ended_at or not older.ended_at:
            return False
        newer_start = datetime.fromisoformat(newer.started_at)
        newer_end = datetime.fromisoformat(newer.ended_at)
        older_start = datetime.fromisoformat(older.started_at)
        older_end = datetime.fromisoformat(older.ended_at)
        return max(newer_start, older_start) < min(newer_end, older_end)

    def _bracket_overlaps(
        self, rows: list[tuple[str, str | None]], headers: Sequence[SessionHeader]
    ) -> list[tuple[str, str | None]]:
        """Label each connected interval group exactly once.

        The archive is newest-first, so a long, older session can connect
        several newer sessions which do not overlap each other.  Build the
        components in chronological order rather than depending on display
        order.
        """
        groups: dict[str, int] = {}
        group = 0
        timed = sorted(
            [
                (datetime.fromisoformat(header.started_at), header)
                for header in headers
                if header.ended_at
                and datetime.fromisoformat(header.ended_at)
                > datetime.fromisoformat(header.started_at)
            ],
            key=lambda item: (item[0], item[1].id),
        )
        current: list[SessionHeader] = []
        current_end: datetime | None = None
        for started, header in timed:
            ended = datetime.fromisoformat(cast(str, header.ended_at))
            if current_end is not None and started < current_end:
                current.append(header)
                current_end = max(current_end, ended)
            else:
                if len(current) > 1:
                    group += 1
                    groups.update({member.id: group for member in current})
                current = [header]
                current_end = ended
        if len(current) > 1:
            group += 1
            groups.update({member.id: group for member in current})

        result: list[tuple[str, str | None]] = []
        announced: set[int] = set()
        for text, session_id in rows:
            overlap_group = groups.get(session_id or "")
            if overlap_group is not None and overlap_group not in announced:
                result.append((_tr("At the same time"), None))
                announced.add(overlap_group)
            result.append(
                (("    " + text) if overlap_group is not None else text, session_id)
            )
        return result

    def _on_clock(self, at: datetime) -> QDateTime:
        """Put an aware instant on the injected Qt zone on every platform."""
        utc = at.astimezone(UTC)
        return QDateTime.fromSecsSinceEpoch(int(utc.timestamp()), self._zone)
