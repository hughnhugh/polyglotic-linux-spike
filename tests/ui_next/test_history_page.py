import re
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import QByteArray, QLocale, Qt, QTime, QTimeZone
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLabel, QLineEdit, QWidget

from polyglotic_desktop.adapters.sqlite_history import SqliteHistory
from polyglotic_desktop.core.history import KeepFor, Retention
from polyglotic_desktop.core.learning.saved_words import SavedWord
from polyglotic_desktop.core.learning.sentences import SavedSentence
from polyglotic_desktop.core.shared import EntryId
from polyglotic_desktop.ports.history import SessionHeader, SessionLine, SessionMark
from polyglotic_desktop.ui_next.history_page import HistoryPage
from polyglotic_desktop.ui_next.main_window import MainWindow
from polyglotic_desktop.ui_next.os_words import pc_or_mac
from polyglotic_desktop.ui_next.session_page import SessionPage
from polyglotic_desktop.ui_next.toast import current_toast


def _archive(tmp_path):
    return SqliteHistory(
        tmp_path / "history.db",
        rules=Retention(KeepFor.FOREVER),
        now=datetime(2026, 11, 29, tzinfo=UTC),
    )


def _header(*, keep=True):
    start = datetime(2026, 11, 29, 12, tzinfo=UTC)
    return SessionHeader(
        "one",
        start.isoformat(),
        (start + timedelta(minutes=4)).isoformat(),
        "video",
        "player",
        "es,en",
        "Lesson",
        "a useful note",
        keep,
        "greeting",
    )


def test_search_covers_metadata_lines_and_edited_lines(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "hola", "hello")]
    )
    archive.edit_line("one", 1, "buenas", "hi", header.started_at)
    page = HistoryPage(archive)
    for query in ("Lesson", "useful", "greeting", "hola", "buenas"):
        page.search.setText(query)
        assert page.list.count() == 2
    page.search.setText("hola")
    assert page.search_match.text() == "In the line as heard"
    page.search.setText("buenas")
    assert page.search_match.text() == "In the fix"


def test_unedited_search_hit_is_not_labelled_as_heard(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "hola", "hello")]
    )
    page = HistoryPage(archive)
    page.search.setText("hola")
    assert not page.search_match.isVisibleTo(page)


def test_not_kept_session_has_no_transcript(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header(keep=False)
    archive.add_session(header)
    page = SessionPage(archive, header)
    assert page.transcript.count() == 0
    assert page.status.text() == "This session wasn't kept"


def test_history_gate_controls_sidebar_and_page(qapp, tmp_path):
    archive = _archive(tmp_path)
    off = MainWindow(QAction("Quit"))
    off.add_history_page(HistoryPage(archive), history_kept=False)
    assert "history" not in off.pages and "history" not in off.nav_buttons
    on = MainWindow(QAction("Quit"))
    on.add_history_page(HistoryPage(archive), history_kept=True)
    assert "history" in on.pages and "history" in on.nav_buttons


def test_row_has_all_details_and_file_backed_rename_delete_undo(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "hola", "hello")]
    )
    page = HistoryPage(archive, zone=QTimeZone.utc())
    row = page.list.item(1)
    assert row.text().split(" · ") == [
        QLocale().toString(QTime(12, 0), QLocale.FormatType.ShortFormat),
        "Lesson",
        "player",
        "4 min",
        "Spanish, English",
    ]
    assert "0 saved" not in row.text()
    assert "0 new words" not in row.text()

    page.list.setCurrentItem(row)
    page.rename_current()
    editor = page.list.findChild(QLineEdit)
    assert editor is not None
    assert row.sizeHint().height() >= editor.sizeHint().height()
    row.setText("Renamed lesson")
    assert archive.list_sessions()[0].title == "Renamed lesson"

    page.list.setCurrentRow(1)
    page.delete_current()
    assert archive.list_sessions() == []
    toast = current_toast()
    assert toast is not None
    toast._action()
    assert archive.list_sessions()[0].title == "Renamed lesson"
    assert archive.open_at("one", 0)[0].original == "hola"


def test_delete_is_final_when_toast_expires_and_keep_follows_setting(qapp, tmp_path):
    archive = _archive(tmp_path)
    archive.add_session(_header(keep=False))
    page = HistoryPage(archive)
    page.list.setCurrentRow(1)
    page.keep_for.setCurrentIndex(page.keep_for.findData(KeepFor.NEVER))
    assert not page.keep.isVisibleTo(page)
    page.keep_for.setCurrentIndex(page.keep_for.findData(KeepFor.DAYS_7))
    assert page.keep.isVisibleTo(page)
    page.keep_current()
    assert archive.list_sessions()[0].keep
    page.list.setCurrentRow(1)
    page.delete_current()
    toast = current_toast()
    assert toast is not None
    toast.dismiss()
    assert archive.list_sessions() == []


def test_dont_keep_can_delete_unkept_sessions_but_preserves_marked_keep(qapp, tmp_path):
    archive = _archive(tmp_path)
    ordinary = _header(keep=False)
    marked = SessionHeader(
        "marked",
        ordinary.started_at,
        ordinary.ended_at,
        ordinary.app_category,
        ordinary.source_id,
        ordinary.languages,
        "Marked",
        "",
        True,
    )
    archive.add_session(ordinary)
    archive.add_session(marked)
    page = HistoryPage(archive)

    page.keep_for.setCurrentIndex(page.keep_for.findData(KeepFor.NEVER))
    assert page.keep_question.isVisibleTo(page)
    page.delete_existing.click()

    assert [item.id for item in archive.list_sessions()] == ["marked"]
    assert archive.rules.keep_for is KeepFor.NEVER


def test_dont_keep_can_leave_existing_sessions_and_empty_archive_asks_nothing(
    qapp, tmp_path
):
    archive = _archive(tmp_path)
    archive.add_session(_header(keep=False))
    page = HistoryPage(archive)
    page.keep_for.setCurrentIndex(page.keep_for.findData(KeepFor.NEVER))
    page.keep_existing.click()
    assert [item.id for item in archive.list_sessions()] == ["one"]
    assert archive.rules.keep_for is KeepFor.NEVER

    (tmp_path / "empty").mkdir()
    empty = _archive(tmp_path / "empty")
    empty_page = HistoryPage(empty)
    empty_page.keep_for.setCurrentIndex(empty_page.keep_for.findData(KeepFor.NEVER))
    assert not empty_page.keep_question.isVisibleTo(empty_page)
    assert empty.rules.keep_for is KeepFor.NEVER


@pytest.mark.parametrize("is_mac", [False, True], ids=["pc", "mac"])
def test_history_space_line_refreshes_after_sessions_are_added_and_deleted(
    qapp, tmp_path, monkeypatch, is_mac
):
    monkeypatch.setattr("polyglotic_desktop.ui_next.os_words.on_a_mac", lambda: is_mac)
    archive = _archive(tmp_path)
    page = HistoryPage(archive)
    assert page.space.text() == (
        pc_or_mac(
            f"History uses {page._formatted_size(archive.space_used())} on this PC",
            f"History uses {page._formatted_size(archive.space_used())} on this Mac",
        )
    )
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header,
        [
            SessionLine("one", number, header.started_at, "x" * 500, "made up")
            for number in range(1, 80)
        ],
    )
    page.refresh()
    assert page.space.text() == (
        pc_or_mac(
            f"History uses {page._formatted_size(archive.space_used())} on this PC",
            f"History uses {page._formatted_size(archive.space_used())} on this Mac",
        )
    )
    archive.delete_session("one")
    page.refresh()
    assert page.space.text() == (
        pc_or_mac(
            f"History uses {page._formatted_size(archive.space_used())} on this PC",
            f"History uses {page._formatted_size(archive.space_used())} on this Mac",
        )
    )
    assert page.keep_for.itemText(0) == "Until you delete them"


def test_session_saved_list_suggestion_notes_and_key_words_persist(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "hola amiga", "hello")]
    )
    archive.add_mark(SessionMark("one", 1, "word", "hola", 0, 4))
    page = SessionPage(archive, header)
    assert page.saved.item(0).text() == "hola"
    assert page.new_words.isHidden()
    page.notes.setPlainText("remember this")
    page.keep_suggested.click()
    kept = archive.list_sessions()[0]
    assert kept.notes == "remember this"
    assert kept.key_words == "greeting, hola"


def test_session_lists_learning_sentences_and_words(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "hola amiga", "hello")]
    )
    at = datetime.fromisoformat(header.started_at)
    sentences = [
        SavedSentence("first", "hola", "hello", (), "saved", at),
        SavedSentence("second", "amiga", "friend", (), "saved", at),
    ]
    words = [SavedWord(EntryId("hola"), "hola", "", "", "hello", "saved", "", "", at)]

    page = SessionPage(archive, header, saved_sentences=sentences, new_words=words)

    assert [page.saved.item(n).text() for n in range(page.saved.count())] == [
        "hola\nhello",
        "amiga\nfriend",
    ]
    assert page.new_words.item(0).text() == "hola"
    assert not page.new_words.isHidden()
    assert page.new_words.maximumHeight() <= page.height() // 3


def test_session_opens_at_saved_line_and_steps_marks_with_wrap(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header,
        [SessionLine("one", n, header.started_at, f"line {n}", "") for n in range(5)],
    )
    for n in (1, 3):
        archive.add_mark(SessionMark("one", n, "sentence", f"saved-{n}", 0, 4))
    page = SessionPage(archive, header, at_line=3)
    assert page.transcript.currentItem().data(Qt.ItemDataRole.UserRole)[2] == 3
    assert page.transcript.currentItem().background().color().isValid()
    page.step_saved(1)
    assert page.transcript.currentItem().data(Qt.ItemDataRole.UserRole)[2] == 1
    page.step_saved(-1)
    assert page.transcript.currentItem().data(Qt.ItemDataRole.UserRole)[2] == 3


def test_saved_marks_refresh_from_learning_lines_after_save_and_unsave(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header,
        [SessionLine("one", n, header.started_at, f"line {n}", "") for n in range(3)],
    )
    saved = [1]
    page = SessionPage(archive, header, saved_lines=lambda _session: saved)
    assert page._marked_lines == (1,)
    assert page.transcript.item(1).data(Qt.ItemDataRole.UserRole + 1)
    saved[:] = [2]
    page.refresh_saved_marks()
    assert page._marked_lines == (2,)
    assert not page.transcript.item(1).data(Qt.ItemDataRole.UserRole + 1)
    assert page.transcript.item(2).data(Qt.ItemDataRole.UserRole + 1)


def test_show_at_line_and_back_restore_history_selection_and_scroll(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header,
        [SessionLine("one", n, header.started_at, f"line {n}", "") for n in range(4)],
    )
    page = HistoryPage(archive)
    page.list.setCurrentRow(1)
    assert page.open_session("one", 3)
    assert page.session is not None
    assert page.session.transcript.currentItem().data(Qt.ItemDataRole.UserRole)[2] == 3
    page.session.back.click()
    assert page.stack.currentWidget() is page.index
    assert page.list.currentItem().data(Qt.ItemDataRole.UserRole) == "one"


@pytest.mark.parametrize("line", [None, 3])
def test_app_window_opens_session_inside_history_and_keeps_history_selected(
    qapp, tmp_path, line
):
    archive = _archive(tmp_path)
    header = _header()
    zone = QTimeZone.fromSecondsAheadOfUtc(10 * 60 * 60)
    fixed_at = datetime(2026, 11, 29, 11, 7, tzinfo=UTC)
    archive.add_session(header)
    archive.add_lines(
        header,
        [
            SessionLine(
                "one",
                n,
                (fixed_at + timedelta(minutes=n)).isoformat(),
                f"line {n}",
                "meaning",
            )
            for n in range(4)
        ],
    )
    history = HistoryPage(archive, zone=zone)
    window = MainWindow(QAction("Quit"))
    window.add_page("home", "Home", QWidget())
    window.add_history_page(history, history_kept=True)
    window.go_to("history")
    window.resize(1000, 740)
    window.show()
    qapp.processEvents()

    assert history.open_session("one", line)
    assert window.current == "history"
    assert window.nav_buttons["history"].isChecked()
    assert history.stack.currentWidget() is history.session
    assert history.session is not None and history.session.transcript.count() == 4
    if line is not None:
        assert history.session.transcript.currentRow() == line
        item = history.session.transcript.item(line)
        expected_clock = QLocale().toString(
            QTime(21, 7 + line), QLocale.FormatType.ShortFormat
        )
        assert item.text().startswith(f"{expected_clock}    line {line}\n")
        assert item.data(Qt.ItemDataRole.UserRole) == (f"line {line}", "", line)
        assert history.session.transcript.visualItemRect(item).intersects(
            history.session.transcript.viewport().rect()
        )


def test_back_from_an_external_saved_list_uses_its_restore_callback(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(header, [SessionLine("one", 1, header.started_at, "line", "")])
    restored = []
    page = HistoryPage(archive)
    assert page.open_session("one", 1, return_to=lambda: restored.append(True))
    assert page.session is not None
    page.session.back.click()
    assert restored == [True]


def test_fixed_line_mark_hover_and_show_as_heard_toggle(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "misheard", "meaning")]
    )
    archive.edit_line("one", 1, "fixed", "meaning", header.started_at)
    archive.add_mark(SessionMark("one", 1, "sentence", "saved-1", 0, 8))
    page = SessionPage(archive, header)
    page.transcript.setCurrentRow(0)
    assert "fixed · Edited" in page.transcript.item(0).text()
    assert "misheard" in page.transcript.item(0).toolTip()
    assert "Edited" in page.saved.item(0).text()
    page.show_as_heard.click()
    assert "misheard" in page.transcript.item(0).text()
    assert page.show_as_heard.text() == "Show the fix"
    page.show_as_heard.click()
    assert "fixed" in page.transcript.item(0).text()


def test_history_line_edit_saves_opens_and_can_leave_transcript_as_heard(
    qapp, tmp_path
):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "as heard", "meaning")]
    )
    archive.add_mark(SessionMark("one", 1, "sentence", "saved-1", 0, 8))
    page = SessionPage(archive, header)
    saved = []
    edited = []
    page.sentence_save_wanted.connect(lambda *args: saved.append(args))
    page.sentence_edit_wanted.connect(lambda *args: edited.append(args))
    page.transcript.setCurrentRow(0)
    page.edit_line.click()
    assert saved and page.editor.isVisibleTo(page)
    assert page.fix_transcript.isChecked()
    assert page.as_heard.text() == "As heard: as heard"
    page.editor_original.setText("edited saved copy")
    page.fix_transcript.setChecked(False)
    page.save_edit.click()
    assert edited
    assert archive.open_at("one", 0)[0].edited_original is None
    assert "edited copy" in page.transcript.item(0).text()
    assert "edited copy" in page.saved.item(0).text()


def test_edit_restore_and_edited_copy_leave_lines_rows_byte_for_byte(qapp, tmp_path):
    path = tmp_path / "history.db"
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header,
        [SessionLine("one", 1, header.started_at, "bytes as heard", "meaning")],
    )
    archive.add_mark(SessionMark("one", 1, "sentence", "saved-1", 0, 5))
    before = archive._db.execute("SELECT * FROM lines ORDER BY rowid").fetchall()

    page = SessionPage(archive, header)
    page.transcript.setCurrentRow(0)
    page.edit_line.click()
    page.editor_original.setText("first fix")
    page.save_edit.click()
    archive.restore_line("one", 1)
    page.close()

    restored = SessionPage(archive, header)
    restored.transcript.setCurrentRow(0)
    restored.edit_line.click()
    restored.editor_original.setText("edited saved copy")
    restored.fix_transcript.setChecked(False)
    restored.save_edit.click()
    restored.close()
    archive.close()

    reopened = sqlite3.connect(path)
    try:
        assert (
            reopened.execute("SELECT * FROM lines ORDER BY rowid").fetchall() == before
        )
        assert reopened.execute("SELECT * FROM line_edits").fetchall() == []
    finally:
        reopened.close()


def test_find_reports_as_heard_even_while_fix_is_shown(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "misheard", "meaning")]
    )
    archive.edit_line("one", 1, "fixed", "meaning", header.started_at)
    page = SessionPage(archive, header)
    page.find_box.setText("misheard")
    assert page.transcript.currentRow() == 0
    assert page.count.text() == "1 lines · in the line as heard"
    page.find_box.setText("fixed")
    assert page.count.text() == "1 lines"


def test_unedited_find_hit_is_not_labelled_as_heard(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header, [SessionLine("one", 1, header.started_at, "hola", "hello")]
    )
    page = SessionPage(archive, header)
    page.find_box.setText("hola")
    assert page.count.text() == "1 lines"


def test_as_heard_pairs_original_source_and_translation(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    archive.add_lines(
        header,
        [SessionLine("one", 1, header.started_at, "heard", "original translation")],
    )
    archive.edit_line("one", 1, "fixed", "fixed translation", header.started_at)
    page = SessionPage(archive, header)
    page.transcript.setCurrentRow(0)
    page.show_as_heard.click()
    assert "heard" in page.transcript.item(0).text()
    assert "original translation" in page.transcript.item(0).text()
    assert "fixed translation" not in page.transcript.item(0).text()


@pytest.mark.row(95)
def test_overlapping_sessions_are_bracketed_but_apart_sessions_are_not(qapp, tmp_path):
    archive = _archive(tmp_path)
    start = datetime(2026, 11, 29, 12, tzinfo=UTC)
    for identity, begins, ends in (
        ("older", start, start + timedelta(minutes=10)),
        ("newer", start + timedelta(minutes=5), start + timedelta(minutes=15)),
    ):
        archive.add_session(
            SessionHeader(
                identity,
                begins.isoformat(),
                ends.isoformat(),
                "video",
                identity,
                "es,en",
                identity,
                "",
                True,
            )
        )
    page = HistoryPage(archive)
    assert [page.list.item(i).text() for i in range(page.list.count())].count(
        "At the same time"
    ) == 1
    archive.end_session("older", (start + timedelta(minutes=4)).isoformat())
    page.refresh()
    assert "At the same time" not in [
        page.list.item(i).text() for i in range(page.list.count())
    ]


@pytest.mark.row(95)
def test_four_overlapping_sessions_have_one_group_label(qapp, tmp_path):
    archive = _archive(tmp_path)
    start = datetime(2026, 11, 29, 12, tzinfo=UTC)
    for number in range(4):
        begins = start + timedelta(minutes=number)
        archive.add_session(
            replace(
                _header(),
                id=str(number),
                started_at=begins.isoformat(),
                ended_at=(begins + timedelta(minutes=10)).isoformat(),
            )
        )
    page = HistoryPage(archive)
    texts = [page.list.item(row).text() for row in range(page.list.count())]
    assert texts.count("At the same time") == 1


def test_fixed_clock_and_zone_ignore_the_process_clock_and_zone(
    qapp, tmp_path, monkeypatch
):
    archive = _archive(tmp_path)
    archive.add_session(_header())
    fixed = datetime(2026, 11, 30, 12, tzinfo=UTC)
    zone = QTimeZone(QByteArray(b"America/New_York"))

    def shown(process_zone):
        monkeypatch.setenv("TZ", process_zone)
        page = HistoryPage(archive, now=fixed, zone=zone)
        assert page.open_session("one")
        assert page.session is not None
        return (
            [page.list.item(row).text() for row in range(page.list.count())],
            page.session.status.text(),
        )

    assert shown("UTC") == shown("Pacific/Auckland")


def test_fixed_clock_refreshes_at_midnight_and_named_zone_observes_dst(qapp, tmp_path):
    archive = _archive(tmp_path)
    winter = replace(
        _header(),
        started_at="2026-01-15T12:00:00+00:00",
        ended_at="2026-01-15T12:04:00+00:00",
    )
    archive.add_session(winter)
    archive.add_lines(
        winter,
        [
            SessionLine("one", 0, winter.started_at, "winter line", "meaning"),
            SessionLine(
                "one", 1, "2026-07-15T12:00:00+00:00", "summer line", "meaning"
            ),
        ],
    )
    now = [datetime(2026, 1, 15, 23, 59, tzinfo=UTC)]
    zone = QTimeZone(QByteArray(b"America/New_York"))
    page = HistoryPage(archive, now=lambda: now[0], zone=zone)
    assert "Today" in [page.list.item(row).text() for row in range(page.list.count())]
    now[0] += timedelta(days=1)
    page._day_timer.timeout.emit()
    assert "Yesterday" in [
        page.list.item(row).text() for row in range(page.list.count())
    ]

    assert page.open_session("one") and page.session is not None
    assert (
        page.session.transcript.item(0)
        .text()
        .replace("\u202f", " ")
        .startswith("7:00 AM")
    )
    assert (
        page.session.transcript.item(1)
        .text()
        .replace("\u202f", " ")
        .startswith("8:00 AM")
    )
    page.session._paint_line(page.session.transcript.item(1), 1)
    assert (
        page.session.transcript.item(1)
        .text()
        .replace("\u202f", " ")
        .startswith("8:00 AM")
    )


def test_transcript_uses_exact_offset_across_adelaide_mid_hour_change(qapp, tmp_path):
    archive = _archive(tmp_path)
    header = replace(
        _header(),
        started_at="2026-10-03T16:20:00+00:00",
        ended_at="2026-10-03T16:40:00+00:00",
    )
    archive.add_session(header)
    archive.add_lines(
        header,
        [
            SessionLine("one", 0, header.started_at, "before", "meaning"),
            SessionLine("one", 1, header.ended_at, "after", "meaning"),
        ],
    )
    zone = QTimeZone(QByteArray(b"Australia/Adelaide"))
    page = HistoryPage(
        archive, now=datetime.fromisoformat(header.started_at), zone=zone
    )
    assert page.open_session("one") and page.session is not None
    assert (
        page.session.transcript.item(0)
        .text()
        .replace("\u202f", " ")
        .startswith("1:50 AM")
    )
    assert (
        page.session.transcript.item(1)
        .text()
        .replace("\u202f", " ")
        .startswith("3:10 AM")
    )
    page.session._paint_line(page.session.transcript.item(1), 1)
    assert (
        page.session.transcript.item(1)
        .text()
        .replace("\u202f", " ")
        .startswith("3:10 AM")
    )


def test_nested_and_separate_overlap_groups_have_visible_boundaries(qapp, tmp_path):
    archive = _archive(tmp_path)
    base = datetime(2026, 11, 29, 12, tzinfo=UTC)
    for identity, start, end in (
        ("outer", 30, 50),
        ("nested", 35, 40),
        ("bridge", 25, 36),
        ("apart-a", 5, 15),
        ("apart-b", 0, 10),
    ):
        archive.add_session(
            replace(
                _header(),
                id=identity,
                started_at=(base + timedelta(minutes=start)).isoformat(),
                ended_at=(base + timedelta(minutes=end)).isoformat(),
            )
        )
    page = HistoryPage(archive)
    texts = [page.list.item(row).text() for row in range(page.list.count())]
    assert texts.count("At the same time") == 2
    assert sum(text.startswith("    ") for text in texts) == 5


def test_an_older_wide_interval_brackets_the_three_nested_members_once(qapp, tmp_path):
    archive = _archive(tmp_path)
    base = datetime(2026, 11, 29, 12, tzinfo=UTC)
    for identity, start, end in (
        ("newer", 40, 45),
        ("middle", 20, 25),
        ("wide", 0, 60),
        ("touching", 60, 70),
        ("zero", 20, 20),
        ("apart", -20, -10),
    ):
        archive.add_session(
            replace(
                _header(),
                id=identity,
                started_at=(base + timedelta(minutes=start)).isoformat(),
                ended_at=(base + timedelta(minutes=end)).isoformat(),
            )
        )
    page = HistoryPage(archive)
    texts = [page.list.item(row).text() for row in range(page.list.count())]
    assert texts.count("At the same time") == 1
    assert sum(text.startswith("    ") for text in texts) == 3
    indented_ids = {
        page.list.item(row).data(Qt.ItemDataRole.UserRole)
        for row, text in enumerate(texts)
        if text.startswith("    ")
    }
    assert indented_ids == {"newer", "middle", "wide"}


def test_empty_history_explains_itself_and_starts_captioning(qapp, tmp_path):
    started = []
    page = HistoryPage(
        _archive(tmp_path), start_captioning=lambda: started.append(True)
    )
    assert page.empty.isVisibleTo(page)
    assert "captioned sessions" in page.empty.findChild(QLabel).text()
    page.start_captioning.click()
    assert started == [True]


def test_history_names_languages_hides_zero_counts_and_names_relative_days(
    qapp, tmp_path
):
    archive = _archive(tmp_path)
    now = (
        datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)
    )
    for identity, started, saved, new in (
        ("today", now, 0, 0),
        ("yesterday", now - timedelta(days=1), 3, 12),
    ):
        archive.add_session(
            replace(
                _header(),
                id=identity,
                started_at=started.isoformat(),
                ended_at=(started + timedelta(minutes=4)).isoformat(),
                saved_count=saved,
                new_word_count=new,
            )
        )
    yesterday = now - timedelta(days=1)
    archive.add_lines(
        archive.list_sessions()[1],
        [SessionLine("yesterday", 1, yesterday.isoformat(), "hola", "hello")],
    )
    for number in range(3):
        archive.add_mark(SessionMark("yesterday", 1, "word", f"word-{number}", 0, 4))
    page = HistoryPage(archive)
    texts = [page.list.item(row).text() for row in range(page.list.count())]
    assert "Today" in texts
    assert "Yesterday" in texts
    session_rows = [text for text in texts if "Lesson" in text]
    assert all("Spanish, English" in text for text in session_rows)
    assert "0 saved" not in " ".join(texts)
    assert "3 saved" in " ".join(texts)
    assert "3 new words" in " ".join(texts)


def test_session_uses_local_minute_margin_translation_and_readable_saved_items(
    qapp, tmp_path
):
    archive = _archive(tmp_path)
    header = _header()
    archive.add_session(header)
    start = datetime.fromisoformat(header.started_at)
    archive.add_lines(
        header,
        [
            SessionLine("one", 1, start.isoformat(), "hola", "hello"),
            SessionLine(
                "one",
                2,
                (start + timedelta(seconds=20)).isoformat(),
                "amiga",
                "friend",
            ),
        ],
    )
    archive.add_mark(SessionMark("one", 2, "sentence", "internal-id", 0, 5))
    page = SessionPage(archive, header)
    first = page.transcript.item(0).text()
    second = page.transcript.item(1).text()
    assert "hola\n        hello" in first
    assert first.index("hola") == second.index("amiga")
    assert second.endswith("amiga\n        friend")
    assert page.saved.item(0).text() == "amiga\nfriend"
    learner_text = " ".join(
        [page.status.text(), first, second, page.saved.item(0).text()]
    )
    assert re.search(r"\d{4}-\d{2}-\d{2}T", learner_text) is None
    assert "word:" not in learner_text and "sentence:" not in learner_text
