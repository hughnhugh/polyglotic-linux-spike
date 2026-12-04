"""0.2.0's Video rows (87 and 88, unit 1800): Video's subtitles are the caption
window in Video mode, built here from the Video preset's own settings and
proven through what it draws, the pointer and its hover bar.

Real windows, offscreen; made-up captions and a made-up Japanese pack (its
word split the real one, Sudachi small).
"""

import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tests.ui_next.test_furigana_shown import window as furigana_window
from tests.ui_next.test_watching_rows import (
    HEARD,
    NAMED,
    _grab,
    _hover_last_caption,
    _rows_on_screen,
    _shown_buttons,
    deleted,
    learner,
    pointer_put_back,
)

from polyglotic_desktop.core.listening.captions import Language
from polyglotic_desktop.main import caption_look
from polyglotic_desktop.ui import use_presets
from polyglotic_desktop.ui.learning import LearningTools
from polyglotic_desktop.ui.recorded_captions import clause, finished
from polyglotic_desktop.ui.settings import AppSettings
from polyglotic_desktop.ui_next.caption_window import CaptionWindow
from polyglotic_desktop.ui_next.glyphs import Glyph
from polyglotic_desktop.ui_next.line_actions import LineActionKey, actions, by_key
from polyglotic_desktop.ui_next.toast import hide_toast

__all__ = ["deleted", "learner", "pointer_put_back"]

Frame = tuple[tuple[int, str, int], ...]
"""What one paint shows: each subtitle's line key, its label and how many
reading lines it draws."""


def _video(
    learner: LearningTools, settings: AppSettings | None = None
) -> tuple[CaptionWindow, list[Frame], list[int]]:
    """The window as the Video preset makes it, the learner's pace readout
    asked for, with HEARD said into it on a clock the test moves. Each
    distinct frame its subtitles were drawn in, and the line keys in the
    order HEARD said them."""
    start = AppSettings() if settings is None else settings
    value = use_presets.chosen(start, use_presets.VIDEO)
    shown = furigana_window(learner, caption_look(value, own=("en",)))
    shown.setGeometry(0, 40, 780, 740)  # on the 800 x 800 test screen: in reach
    now = [time.monotonic()]
    shown.clock = lambda: now[0]
    shown.set_show_pace(True)  # Video has none, even asked for (row 87)
    shown.set_video(True)
    frames: list[Frame] = []

    def look() -> None:
        shown.canvas.repaint()
        frame = tuple(
            (
                line.key,
                line.label,
                sum(bool(row.above) + bool(row.below) for row in laid.rows),
            )
            for line, laid, _ in shown.canvas.placed
        )
        if frame and (not frames or frames[-1] != frame):
            frames.append(frame)

    for n, (language, said, meant) in enumerate(HEARD):
        shown.view.apply(
            finished(f"heard-{n}", clause(said, meant), language=Language(language))
        )
        shown.apply_changed(new_caption=True)
        QApplication.processEvents()
        look()
    for _ in range(60):  # a minute of reading: every subtitle has its turn
        now[0] += 1.0
        look()
    shown.leaveEvent(None)
    QApplication.processEvents()
    look()
    keys = [line.key for line in shown.view.lines]
    return shown, frames, keys


@pytest.mark.row(87)
def test_row87_video_at_rest_no_pace_label_on_change_one_reading_row(
    learner: LearningTools,
) -> None:
    """Row 87's clauses that hold: no pace readout even when asked for, one
    subtitle a frame, readings on Japanese and none on Spanish. The label at
    a change is its own test below (a strict xfail)."""
    shown, frames, keys = _video(learner)
    language = {key: said[0] for key, said in zip(keys, HEARD, strict=True)}

    assert not shown.pace.isVisible()  # asked for, and still none in Video
    assert shown.preset_menu.video_lines_shown == 1
    assert frames and all(len(frame) == 1 for frame in frames), frames
    drawn = {
        key: (label, readings) for frame in frames for key, label, readings in frame
    }
    assert any(language[key] == "ja" for key in drawn), drawn
    for key, (_, readings) in drawn.items():
        assert bool(readings) == (language[key] == "ja"), drawn


@pytest.mark.row(87)
@pytest.mark.xfail(
    strict=True,
    reason=(
        "row 87 (1938): turning show_language on in the Video preset also "
        "turns show_time on (caption_window.py LineDisplay: show_time = "
        "show_source or show_language), a time over every subtitle, and the "
        "labels name the language on the first caption (views/captions.py "
        "Labels.of); both are outside 1938's lease, so the preset is unchanged"
    ),
)
def test_row87_video_labels_only_the_subtitle_where_the_language_changes(
    learner: LearningTools,
) -> None:
    """Row 87's label clause: the language is named on the first Japanese
    subtitle (the first Spanish one is the window's first line) and nowhere
    else."""
    _, frames, keys = _video(learner)
    drawn = {
        key: (label, readings) for frame in frames for key, label, readings in frame
    }
    first_japanese = keys[2]
    for key, (label, _) in drawn.items():
        named = [code for code, name in NAMED.items() if name in label]
        assert named == (["ja"] if key == first_japanese else []), drawn


@pytest.mark.row(88)
def test_row88_video_hover_shows_the_three_actions_and_no_subtitle_moves(
    learner: LearningTools, qapp: QApplication
) -> None:
    shown, _, _ = _video(learner)
    before = _rows_on_screen(shown)
    assert len(before) == 1  # Video's one subtitle line
    assert not shown.line_actions.isVisible()  # no bar at rest

    _hover_last_caption(shown, qapp)

    assert shown.line_actions.isVisible()  # the bar appears on hover
    declared = actions()
    three = (LineActionKey.SAVE, LineActionKey.LISTEN, LineActionKey.COPY)
    buttons = {
        LineActionKey.SAVE: shown.line_save_button,
        LineActionKey.LISTEN: shown.line_listen_button,
        LineActionKey.COPY: shown.line_copy_button,
    }
    assert _shown_buttons(shown) == [buttons[key] for key in three]
    for key in three:
        bound = by_key(declared, key).shortcut.toString(
            QKeySequence.SequenceFormat.NativeText
        )
        assert f"({bound})" in buttons[key].toolTip(), buttons[key].toolTip()
    assert _rows_on_screen(shown) == before  # no subtitle moves


def _leave(shown: CaptionWindow, qapp: QApplication) -> None:
    QTest.mouseMove(shown, QPoint(2, 2))
    shown.leaveEvent(None)
    shown.canvas.repaint()
    qapp.processEvents()


@pytest.mark.row(88)
def test_row88_a_saved_subtitle_keeps_its_bookmark(
    learner: LearningTools, qapp: QApplication
) -> None:
    shown, _, _ = _video(learner)
    _hover_last_caption(shown, qapp)
    line = shown.canvas.placed[-1][0]
    bar = shown.line_actions.geometry()
    _leave(shown, qapp)
    unsaved = _grab(shown, bar)

    _hover_last_caption(shown, qapp)
    QTest.mouseClick(shown.line_save_button, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert shown._saved_line(line.key)
    assert shown._line_save_glyph() is Glyph.SAVE_FILLED  # filled on the bar
    hide_toast()
    _leave(shown, qapp)

    assert shown.hovered_line is None
    # Where the bar's filled bookmark was, something is still drawn.
    assert _grab(shown, bar) != unsaved


@pytest.mark.row(87)
def test_row87_a_learners_own_show_language_in_video_is_kept(
    learner: LearningTools,
) -> None:
    """1938: a learner who turned "Show the language" off in Video, as their
    settings file has it, still sees no language named on any subtitle."""
    stored = AppSettings().to_stored()
    stored["preset_values"] = {use_presets.VIDEO: {"show_language": False}}
    settings = AppSettings.from_stored(stored)
    assert settings.preset_values[use_presets.VIDEO] == {"show_language": False}
    _, frames, _ = _video(learner, settings)
    labels = [label for frame in frames for _, label, _ in frame]
    assert labels, frames
    assert not any(name in label for label in labels for name in NAMED.values())
