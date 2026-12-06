"""2406's journey (1663 U1, U2 and U6; the sandbox's floor, item 2): the
interface as `main` builds it (`new_interface` on a `DesktopApp` over a
`JsonSettingsStore`), offscreen, on an old settings file with every field
the Settings page and the caption window stopped reading set away from its
default. It loads without error, Settings shows exactly its eight rows,
each row changed once does what it says, the caption window draws the
frozen values (REMOVALS.md's F rows), and a save keeps every retired key
as it was (1663 section 1: nothing deleted, no value check narrowed).

The page's picture comes back in the JUnit report: run with
`-o junit_logging=system-out` and the PNG is base64 between the
`SETTINGS_PNG` markers (`remote_test.py` brings only the reports home)."""

import base64
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtWidgets import QApplication, QWidget
from tests.ui.fakes import FakeAppList

from polyglotic_desktop.adapters.json_settings import JsonSettingsStore
from polyglotic_desktop.core.history import KeepFor
from polyglotic_desktop.core.listening.sources import SourceId
from polyglotic_desktop.main import new_interface
from polyglotic_desktop.ui import theme
from polyglotic_desktop.ui.app import DesktopApp
from polyglotic_desktop.ui_next import audio_clips, style
from polyglotic_desktop.ui_next.settings_page import ROW_ORDER
from polyglotic_desktop.ui_next.views.caption_window import CaptionLook

PLAYER = SourceId("app-10")

RETIRED: dict[str, object] = {
    # the Look stack and its colour controls (U1): Margin draws for all three
    "theme": "glaze",
    "original_color": "#ffcc00",
    "translation_color": "#00ccff",
    "background_color": "#102030",
    "opacity": 0.55,
    "recommended_look_before": {
        "opacity": 0.9,
        "future_look": {"kept": [1, 2]},
    },
    "caption_lab": {
        "older": 0.75,
        "own_right": True,
        "own_tint": "#abcdef",
        "own_bar": False,
        "own_label": True,
        "future_lab": {"kept": [3, 4]},
    },
    "caption_font": "Noto Serif",
    "caption_faces": {"ja": "Noto Serif JP"},
    "text_scale": 1.3,
    # the F rows the caption window reads at their defaults now (U2)
    "show_language": False,
    "show_source": False,
    "fade_after": 30.0,
    "caption_arrival": "step",
    "pause_hidden_after": 60,
    "show_hidden_on_speech": False,
    "link_detail": "key",
    "link_line": "thick",
    "link_gap": "far",
    "reading_size": "medium",
    "reading_past": True,
    "respelling_past": False,
    "reading_colour": "link",
    "reading_custom_color": "#123456",
    "marks_in": "both",
    "caption_vibrance": 40,
    "caption_weight": 700,
    "caption_edge": "outline",
    "colour_links_by_word_class": True,
    "quiet_view": True,
    "quiet_words": ["load", "saved"],
    "marks_off": True,
    "common_words_only": False,
    "said_in_link_colours": False,
    "translation_in_link_colours": False,
    "curriculum_size": 20,
    # the Behaviour panel's transcript limits
    "transcript_length": "session",
    "transcript_ask_at_quit": False,
}
"""Every retired field 2406's rows and window stopped reading, each away
from its default and within its (unchanged) check."""

FROM_A_LATER_BUILD = {"a_later_builds_setting": {"kept": [1, 2]}}
"""A key this build doesn't know: `Settings` keeps it through a save."""


def png_of(widget: QWidget) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert widget.grab().save(buffer, "PNG")
    return bytes(data.data())


def test_an_old_file_meets_eight_rows_each_works_and_retired_keys_stay(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Recording shown, as once the founder's hide is lifted: all eight rows
    monkeypatch.setattr(audio_clips, "RECORDING_SHOWN", True)
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({**RETIRED, **FROM_A_LATER_BUILD}), encoding="utf-8", newline="\n"
    )
    store = JsonSettingsStore(path)
    desktop = DesktopApp(store, None, FakeAppList())
    interface = new_interface(desktop, store, None, per_app=True)
    try:
        # loads without error; typed retired values are now unknown fields
        value = desktop.settings.value
        typed = RETIRED.keys() - {"recommended_look_before"}
        for key in typed:
            expected = RETIRED[key]
            if isinstance(expected, list):
                expected = tuple(expected)
            assert getattr(value, key) == expected
        assert not hasattr(value, "recommended_look_before")
        interface.windows.set_captioned([("Video Player", PLAYER)])
        window = interface.windows.windows["Video Player"]
        # the look as `main.follow_settings` hands it over at the start
        look = interface.panels.look.value
        interface.windows.set_look(look)

        # U2: the caption window draws the frozen values, not the file's
        # (its opacity is its own cog's, seeded once from the old global by
        # `views.migration`: a window choice, kept)
        frozen = CaptionLook()
        assert look.opacity == frozen.opacity
        drawn = window.look
        assert (drawn.original, drawn.translation, drawn.background) == (
            frozen.original,
            frozen.translation,
            frozen.background,
        )
        assert (drawn.font, drawn.faces, drawn.edge, drawn.thickness) == (
            frozen.font,
            frozen.faces,
            frozen.edge,
            frozen.thickness,
        )
        assert (drawn.link_line, drawn.reading_size, drawn.marks_in) == (
            frozen.link_line,
            frozen.reading_size,
            frozen.marks_in,
        )
        assert drawn.arrival == frozen.arrival
        assert (drawn.show_language, drawn.show_source, drawn.fade_after) == (
            frozen.show_language,
            frozen.show_source,
            frozen.fade_after,
        )
        assert drawn.vibrance == frozen.vibrance
        assert drawn.pause_hidden_after == frozen.pause_hidden_after
        assert drawn.show_on_speech is True  # REMOVALS.md: on, whatever was saved
        assert drawn.curriculum_size == frozen.curriculum_size
        assert (drawn.reading_past, drawn.respelling_past) == (
            frozen.reading_past,
            frozen.respelling_past,
        )
        assert (drawn.reading_colour, drawn.reading_custom) == (
            frozen.reading_colour,
            frozen.reading_custom,
        )
        assert (drawn.said_in_link_colours, drawn.translation_in_link_colours) == (
            frozen.said_in_link_colours,
            frozen.translation_in_link_colours,
        )
        assert (drawn.link_detail, drawn.link_gap) == (
            frozen.link_detail,
            frozen.link_gap,
        )
        # Quiet selection and class-coloured links survive only as stored
        # legacy values: neither is a live caption projection or control.
        assert not hasattr(drawn, "quiet")
        assert not hasattr(drawn, "colour_links_by_word_class")
        assert "quiet" not in window.controls

        # Settings: exactly the eight rows, by object name, in order
        hub = interface.hub
        hub.window.resize(1100, 760)
        hub.window.show()
        hub.window.go_to("settings")
        qapp.processEvents()
        page = hub.settings
        assert page.isVisible()
        rows = [
            row
            for row in page.rows_box.findChildren(QWidget)
            if row.objectName().startswith("settings.row.") and row.isVisible()
        ]
        assert [r.objectName() for r in rows] == [
            f"settings.row.{key}" for key in ROW_ORDER
        ]
        assert len(rows) == 8
        for gone in ("settings.sections", "settings.search", "settings.presets"):
            assert page.findChild(QWidget, gone) is None, gone

        # App language: saved for the next start, the restart offered
        page.language_picker.setCurrentIndex(page.language_picker.findData("de"))
        assert desktop.settings.value.interface_language == "de"
        assert not page.language_restart.isHidden()
        # Light or dark: the app's windows in the light theme, at once
        assert hub.window.theme.dark
        page.window_theme.buttons[1].click()  # Light
        qapp.processEvents()
        assert desktop.settings.value.window_theme == "light"
        assert theme.current == "light" and not hub.window.theme.dark
        # App text size: every window's text a step up
        before = style.text_scale()
        page.text_size.buttons[3].click()  # Largest
        qapp.processEvents()
        assert desktop.settings.value.interface_text_size == "largest"
        assert style.text_scale() > before
        # Caption contrast: the caption window draws it at once
        page.caption_contrast.setValue(30)
        assert window.look.contrast == 30 and interface.windows.look.contrast == 30
        # Keyboard shortcuts: dictation off (main's wiring is `_start_and_run`'s)
        said: list[dict] = []
        page.dictation_changes.connect(said.append)
        was = page.dictation_on.switch.isChecked()
        page.dictation_on.switch.click()
        assert said == [{"dictation": not was}]
        # Keep sessions: History off, the choice is saved as it is
        week = next(
            i
            for i in range(page.keep_for.count())
            if page.keep_for.itemData(i) is KeepFor.DAYS_7
        )
        page.keep_for.setCurrentIndex(week)
        page.keep_for.activated.emit(week)
        assert desktop.settings.value.history_keep_for == 7
        # Recording mode: as `_start_and_run` wires it after `new_interface`
        clips = page.audio_clips
        clips.mode_chosen.connect(
            lambda mode: desktop.settings.update(audio_clip_mode=mode)
        )
        recent = clips.mode.findData("recent")
        clips.mode.setCurrentIndex(recent)
        clips.mode.activated.emit(recent)
        assert desktop.settings.value.audio_clip_mode == "recent"
        # Own-speech appearance: your speech no longer on the right
        assert window.look.lab.own_right
        page.own["own_right"].switch.click()
        assert not window.look.lab.own_right
        page.own["own_right"].switch.click()  # restore the filed active choice
        assert window.look.lab.own_right

        page.verticalScrollBar().setValue(0)
        qapp.processEvents()
        picture = png_of(page.rows_box)  # the whole column, all eight rows
        assert len(picture) > 1000
        print("SETTINGS_PNG_BEGIN")
        print(base64.b64encode(picture).decode("ascii"))
        print("SETTINGS_PNG_END")
    finally:
        style.use_app_text_size("normal")
        theme.apply("dark")
        interface.close()  # the look's change saved, as at quit
        desktop.close()
        store.flush()
        store.close()

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert {k: saved.get(k) for k in RETIRED} == RETIRED  # every retired key kept
    assert (
        saved["a_later_builds_setting"] == FROM_A_LATER_BUILD["a_later_builds_setting"]
    )
    assert saved["caption_contrast"] == 30
    assert saved["caption_lab"] == RETIRED["caption_lab"]
    assert saved["recommended_look_before"] == RETIRED["recommended_look_before"]
    assert "caption_lab_version" not in saved
    assert (saved["window_theme"], saved["interface_text_size"]) == ("light", "largest")
    assert (saved["history_keep_for"], saved["audio_clip_mode"]) == (7, "recent")
    assert saved["interface_language"] == "de"
    reopened = JsonSettingsStore(path)
    try:
        assert {key: reopened.load()[key] for key in RETIRED} == RETIRED
    finally:
        reopened.close()
