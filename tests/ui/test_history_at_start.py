"""History at the app's start (polyglotic-hq 1027): the composition `main`'s
start runs (`new_interface`) builds nothing of History while its switch is
off - no file, no thread, no subscription - and, switched on and wired to
the real `Sources` (`wire_history`), every app's lines are kept whole,
a meeting app's like any other (1163). Made-up captions only."""

import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication
from tests.ui.fakes import MemorySettingsStore
from tests.ui.test_main_wiring import ChangingAppList, FakePipeline
from tests.ui.test_sample import sources_with_sample

from polyglotic_desktop.adapters.sqlite_history import SqliteHistory, history_path
from polyglotic_desktop.core.history import KeepFor, Retention
from polyglotic_desktop.core.listening.captions import (
    CaptionKind,
    CaptionUpdate,
    Clause,
    Language,
)
from polyglotic_desktop.core.listening.sources import SourceId
from polyglotic_desktop.core.listening.timing import CaptionId
from polyglotic_desktop.main import new_interface, wire_history
from polyglotic_desktop.ports.capture import PlayingApp, SourceCategory
from polyglotic_desktop.ui.app import DesktopApp
from polyglotic_desktop.ui.settings import AppSettings
from polyglotic_desktop.ui_next.history_page import HistoryPage


@pytest.fixture
def local_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`history_path()` on every OS, pointed into the test's folder."""
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    path = history_path()
    assert tmp_path in path.parents
    return path


def finished(source: SourceId, text: str) -> CaptionUpdate:
    language = Language("en")
    return CaptionUpdate(
        CaptionId(text),
        source,
        CaptionKind.FINISHED,
        (Clause(text),),
        language,
        (language,),
    )


def history_threads() -> int:
    return sum(t.name == "history-store" for t in threading.enumerate())


def test_off_by_default_the_start_builds_no_file_thread_or_subscription(
    qapp: QApplication, local_data: Path
) -> None:
    store = MemorySettingsStore({"learning": "zh"})
    desktop = DesktopApp(store, None, ChangingAppList())
    assert desktop.settings.value.history_enabled is False
    threads = history_threads()
    built = new_interface(desktop, store, None, per_app=True)
    built.transcripts.apply(finished(SourceId("app-1"), "made-up finished line"))
    assert built.history is None
    assert built.transcripts._finished_caption is None
    assert history_threads() == threads
    built.close()
    desktop.close()
    assert not local_data.exists() and not local_data.parent.exists()


def test_switched_on_every_apps_lines_are_kept_through_the_real_wiring(
    qapp: QApplication, local_data: Path
) -> None:
    store = MemorySettingsStore(
        {"learning": "zh", "history_enabled": True, "whole_system": False}
    )
    zoom = PlayingApp(30, "Zoom.exe", True, SourceCategory.CALL, "Zoom")
    player = PlayingApp(40, "player.exe", True, SourceCategory.VIDEO)
    apps = ChangingAppList(zoom, player)
    desktop = DesktopApp(store, None, apps)
    built = new_interface(desktop, store, None, per_app=True)
    history = built.history
    assert history is not None
    sources = sources_with_sample(FakePipeline(), apps)
    sources.follow(AppSettings(whole_system=False, apps=("Zoom.exe", "player.exe")))
    meeting, video = sources.app_id("Zoom.exe"), sources.app_id("player.exe")
    tick = wire_history(history, sources, apps, lambda _process_id: None, desktop)
    assert tick.isActive()
    built.transcripts.apply(finished(meeting, "made-up words from Zoom"))
    built.transcripts.apply(finished(video, "made-up words of the video"))
    assert history.recorder.flush()
    built.close()  # every source's lines kept whole (RULES #34: no calls)
    desktop.close()
    archive = SqliteHistory(
        local_data, rules=Retention(KeepFor.FOREVER), now=datetime.now(UTC)
    )
    try:
        rows = archive._db.execute(
            "SELECT s.app_category, s.source_id, l.original FROM lines l"
            " JOIN sessions s ON s.id = l.session_id"
        ).fetchall()
        assert sorted(rows) == [
            ("other", "Zoom.exe", "made-up words from Zoom"),
            ("video", "player.exe", "made-up words of the video"),
        ]
        kinds = sorted((h.app_category, h.source_id) for h in archive.list_sessions())
        assert kinds == [("other", "Zoom.exe"), ("video", "player.exe")]
    finally:
        archive.close()


def test_empty_history_start_button_sends_one_production_captioning_command(
    qapp: QApplication,
    local_data: Path,
) -> None:
    store = MemorySettingsStore(
        {"learning": "zh", "history_enabled": True, "whole_system": False}
    )
    desktop = DesktopApp(store, None, ChangingAppList())
    built = new_interface(desktop, store, None, per_app=True)
    page = built.hub.window.findChild(HistoryPage)
    assert page is not None and page.empty.isVisibleTo(page)
    changes: list[bool] = []
    desktop.settings.changed.connect(
        lambda: changes.append(desktop.settings.value.whole_system)
    )

    page.start_captioning.click()

    assert changes == [True]
    built.close()
    desktop.close()


def test_history_page_choices_reach_the_recorder_through_real_wiring(
    qapp: QApplication, local_data: Path
) -> None:
    store = MemorySettingsStore({"learning": "zh", "history_enabled": True})
    player = PlayingApp(40, "player.exe", True, SourceCategory.VIDEO)
    apps = ChangingAppList(player)
    desktop = DesktopApp(store, None, apps)
    built = new_interface(desktop, store, None, per_app=True)
    history = built.history
    assert history is not None
    page = built.hub.window.findChild(HistoryPage)
    assert page is not None
    sources = sources_with_sample(FakePipeline(), apps)
    sources.follow(AppSettings(whole_system=False, apps=("player.exe",)))
    wire_history(history, sources, apps, lambda _process_id: None, desktop)
    page.keep_for.setCurrentIndex(page.keep_for.findData(KeepFor.NEVER))
    assert desktop.settings.value.history_keep_for == KeepFor.NEVER.value
    built.transcripts.apply(
        finished(sources.app_id("player.exe"), "made-up words after Don't keep")
    )
    assert history.recorder.flush()

    built.close()
    desktop.close()
    archive = SqliteHistory(
        local_data, rules=Retention(KeepFor.FOREVER), now=datetime.now(UTC)
    )
    try:
        assert archive.list_sessions() == []
    finally:
        archive.close()
