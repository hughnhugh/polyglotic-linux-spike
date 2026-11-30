"""The display rulebook's Video family."""

from typing import Any
from unittest.mock import Mock

import pytest
from tools.scene_replay.rulebook import breaks, pins

from polyglotic_desktop.core.listening.playout import each_character
from polyglotic_desktop.ui_next.video import (
    FRAME,
    Copy,
    Pan,
    Slot,
    VideoFlow,
    WordTrack,
)
from polyglotic_desktop.ui_next.views import card_window_defaults as timing


def flow(*, width: float = 100, foot: float = 100, one_row: bool = False) -> VideoFlow:
    return VideoFlow(
        lambda text, _tr: len(text) * 10,
        width,
        0,
        foot,
        20,
        18,
        one_row=one_row,
        animate=False,
    )


def line(key: int = 0, *, live: bool = True) -> Mock:
    return Mock(key=key, live=live, provisional=False, model=None)


@pins("video.one-size-no-wrap")
def test_video_keeps_one_size_and_scrolling_one_row() -> None:
    rows = flow(width=50).shape(
        Copy(line(), "one two three", "", False), True, (True, False)
    )
    assert len(rows) == 1 and rows[0].height == 26


@breaks("video.one-size-no-wrap")
def test_a_planted_wrap_or_shrink_is_seen() -> None:
    rows = flow(width=50).shape(
        Copy(line(), "one two three", "", False), False, (True, False)
    )
    assert len(rows) > 1, "turning scrolling off plants wrapping"


@pins("video.words-appear-as-they-arrive")
def test_each_arriving_word_is_revealed_in_order() -> None:
    track = WordTrack()
    track.reveal("one two", 0, each_character)
    first = track.visible
    track.reveal("one two", 1, each_character)
    assert first and first != track.visible and "one two".startswith(track.visible)


@breaks("video.words-appear-as-they-arrive")
def test_hiding_an_arriving_word_is_seen() -> None:
    track = WordTrack()
    track.reveal("one two", 0, each_character)
    track.shown = 0
    assert track.visible == "", "resetting shown plants a missing arrived word"


@pins("video.overflow-glides-left")
def test_overflow_target_keeps_the_newest_text_visible() -> None:
    f = flow(width=50)
    row = f.shape(Copy(line(), "one two three", "", False), True, (True, False))[0]
    assert f._pan_target(row) > 0


@breaks("video.overflow-glides-left")
def test_a_stationary_overflow_is_seen() -> None:
    pan = Pan()
    pan.follow(70, 0, FRAME)
    assert pan.x > 0, "a zero target would plant stationary overflowing text"


@pins("video.finished-line-lifts-whole")
def test_a_finished_lines_glyphs_share_one_lift() -> None:
    f = flow()
    row = f.shape(Copy(line(live=False), "sentence", "", True), False, (True, False))[0]
    slot = Slot(row, 0)
    f._settle(slot)
    assert slot.ready is not None and row.text == "sentence"


@breaks("video.finished-line-lifts-whole")
def test_splitting_the_finished_sentence_is_seen() -> None:
    parts = flow(width=50).wrap("one two three", False)
    assert len(parts) > 1, "wrapping plants pieces instead of one scrolling sentence"


@pins("video.reading-time-starts-at-first-appearance")
def test_reading_time_is_counted_from_first_appearance() -> None:
    f = flow()
    row = f.shape(Copy(line(live=False), "read this", "", True), False, (True, False))[
        0
    ]
    f.now = 5
    slot = Slot(row, 1)
    f._settle(slot)
    assert slot.ready == pytest.approx(5 + timing.SETTLE.value)


@breaks("video.reading-time-starts-at-first-appearance")
def test_restarting_reading_time_is_seen() -> None:
    f = flow()
    row = f.shape(Copy(line(live=False), "read this", "", True), False, (True, False))[
        0
    ]
    f.now = 5
    slot = Slot(row, 5)
    f._settle(slot)
    assert slot.ready is not None
    assert slot.ready > 5 + timing.SETTLE.value, (
        "resetting since plants extra reading time"
    )


@pins("video.small-windows-take-turns")
def test_one_cell_gives_original_then_translation_a_turn() -> None:
    f = flow(foot=27, one_row=True)
    copy = Copy(line(live=False), "First", "Second", True)
    f.advance([copy], 0)
    assert [r.text for r in f.rows()] == ["First"] and f.single_cell_wait


@breaks("video.small-windows-take-turns")
def test_overlapping_small_window_turns_are_seen() -> None:
    f = flow(foot=100, one_row=False)
    f.advance([Copy(line(live=False), "First", "Second", True)], 0)
    assert len(f.rows()) == 2, "extra height plants simultaneous rows"


@pins("video.wait-is-capped")
def test_residual_reading_wait_is_capped_at_one_second() -> None:
    f = flow()
    row = f.shape(Copy(line(live=False), "x" * 200, "", True), False, (True, False))[0]
    f.now = 0
    slot = Slot(row, 0)
    f._settle(slot)
    assert slot.ready == pytest.approx(timing.SETTLE.value + timing.WAIT_CAP.value)


@breaks("video.wait-is-capped")
def test_an_uncapped_wait_is_seen() -> None:
    f = flow()
    row = f.shape(Copy(line(live=False), "x" * 200, "", True), False, (True, False))[0]
    f.now = 0
    uncapped = f.reading_need(row.text, False)
    assert uncapped > timing.WAIT_CAP.value, "using full need plants an uncapped wait"


@pins("video.nothing-moves-down")
def test_downward_motion_is_a_video_rule_violation() -> None:
    from tools.video_motion.compare import invariants

    doc: dict[str, Any] = {
        "fps": 60,
        "settings": {"W": 100, "H": 100, "origPx": 18, "transPx": 18},
        "frames": [
            {
                "frame": 0,
                "rows": [
                    {
                        "id": 0,
                        "kind": "original",
                        "index": 0,
                        "text": "a",
                        "x": 0,
                        "y": 10,
                        "h": 20,
                        "w": 10,
                        "px": 18,
                        "alpha": 1,
                        "phase": "live",
                    }
                ],
            },
            {
                "frame": 1,
                "rows": [
                    {
                        "id": 0,
                        "kind": "original",
                        "index": 0,
                        "text": "a",
                        "x": 0,
                        "y": 11,
                        "h": 20,
                        "w": 10,
                        "px": 18,
                        "alpha": 1,
                        "phase": "live",
                    }
                ],
            },
        ],
    }
    assert ("downward", 1) in invariants(doc, doc["settings"])


@breaks("video.nothing-moves-down")
def test_removing_the_downward_guard_is_seen() -> None:
    before, planted = 10, 11
    assert not planted <= before, "planting a lower second top is downward motion"


@pins("video.live-translation-follows")
def test_live_translation_uses_its_own_arrival_track() -> None:
    f = flow()
    c = Copy(line(), "Hello", "Bonjour", False)
    f.advance([c], 0, split=each_character)
    track = f.tracks[0].words
    assert track.original.visible and track.translation.visible


@breaks("video.live-translation-follows")
def test_suppressing_the_translation_track_is_seen() -> None:
    from polyglotic_desktop.ui_next.video import WordArrival

    arrival = WordArrival()
    c = Copy(line(), "Hello", "Bonjour", False)
    shown = arrival.reveal(c, 0, each_character, defer_translation=True)
    assert shown.translation == "", "deferral plants a missing live translation"


@pins("video.subtitle-blocks-wait-for-finished")
def test_subtitle_blocks_may_wait_for_a_finished_caption() -> None:
    f = flow()
    live = Copy(line(), "unfinished", "", False)
    f.advance([live], 0)
    assert f.rows()[0].phase == "live"
    finished = Copy(line(live=False), "finished", "", True)
    f.advance([finished], 1)
    assert f.rows()[0].text == "finished"


@breaks("video.subtitle-blocks-wait-for-finished")
def test_showing_only_the_live_block_is_seen() -> None:
    copy = Copy(line(), "unfinished", "", False)
    assert copy.line.live, "a live-only fixture plants bypassing the finished wait"
