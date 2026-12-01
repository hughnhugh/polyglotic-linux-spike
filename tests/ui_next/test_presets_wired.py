"""Presets wired in `main` (polyglotic-hq 556): the menu the windows and
Settings show, made from the settings; a preset picked from the bar saves
the look's change waiting into the one before, and the windows follow -
my speech, Video's subtitles, the original only."""

import time
from collections.abc import Iterator
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tests.ui.fakes import MemorySettingsStore

from polyglotic_desktop.core.listening.display import LongLines
from polyglotic_desktop.main import (
    Panels,
    caption_look,
    follow_presets,
    lines_changes,
    preset_menu,
)
from polyglotic_desktop.ui import use_presets
from polyglotic_desktop.ui.recorded_captions import APP, MIC
from polyglotic_desktop.ui.settings import AppSettings, Settings
from polyglotic_desktop.ui_next import fonts
from polyglotic_desktop.ui_next.caption_windows import (
    SUBTITLES_SAID_SEC,
    CaptionWindows,
)
from polyglotic_desktop.ui_next.views.placement import Rect
from polyglotic_desktop.ui_next.views.preset_menu import Show


def areas() -> list[Rect]:
    return [Rect(0, 0, 1920, 1040)]


@pytest.fixture
def wired(qapp: QApplication) -> Iterator[tuple[Settings, CaptionWindows, Panels]]:
    settings = Settings(MemorySettingsStore({}))
    windows = CaptionWindows(None, MIC, areas)
    windows.set_captioned([("Discord.exe", APP)])
    panels = Panels(settings, windows)
    settings.changed.connect(lambda: follow_presets(windows, settings.value))
    windows.long_lines_wanted.connect(panels.set_long_lines)
    windows.preset_step.connect(panels.preset_step)
    yield settings, windows, panels
    windows.close()


def test_the_menu_names_every_preset_and_what_shows() -> None:
    value = use_presets.added(AppSettings(), "Anime nights")
    value = replace(value, show_translation=False)
    menu = preset_menu(value, caption_look(value))
    assert [i.key for i in menu.items] == [
        "everyday",
        "conversation",
        "video",
        "learning",
        "own1",
    ]
    assert menu.name == "Anime nights" and menu.chosen_own
    assert menu.show is Show.ORIGINAL and menu.links


def test_show_is_two_settings() -> None:
    assert lines_changes(Show.TRANSLATION) == {
        "show_original": False,
        "show_translation": True,
    }
    assert lines_changes(Show.ORIGINAL) == {
        "show_original": True,
        "show_translation": False,
    }


def test_conversation_from_the_bar_turns_my_speech_on_everywhere(
    wired: tuple[Settings, CaptionWindows, Panels],
) -> None:
    settings, windows, panels = wired
    assert not windows.show_mic_anywhere
    panels.choose_preset("conversation")
    assert settings.value.preset == "conversation" and settings.value.my_speech
    assert windows.show_mic_anywhere
    assert windows.preset_menu.chosen == "conversation"  # the chip follows


def test_new_windows_follow_conversation_and_video_own_speech_defaults(
    wired: tuple[Settings, CaptionWindows, Panels],
) -> None:
    """651: newly opened windows start with own speech on in Conversation,
    off in Video, and explicit per-window choices are kept."""
    from polyglotic_desktop.core.listening.sources import SourceId

    _settings, windows, panels = wired
    zoom = SourceId("app-zoom")
    vlc = SourceId("app-vlc")

    panels.choose_preset("conversation")
    windows.set_captioned([("Discord.exe", APP), ("Zoom.exe", zoom)])
    assert windows.windows["Zoom.exe"].choices.show_mic is True
    # Explicit choice off is kept when reopened
    windows.windows["Zoom.exe"].set_show_mic(False)
    windows.set_captioned([("Discord.exe", APP)])
    windows.set_captioned([("Discord.exe", APP), ("Zoom.exe", zoom)])
    assert windows.windows["Zoom.exe"].choices.show_mic is False

    panels.choose_preset("video")
    windows.set_captioned([("Discord.exe", APP), ("VLC.exe", vlc)])
    assert windows.windows["VLC.exe"].choices.show_mic is False
    # Explicit choice on is kept when reopened
    windows.windows["VLC.exe"].set_show_mic(True)
    windows.set_captioned([("Discord.exe", APP)])
    windows.set_captioned([("Discord.exe", APP), ("VLC.exe", vlc)])
    assert windows.windows["VLC.exe"].choices.show_mic is True


def said(windows: CaptionWindows) -> str | None:
    window = windows.windows["Discord.exe"]
    return window.notices.showing(time.monotonic())[1]


def test_video_from_the_bar_makes_subtitles_and_back_saying_so_briefly(
    wired: tuple[Settings, CaptionWindows, Panels],
) -> None:
    settings, windows, panels = wired
    panels.choose_preset("video")
    assert windows.subtitles == (settings.value.subtitle_size, 0.8)
    assert said(windows) == "Subtitles: along the bottom of the screen"
    later = time.monotonic() + SUBTITLES_SAID_SEC + 0.1  # gone, not left on a film
    assert windows.windows["Discord.exe"].notices.showing(later)[1] is None
    panels.choose_preset("everyday")
    assert windows.subtitles is None
    assert said(windows) == "Back where you put it"


def test_a_start_on_video_moves_the_windows_saying_nothing(
    qapp: QApplication,
) -> None:
    settings = Settings(MemorySettingsStore({}))
    settings.change(use_presets.chosen(settings.value, "video"))
    windows = CaptionWindows(None, MIC, areas)
    try:
        windows.set_captioned([("Discord.exe", APP)])
        follow_presets(windows, settings.value)  # as the app starts
        assert windows.subtitles is not None
        assert said(windows) is None
    finally:
        windows.close()


def test_a_look_change_waiting_is_the_preset_befores_to_undo(
    wired: tuple[Settings, CaptionWindows, Panels],
) -> None:
    settings, _windows, panels = wired
    panels.look.set_show_source(False)  # waits to settle
    panels.choose_preset("video")
    assert "everyday" not in settings.value.preset_values  # not saved (587)
    panels.undo_preset()
    assert settings.value.preset == "everyday" and not settings.value.show_source
    assert use_presets.edits(settings.value) == ("show_source",)


@pytest.mark.parametrize("preset", use_presets.ORDER)
def test_restoring_a_builtin_clears_legacy_cjk_and_arabic_faces(
    wired: tuple[Settings, CaptionWindows, Panels], preset: str
) -> None:
    settings, _windows, panels = wired
    script_codes = ("zh", "zh-hant", "yue", "ja", "ko", "ar", "fa", "ur")
    settings.update(
        caption_faces={
            **dict.fromkeys(script_codes, "Ma Shan Zheng Captions"),
            "en": "PT Sans",
        }
    )

    panels.presets.reset(preset)

    assert settings.value.caption_faces == {"en": "PT Sans"}
    look = caption_look(settings.value)
    chosen = dict(look.faces)
    for code in script_codes:
        assert code not in chosen
        assert not fonts.brushed(fonts.caption_families(code, chosen.get(code))[0])

    panels.undo_preset()
    assert settings.value.caption_faces["zh"] == "Ma Shan Zheng Captions"


def test_an_explicit_brush_face_survives_preset_steps_other_than_restore(
    wired: tuple[Settings, CaptionWindows, Panels],
) -> None:
    settings, _windows, panels = wired
    settings.update(caption_faces={"zh": "Ma Shan Zheng Captions"})

    panels.choose_preset("video")
    panels.save_preset()
    panels.discard_preset()

    assert settings.value.caption_faces == {"zh": "Ma Shan Zheng Captions"}
    assert fonts.brushed(dict(caption_look(settings.value).faces)["zh"])


def test_original_only_from_the_bar_is_every_windows(
    wired: tuple[Settings, CaptionWindows, Panels],
) -> None:
    settings, windows, panels = wired
    panels.set_lines("original")
    assert not settings.value.show_translation
    assert windows.original_only and windows.targets()[APP] == ()
    assert use_presets.edits(settings.value) == ()
    assert settings.value.preset_values[settings.value.preset] == {
        "show_translation": False,
    }


def test_long_lines_round_trips_through_the_gear_and_undo(
    wired: tuple[Settings, CaptionWindows, Panels],
) -> None:
    settings, windows, panels = wired
    window = windows.windows["Discord.exe"]
    window.toggle_settings()
    popover = window.popover
    assert popover is not None
    before = settings.value

    assert [popover.long_lines_choices.item(i).text() for i in range(2)] == [
        "Grouped",
        "Display new lines",
    ]
    for old, new in (
        ("carry", LongLines.GROUPED),
        ("ellipsis", LongLines.DISPLAY_NEW_LINES),
    ):
        migrated = AppSettings.from_stored(
            {
                "long_lines": old,
                "preset_values": {"video": {"long_lines": old}},
            }
        )
        assert (
            migrated.long_lines == migrated.preset_values["video"]["long_lines"] == new
        )

    def pick(row: int) -> None:
        popover.long_lines.click()
        choices = popover.long_lines_choices
        assert choices.isVisible()
        at = choices.visualItemRect(choices.item(row)).center()
        QTest.mouseClick(choices.viewport(), Qt.MouseButton.LeftButton, pos=at)

    assert (
        before.long_lines == AppSettings.from_stored({}).long_lines == LongLines.GROUPED
    )
    assert not window.canvas.engine.style.paired_lines
    pick(1)
    changed = settings.value
    assert changed.long_lines == LongLines.DISPLAY_NEW_LINES
    assert (
        changed.preset_values[changed.preset]["long_lines"]
        == LongLines.DISPLAY_NEW_LINES
    )
    assert window.canvas.engine.style.paired_lines
    reloaded = AppSettings.from_stored(changed.to_stored())
    assert reloaded.long_lines == changed.long_lines
    assert reloaded.preset_values == changed.preset_values
    assert use_presets.usage(changed) == use_presets.usage(before)

    # The settings sweep opens the same list, then puts back the selected row.
    pick(0)
    assert settings.value.long_lines == before.long_lines
    assert settings.value.preset_values == before.preset_values
    assert not window.canvas.engine.style.paired_lines
    assert 'href="undo"' in window.notice.text()
    window.notice.linkActivated.emit("undo")
    assert settings.value.long_lines == changed.long_lines
    assert window.canvas.engine.style.paired_lines

    panels.choose_preset("video")
    assert window.video_enabled and window.canvas.engine.style.paired_lines
    pick(0)
    assert not window.canvas.engine.style.paired_lines
    assert settings.value.long_lines == LongLines.GROUPED
    assert 'href="undo"' in window.notice.text()
    window.notice.linkActivated.emit("undo")
    assert window.video_enabled and window.canvas.engine.style.paired_lines
