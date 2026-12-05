"""The transcript windows under the developer switch (`main.wire_transcripts`):
Open transcript and the tray open them, captions reach them, and their
commands are today's."""

from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import cast

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget
from tests.budget_judge import sampled, within
from tests.ui.fakes import FakeAppList, MemorySettingsStore
from tests.ui_next.made_up import finished_updates

from polyglotic_desktop.core.listening.sources import MIC, SourceId
from polyglotic_desktop.main import (
    Panels,
    follow_transcripts,
    wire_caption_windows,
    wire_transcripts,
)
from polyglotic_desktop.perf import budgets
from polyglotic_desktop.ui.app import ConnectionState, DesktopApp
from polyglotic_desktop.ui_next.caption_window import ScreenWorkArea
from polyglotic_desktop.ui_next.caption_windows import CaptionWindows
from polyglotic_desktop.ui_next.panels import LanguagesPanel, LookPanel
from polyglotic_desktop.ui_next.transcripts import (
    DOCK_GAP_PX,
    QuitAnswer,
    QuitChoice,
    Transcripts,
    question,
)
from polyglotic_desktop.ui_next.views.placement import Rect
from polyglotic_desktop.ui_next.views.transcript import TranscriptLength

APP_1 = SourceId("app-1")
KEY = "Web Browser"


@pytest.fixture
def switched(qapp: QApplication) -> Iterator[tuple[DesktopApp, Transcripts]]:
    store = MemorySettingsStore({"apps": [KEY], "targets": ["en"]})
    desktop = DesktopApp(store, None, FakeAppList())
    areas = [Rect(0, 0, 1920, 1040)]
    windows = CaptionWindows(store, MIC, lambda: areas)
    transcripts = Transcripts(windows, store, areas=lambda: areas)
    wire_caption_windows(windows, desktop, lambda: None)
    wire_transcripts(transcripts, desktop)
    windows.set_captioned([(KEY, APP_1)])
    yield desktop, transcripts
    transcripts.close()
    windows.close()
    desktop.close()


def test_open_transcript_opens_its_window(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    _, transcripts = switched
    transcripts.windows.windows[KEY].controls["transcript"].trigger()
    assert transcripts.shown[KEY].isVisible()


def test_the_transcript_opens_attached_beside_the_caption_window(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    _, transcripts = switched
    caption = transcripts.windows.windows[KEY]
    caption.setGeometry(100, 100, 600, 400)
    before = caption.geometry()
    caption.controls["transcript"].trigger()
    shown = transcripts.shown[KEY]
    assert shown.parentWidget() is caption
    corner = caption.mapToGlobal(QPoint(0, 0))
    assert shown.x() >= corner.x() + before.width()
    assert shown.frameGeometry().top() == caption.frameGeometry().top()
    assert shown.frameGeometry().height() == caption.frameGeometry().height()
    assert caption.geometry() == before


def test_the_attached_transcript_follows_moves_and_resizes(
    switched: tuple[DesktopApp, Transcripts], qapp: QApplication
) -> None:
    _, transcripts = switched
    caption = transcripts.windows.windows[KEY]
    caption.setGeometry(100, 100, 600, 400)
    caption.controls["transcript"].trigger()
    caption.move(220, 140)
    caption.resize(640, 440)
    qapp.processEvents()
    shown = transcripts.shown[KEY]
    assert (
        shown.frameGeometry().left()
        == caption.frameGeometry().right() + 1 + DOCK_GAP_PX
    )
    assert shown.frameGeometry().top() == caption.frameGeometry().top()
    assert shown.frameGeometry().height() == caption.frameGeometry().height()
    caption.setGeometry(1100, 180, 700, 460)
    qapp.processEvents()
    assert (
        shown.frameGeometry().right() + 1 + DOCK_GAP_PX
        == caption.frameGeometry().left()
    )
    assert shown.frameGeometry().top() == caption.frameGeometry().top()
    assert shown.frameGeometry().height() == caption.frameGeometry().height()


def test_with_no_room_on_either_side_it_opens_popped_out(
    switched: tuple[DesktopApp, Transcripts], qapp: QApplication
) -> None:
    _, transcripts = switched
    caption = transcripts.windows.windows[KEY]
    caption.setGeometry(0, 100, 1920, 400)
    caption.controls["transcript"].trigger()
    qapp.processEvents()
    qapp.processEvents()
    shown = transcripts.shown[KEY]
    assert shown.parentWidget() is None
    assert transcripts.attached  # no room is temporary, not the learner's choice
    assert shown.attach.text() == "Attach"
    assert abs(shown.frameGeometry().center().x() - 960) <= 1


def test_a_freely_moved_popped_out_transcript_restores_its_rectangle(
    qapp: QApplication,
) -> None:
    store = MemorySettingsStore({"apps": [KEY], "targets": ["en"]})
    areas = [Rect(0, 0, 1920, 1040)]

    def make() -> tuple[DesktopApp, CaptionWindows, Transcripts]:
        desktop = DesktopApp(store, None, FakeAppList())
        windows = CaptionWindows(store, MIC, lambda: areas)
        transcripts = Transcripts(windows, store, areas=lambda: areas)
        wire_caption_windows(windows, desktop, lambda: None)
        wire_transcripts(transcripts, desktop)
        windows.set_captioned([(KEY, APP_1)])
        return desktop, windows, transcripts

    desktop, windows, transcripts = make()
    windows.windows[KEY].controls["transcript"].trigger()
    shown = transcripts.shown[KEY]
    shown.attach.click()
    shown.setGeometry(321, 234, 640, 510)
    qapp.processEvents()
    expected = shown.frameGeometry()
    transcripts.save_now()
    saved_places = cast(dict[str, list[int]], store.values["transcript_free_places"])
    assert saved_places[KEY] == [
        expected.x(),
        expected.y(),
        expected.width(),
        expected.height(),
    ]
    transcripts.close()
    windows.close()
    desktop.close()

    desktop, windows, transcripts = make()
    windows.windows[KEY].controls["transcript"].trigger()
    restored = transcripts.shown[KEY]
    qapp.processEvents()
    assert restored.parentWidget() is None
    assert restored.frameGeometry() == expected
    windows.windows[KEY].setGeometry(100, 100, 600, 400)
    restored.attach.click()
    assert restored.parentWidget() is windows.windows[KEY]
    restored.attach.click()
    qapp.processEvents()
    assert restored.parentWidget() is None
    assert restored.frameGeometry() == expected
    transcripts.save_now()
    saved_places = cast(dict[str, list[int]], store.values["transcript_free_places"])
    assert saved_places[KEY] == [
        expected.x(),
        expected.y(),
        expected.width(),
        expected.height(),
    ]
    transcripts.close()
    windows.close()
    desktop.close()


def test_opening_attached_does_not_take_focus_from_the_captioned_app(
    switched: tuple[DesktopApp, Transcripts], qapp: QApplication
) -> None:
    desktop, transcripts = switched
    video = QWidget()
    video.setWindowTitle("Fake video")
    video.show()
    video.activateWindow()
    qapp.processEvents()
    assert qapp.activeWindow() is video

    caption = transcripts.windows.windows[KEY]
    caption.setGeometry(100, 100, 500, 360)
    caption.show()
    qapp.processEvents()
    video.activateWindow()
    qapp.processEvents()
    caption.controls["transcript"].trigger()
    qapp.processEvents()

    shown = transcripts.shown[KEY]
    if qapp.platformName() not in {"offscreen", "minimal"}:
        assert qapp.activeWindow() is video
    assert shown.isVisible()
    assert shown.parentWidget() is caption
    assert shown.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    video.close()
    desktop.close()


@pytest.mark.timing
def test_opening_attached_is_within_its_budget(
    qapp: QApplication,
) -> None:
    areas = [Rect(0, 0, 3840, 1040)]
    warm_keys = [f"Warm browser {number}" for number in range(3)]
    warm_store = MemorySettingsStore({"apps": warm_keys, "targets": ["en"]})
    warm_desktop = DesktopApp(warm_store, None, FakeAppList())
    warm_windows = CaptionWindows(warm_store, MIC, lambda: areas)
    warm_transcripts = Transcripts(warm_windows, warm_store, areas=lambda: areas)
    wire_caption_windows(warm_windows, warm_desktop, lambda: None)
    wire_transcripts(warm_transcripts, warm_desktop)
    warm_windows.set_captioned(
        [
            (key, SourceId(f"budget-warm-{number}"))
            for number, key in enumerate(warm_keys)
        ]
    )
    for key in warm_keys:
        warm_windows.windows[key].controls["transcript"].trigger()
    qapp.processEvents()
    warm_transcripts.close()
    warm_windows.close()
    warm_desktop.close()

    keys = [f"Browser {number}" for number in range(3)]
    store = MemorySettingsStore({"apps": keys, "targets": ["en"]})
    desktop = DesktopApp(store, None, FakeAppList())
    windows = CaptionWindows(store, MIC, lambda: areas)
    transcripts = Transcripts(windows, store, areas=lambda: areas)
    wire_caption_windows(windows, desktop, lambda: None)
    wire_transcripts(transcripts, desktop)
    windows.set_captioned(
        [(key, SourceId(f"budget-{number}")) for number, key in enumerate(keys)]
    )
    qapp.processEvents()  # settle caption paints; time only the learner's click
    controls = [windows.windows[key].controls["transcript"] for key in keys]
    measured = sampled(qapp, [control.trigger for control in controls], warm=False)
    assert measured.median <= budgets.CLICK.ms, measured.describe()
    assert len(transcripts.shown) == len(keys)
    transcripts.close()
    windows.close()
    desktop.close()


def test_attached_transcript_uses_the_owners_logical_screen(
    qapp: QApplication,
) -> None:
    store = MemorySettingsStore({"apps": [KEY], "targets": ["en"]})
    areas = [Rect(-1600, 0, 1600, 900), Rect(0, 0, 1920, 1040)]
    desktop = DesktopApp(store, None, FakeAppList())
    windows = CaptionWindows(store, MIC, lambda: areas)
    transcripts = Transcripts(windows, store, areas=lambda: areas)
    wire_caption_windows(windows, desktop, lambda: None)
    wire_transcripts(transcripts, desktop)
    windows.set_captioned([(KEY, APP_1)])
    caption = windows.windows[KEY]
    caption.setGeometry(-1500, 80, 500, 360)
    before = caption.geometry()
    caption.controls["transcript"].trigger()
    qapp.processEvents()
    shown = transcripts.shown[KEY]
    # Qt's offscreen plugin adds a two-pixel synthetic frame only once a
    # negative-origin window maps; the requested logical gap remains exact.
    assert (
        abs(
            shown.frameGeometry().left()
            - (caption.frameGeometry().right() + 1 + DOCK_GAP_PX)
        )
        <= 2
    )
    assert shown.frameGeometry().top() == caption.frameGeometry().top()
    assert shown.frameGeometry().height() == caption.frameGeometry().height()
    assert caption.geometry() == before

    caption.setGeometry(1500, 120, 400, 410)
    before = caption.geometry()
    qapp.processEvents()
    assert (
        abs(
            shown.frameGeometry().right()
            + 1
            + DOCK_GAP_PX
            - caption.frameGeometry().left()
        )
        <= 2
    )
    assert shown.frameGeometry().top() == caption.frameGeometry().top()
    assert shown.frameGeometry().height() == caption.frameGeometry().height()
    assert caption.geometry() == before
    transcripts.close()
    windows.close()
    desktop.close()


def test_attached_transcript_tracks_between_differently_scaled_screens(
    qapp: QApplication,
) -> None:
    class ScaledScreens:
        """A platform adapter exposing raw pixels and each screen's DPR."""

        physical = (Rect(-1600, 0, 1600, 900), Rect(0, 0, 2880, 1560))
        scales = (1.0, 1.5)

        def work_areas(self) -> list[ScreenWorkArea]:
            return [
                ScreenWorkArea(area, scale, physical_coordinates=True)
                for area, scale in zip(self.physical, self.scales, strict=True)
            ]

    screens = ScaledScreens()
    store = MemorySettingsStore({"apps": [KEY], "targets": ["en"]})
    desktop = DesktopApp(store, None, FakeAppList())
    windows = CaptionWindows(
        store,
        MIC,
        lambda: [screen.logical_geometry() for screen in screens.work_areas()],
    )
    transcripts = Transcripts(windows, store, screens=screens.work_areas)
    wire_caption_windows(windows, desktop, lambda: None)
    wire_transcripts(transcripts, desktop)
    windows.set_captioned([(KEY, APP_1)])
    caption = windows.windows[KEY]

    caption.setGeometry(-1500, 80, 500, 360)
    before = caption.geometry()
    caption.controls["transcript"].trigger()
    qapp.processEvents()
    shown = transcripts.shown[KEY]
    assert (
        abs(
            shown.frameGeometry().left()
            - (caption.frameGeometry().right() + 1 + DOCK_GAP_PX)
        )
        <= 2
    )
    assert shown.frameGeometry().top() == caption.frameGeometry().top()
    assert shown.frameGeometry().height() == caption.frameGeometry().height()
    assert caption.geometry() == before

    # Assert the adapter contract only after the learner path above: reverting
    # production conversion must fail on the visible dock placement first.
    assert [screen.logical_geometry() for screen in screens.work_areas()] == [
        Rect(-1600, 0, 1600, 900),
        Rect(0, 0, 1920, 1040),
    ]
    assert screens.work_areas()[1].geometry.right == 2880

    # At 150%, the primary's logical right edge is 1920, not its physical
    # 2880.  Only the left has room, so physical-coordinate placement fails.
    caption.setGeometry(1400, 120, 500, 410)
    before = caption.geometry()
    qapp.processEvents()
    assert (
        abs(
            shown.frameGeometry().right()
            + 1
            + DOCK_GAP_PX
            - caption.frameGeometry().left()
        )
        <= 2
    )
    assert shown.frameGeometry().top() == caption.frameGeometry().top()
    assert shown.frameGeometry().height() == caption.frameGeometry().height()
    assert caption.geometry() == before
    transcripts.close()
    windows.close()
    desktop.close()


@pytest.mark.timing
def test_following_is_within_one_frame(
    switched: tuple[DesktopApp, Transcripts], qapp: QApplication
) -> None:
    _, transcripts = switched
    caption = transcripts.windows.windows[KEY]
    caption.setGeometry(100, 100, 600, 400)
    caption.controls["transcript"].trigger()
    positions = [(100 + number * 5, 100 + number * 3) for number in range(9)]
    within(
        budgets.FRAME,
        lambda: sampled(qapp, [partial(caption.move, x, y) for x, y in positions]),
    )


def test_two_joined_transcripts_change_mode_and_follow_together(
    qapp: QApplication,
) -> None:
    keys = ["Browser A", "Browser B"]
    store = MemorySettingsStore({"apps": keys, "targets": ["en"]})
    desktop = DesktopApp(store, None, FakeAppList())
    areas = [Rect(0, 0, 3840, 1040)]
    windows = CaptionWindows(store, MIC, lambda: areas)
    transcripts = Transcripts(windows, store, areas=lambda: areas)
    wire_caption_windows(windows, desktop, lambda: None)
    wire_transcripts(transcripts, desktop)
    windows.set_captioned([(keys[0], SourceId("a")), (keys[1], SourceId("b"))])
    joined = windows.joined_window
    assert joined is not None
    joined.setGeometry(100, 100, 1000, 400)
    for key in keys:
        windows.windows[key].controls["transcript"].trigger()
    shown = [transcripts.shown[key] for key in keys]
    assert all(window.parentWidget() is joined for window in shown)

    shown[0].attach.click()
    assert all(window.parentWidget() is None for window in shown)
    assert all(window.attach.text() == "Attach" for window in shown)
    joined.hide()
    qapp.processEvents()
    assert all(window.isVisible() for window in shown)

    joined.show()
    joined.setGeometry(100, 100, 1000, 400)
    shown[0].attach.click()
    assert all(window.parentWidget() is joined for window in shown)
    joined.setGeometry(180, 140, 1100, 440)
    qapp.processEvents()
    assert all(
        window.frameGeometry().top() == joined.frameGeometry().top()
        and window.frameGeometry().height() == joined.frameGeometry().height()
        for window in shown
    )
    transcripts.close()
    windows.close()
    desktop.close()


def test_two_joined_transcripts_fall_back_without_changing_preference(
    qapp: QApplication,
) -> None:
    keys = ["Browser A", "Browser B"]
    store = MemorySettingsStore({"apps": keys, "targets": ["en"]})
    areas = [Rect(-1200, 0, 1200, 800)]

    def make() -> tuple[DesktopApp, CaptionWindows, Transcripts]:
        desktop = DesktopApp(store, None, FakeAppList())
        windows = CaptionWindows(store, MIC, lambda: areas)
        transcripts = Transcripts(windows, store, areas=lambda: areas)
        wire_caption_windows(windows, desktop, lambda: None)
        wire_transcripts(transcripts, desktop)
        windows.set_captioned(
            [(keys[0], SourceId("joined-a")), (keys[1], SourceId("joined-b"))]
        )
        return desktop, windows, transcripts

    desktop, windows, transcripts = make()
    joined = windows.joined_window
    assert joined is not None
    joined.setGeometry(-1200, 100, 1200, 400)
    for key in keys:
        windows.windows[key].controls["transcript"].trigger()
    qapp.processEvents()
    assert all(transcripts.shown[key].parentWidget() is None for key in keys)
    centres = [transcripts.shown[key].frameGeometry().center().x() for key in keys]
    assert all(abs(center + 600) <= 4 for center in centres), centres
    assert transcripts.attached
    transcripts.save_now()
    assert store.values["transcript_attached"] is True
    transcripts.close()
    windows.close()
    desktop.close()

    areas[:] = [Rect(-2000, 0, 4000, 800)]
    desktop, windows, transcripts = make()
    assert transcripts.attached
    joined = windows.joined_window
    assert joined is not None
    joined.setGeometry(-1000, 100, 1000, 400)
    for key in keys:
        windows.windows[key].controls["transcript"].trigger()
    qapp.processEvents()
    assert all(transcripts.shown[key].parentWidget() is joined for key in keys)
    transcripts.close()
    windows.close()
    desktop.close()


@pytest.mark.parametrize("joined", [False, True], ids=["caption", "joined"])
@pytest.mark.parametrize("action", ["hide", "close"])
@pytest.mark.parametrize("popped_out", [False, True], ids=["attached", "popped-out"])
def test_owner_lifecycle_only_closes_or_hides_attached_transcripts(
    qapp: QApplication, joined: bool, action: str, popped_out: bool
) -> None:
    keys = ["Browser A", "Browser B"] if joined else [KEY]
    store = MemorySettingsStore({"apps": keys, "targets": ["en"]})
    areas = [Rect(0, 0, 3840, 1040)]
    desktop = DesktopApp(store, None, FakeAppList())
    windows = CaptionWindows(store, MIC, lambda: areas)
    transcripts = Transcripts(windows, store, areas=lambda: areas)
    wire_caption_windows(windows, desktop, lambda: None)
    wire_transcripts(transcripts, desktop)
    windows.set_captioned(
        [(key, SourceId(f"lifecycle-{number}")) for number, key in enumerate(keys)]
    )
    owner = windows.joined_window if joined else windows.windows[keys[0]]
    assert owner is not None
    owner.setGeometry(100, 100, 800, 400)
    windows.windows[keys[0]].controls["transcript"].trigger()
    shown = transcripts.shown[keys[0]]
    if popped_out:
        shown.attach.click()
    assert shown.isVisible()

    getattr(owner, action)()
    qapp.processEvents()
    assert shown.isVisible() is popped_out
    transcripts.close()
    windows.close()
    desktop.close()


def test_closing_the_caption_window_closes_its_attached_transcript(
    switched: tuple[DesktopApp, Transcripts], qapp: QApplication
) -> None:
    _, transcripts = switched
    caption = transcripts.windows.windows[KEY]
    caption.setGeometry(100, 100, 600, 400)
    caption.show()
    qapp.processEvents()
    caption.controls["transcript"].trigger()
    shown = transcripts.shown[KEY]
    caption.hide()
    qapp.processEvents()
    assert not shown.isVisible()


def test_the_tray_has_a_transcript_per_app_captioned(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    desktop, transcripts = switched
    menu = desktop.tray_menu
    entries = [a.menu() for a in menu.actions() if a.menu() is not None]
    # the tray's only menu: dictation's language menu is retired (1871)
    assert entries == [transcripts.menu]
    names = [a.text() for a in transcripts.menu.actions()]
    assert names == [KEY]
    transcripts.menu.actions()[0].trigger()
    assert transcripts.shown[KEY].isVisible()
    order = [a.text() for a in menu.actions()]
    assert order.index("Transcript") < order.index("Report a problem…")


def test_the_tray_and_a_transcript_take_the_apps_name_once_its_source_is_found(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    """At every start the windows open before capture finds the apps: the
    caption windows took the app's name then (141), but the tray's
    Transcript menu kept the file name ("vlc.exe") until a setting changed
    (polyglotic-hq 184)."""
    desktop, transcripts = switched
    transcripts.show(KEY)
    desktop.set_app_sources({APP_1: (KEY, "Browser")})
    assert [a.text() for a in transcripts.menu.actions()] == ["Browser"]
    shown = transcripts.shown[KEY]
    assert shown.label.name == "Browser"
    assert shown.windowTitle() == "Browser - Transcript"


def test_captions_reach_its_transcript_with_the_window_closed(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    desktop, transcripts = switched
    for update in finished_updates(3, source=APP_1):
        desktop.feed.apply(update)
    assert len(transcripts.transcripts[KEY].lines) == 3


def test_how_far_back_its_list_goes_is_the_settings(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    """Settings > App's Transcripts (polyglotic-hq 334): the newest 1,000
    lines until the learner chooses; chosen, every transcript lists that
    far back at once - its open window too."""
    desktop, transcripts = switched
    for update in finished_updates(1_030, source=APP_1):
        desktop.feed.apply(update)
    found = transcripts.transcripts[KEY]
    assert found.length is TranscriptLength.NEWEST
    assert len(found.lines) == 1_000
    transcripts.show(KEY)
    desktop.settings.update(transcript_length="session")
    assert transcripts.length is TranscriptLength.SESSION
    assert len(found.lines) == 1_030
    assert "1,030 lines" in transcripts.shown[KEY].foot.text()
    desktop.settings.update(transcript_length="newest")
    assert len(found.lines) == 1_000


class Asked:
    """Quit's question, answered as a test says: each time asked, what."""

    def __init__(self, *answers: QuitAnswer) -> None:
        self.answers = list(answers)
        self.asked: list[tuple[str, int]] = []

    def __call__(self, name: str, lines: int) -> QuitAnswer:
        self.asked.append((name, lines))
        return self.answers.pop(0)


@pytest.fixture
def lecture(
    switched: tuple[DesktopApp, Transcripts],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[tuple[DesktopApp, Transcripts, list[int]]]:
    """Three hours kept, 400 lines heard, Quit's exit and the save dialog
    stood in for: the file is `tmp_path / "lecture.txt"`."""
    desktop, transcripts = switched
    desktop.settings.update(transcript_length="three_hours")
    for update in finished_updates(400, source=APP_1):
        desktop.feed.apply(update)
    exits: list[int] = []
    monkeypatch.setattr(
        type(QApplication.instance()), "exit", lambda *a: exits.append(0)
    )
    saved = str(tmp_path / "lecture.txt")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (saved, ""))
    yield desktop, transcripts, exits


def test_quit_asks_to_save_a_long_transcript_and_saves_it(
    lecture: tuple[DesktopApp, Transcripts, list[int]], tmp_path: Path
) -> None:
    """polyglotic-hq 334 (the user's "presave before exit"): Quit asks once;
    Save... writes the whole session where the learner chose, then quits."""
    desktop, transcripts, exits = lecture
    asked = transcripts.ask = Asked(QuitAnswer(QuitChoice.SAVE))
    desktop.quit.trigger()
    assert asked.asked == [(KEY, 400)]
    saved = (tmp_path / "lecture.txt").read_text(encoding="utf-8")
    assert saved.count("My computer froze again,") >= 80
    assert exits == [0]
    assert not transcripts.transcripts[KEY].needs_saving()


def test_cancel_or_a_save_not_made_keeps_the_app_running(
    lecture: tuple[DesktopApp, Transcripts, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    desktop, transcripts, exits = lecture
    transcripts.ask = Asked(QuitAnswer(QuitChoice.CANCEL))
    desktop.quit.trigger()
    assert exits == []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    transcripts.ask = Asked(QuitAnswer(QuitChoice.SAVE))  # then the dialog's Cancel
    desktop.quit.trigger()
    assert exits == []
    transcripts.ask = Asked(QuitAnswer(QuitChoice.QUIT))
    desktop.quit.trigger()
    assert exits == [0]


def test_dont_ask_again_is_kept_in_the_settings(
    lecture: tuple[DesktopApp, Transcripts, list[int]],
) -> None:
    desktop, transcripts, exits = lecture
    transcripts.ask = Asked(QuitAnswer(QuitChoice.QUIT, never_again=True))
    desktop.quit.trigger()
    assert exits == [0]
    assert desktop.settings.value.transcript_ask_at_quit is False
    assert transcripts.ask_at_quit is False


def test_quit_asks_nothing_when_not_needed(
    lecture: tuple[DesktopApp, Transcripts, list[int]], tmp_path: Path
) -> None:
    """Not with the newest 1,000 lines kept (the default: as before 334),
    nor after the whole transcript was saved, nor with asking turned off."""
    desktop, transcripts, _ = lecture
    asked = transcripts.ask = Asked()
    desktop.settings.update(transcript_length="newest")
    assert desktop.may_quit()
    transcripts._quit_answered = False  # a fresh Quit
    desktop.settings.update(transcript_length="session", transcript_ask_at_quit=False)
    assert desktop.may_quit()
    transcripts._quit_answered = False
    desktop.settings.update(transcript_ask_at_quit=True)
    transcripts.show(KEY)
    transcripts.shown[KEY].save_to(tmp_path / "saved.txt")
    assert desktop.may_quit()
    assert asked.asked == []


def test_a_transcript_whose_app_isn_t_captioned_now_is_asked_about_too(
    lecture: tuple[DesktopApp, Transcripts, list[int]], tmp_path: Path
) -> None:
    """Its caption window closed, its transcript stays for the session (and
    closing asked nothing): Quit still asks, by the app's name, and saves
    it - its window made for the save."""
    desktop, transcripts, exits = lecture
    transcripts.windows.set_captioned([])
    assert KEY not in transcripts.windows.windows and KEY not in transcripts.shown
    asked = transcripts.ask = Asked(QuitAnswer(QuitChoice.SAVE))
    desktop.quit.trigger()
    assert asked.asked == [(KEY, 400)]
    assert (tmp_path / "lecture.txt").exists() and exits == [0]


def test_quit_s_question_offers_save_quit_or_cancel(qapp: QApplication) -> None:
    box = question("Discord", 3_400)
    try:
        roles = {box.buttonRole(b): b.text() for b in box.buttons()}
        assert roles == {
            QMessageBox.ButtonRole.AcceptRole: "Save…",
            QMessageBox.ButtonRole.DestructiveRole: "Quit without saving",
            QMessageBox.ButtonRole.RejectRole: "Cancel",
        }
        assert box.defaultButton().text() == "Save…"
        assert "Discord" in box.text() and "3,400 lines" in box.informativeText()
        check = box.checkBox()
        assert check is not None and check.text() == "Don't ask again"
    finally:
        box.deleteLater()


def test_its_commands_are_today_s(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    desktop, transcripts = switched
    transcripts.show(KEY)
    shown = transcripts.shown[KEY]
    follow_transcripts(transcripts)
    assert "timing" not in shown.buttons  # Instant only (DECISIONS #325)
    desktop.pause.setChecked(True)
    assert shown.notice.text() == "Paused"
    desktop.pause.setChecked(False)
    desktop.set_connection(ConnectionState.WAITING, 5.0)
    assert shown.notice.text() == "Reconnecting"


def test_its_rail_shows_the_session_s_panels(
    switched: tuple[DesktopApp, Transcripts],
) -> None:
    desktop, transcripts = switched
    transcripts.panels = Panels(desktop.settings, transcripts.windows)
    transcripts.show(KEY)
    shown = transcripts.shown[KEY]
    shown.animate = False
    shown.toggle_rail()
    languages, look = shown.rail.panels
    assert isinstance(languages, LanguagesPanel) and isinstance(look, LookPanel)
    languages.spoken.choose("zh")  # a change in the rail: today's setting
    assert desktop.settings.value.spoken_language == "zh"
    follow_transcripts(transcripts)  # the window theme, today's
    assert shown.theme == transcripts.theme
