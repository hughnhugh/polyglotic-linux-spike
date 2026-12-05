"""The platform seam around Windows' native caption-window move loop."""

import ctypes
import gc
import weakref
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import Qt

from polyglotic_desktop.ui_next import system_move
from polyglotic_desktop.ui_next.above_all import CAPTION_WINDOW_FLAGS
from polyglotic_desktop.ui_next.system_move import (
    WM_EXITSIZEMOVE,
    WM_MOVING,
    NativeMessage,
    NativeRect,
    NativeScreen,
    SystemMove,
    SystemMoveMixin,
    handle_native_move,
    native_adjusted_move,
)
from polyglotic_desktop.ui_next.views.placement import Preset, Rect


def test_caption_window_styles_disable_windows_edge_maximise_and_tile() -> None:
    assert CAPTION_WINDOW_FLAGS & Qt.WindowType.FramelessWindowHint
    assert not CAPTION_WINDOW_FLAGS & Qt.WindowType.WindowMaximizeButtonHint


def test_wm_moving_adjusts_the_proposed_rect_and_reports_its_snap() -> None:
    area = Rect(0, 0, 1920, 1040)
    proposed = NativeRect(483, 653, 1443, 953)  # near bottom centre
    message = NativeMessage(None, WM_MOVING, 0, ctypes.addressof(proposed))
    presets: list[Preset] = []
    assert handle_native_move(
        ctypes.addressof(message),
        lambda: [NativeScreen(Rect(0, 0, 1920, 1080), area, 1.0)],
        presets.append,
        lambda: None,
    )
    assert (proposed.left, proposed.top, proposed.right, proposed.bottom) == (
        480,
        650,
        1440,
        950,
    )
    assert presets == [Preset.BOTTOM_CENTRE]


def test_wm_exitsizemove_finishes_once_without_consuming_the_message() -> None:
    message = NativeMessage(None, WM_EXITSIZEMOVE, 0, 0)
    finished: list[None] = []
    assert not handle_native_move(
        ctypes.addressof(message),
        list,
        lambda _preset: None,
        lambda: finished.append(None),
    )
    assert finished == [None]


def test_a_move_reads_the_message_pointer_qt_hands_it() -> None:
    """Qt's `nativeEvent` gets a shiboken VoidPtr, which `ctypes.cast` refused
    on every message of a move in 0.1.15-preview.7 (1426)."""
    area = Rect(0, 0, 1920, 1040)
    proposed = NativeRect(483, 653, 1443, 953)
    moving = NativeMessage(None, WM_MOVING, 0, ctypes.addressof(proposed))
    presets: list[Preset] = []
    assert handle_native_move(
        shiboken6.VoidPtr(ctypes.addressof(moving)),
        lambda: [NativeScreen(Rect(0, 0, 1920, 1080), area, 1.0)],
        presets.append,
        lambda: None,
    )
    assert presets == [Preset.BOTTOM_CENTRE]
    ended = NativeMessage(None, WM_EXITSIZEMOVE, 0, 0)
    finished: list[None] = []
    assert not handle_native_move(
        shiboken6.VoidPtr(ctypes.addressof(ended)),
        list,
        lambda _preset: None,
        lambda: finished.append(None),
    )
    assert finished == [None]


class _Base:
    def nativeEvent(self, _event_type: Any, _message: Any) -> tuple[bool, int]:
        return False, 0


class _Window(SystemMoveMixin, _Base):
    """A window with the mixin's state and dispatch, and a joined release."""

    columns: tuple[()] = ()

    def __init__(self) -> None:
        self.released = 0

    def release(self) -> None:
        self.released += 1


def test_a_windows_move_state_never_keeps_the_window_alive() -> None:
    """A dropped caption window is freed at once, never left to the cycle
    collector, which may run on any thread (1426)."""
    window = _Window()
    move = window._system_move
    assert move.window is window
    assert window not in gc.get_referents(move)
    gone = weakref.ref(window)
    collecting = gc.isenabled()
    gc.disable()
    try:
        del window
        assert gone() is None
    finally:
        if collecting:
            gc.enable()


def test_a_native_message_before_a_move_makes_no_state() -> None:
    """An early message (before `columns` exists) never fixes `joined` (1426)."""
    window = _Window()
    assert window.nativeEvent(b"windows_generic_MSG", 0) == (False, 0)
    assert "_native_system_move" not in window.__dict__


def test_a_failing_native_message_ends_the_move_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A message the move can't read ends the move, rather than raising on
    every message after it (1426)."""

    def refuse(*_args: Any) -> bool:
        raise ctypes.ArgumentError("unreadable message")

    monkeypatch.setattr(system_move, "handle_native_move", refuse)
    window = _Window()
    move: SystemMove = window._system_move
    move.moving = True
    assert window.nativeEvent(b"windows_generic_MSG", 1) == (False, 0)
    assert not move.moving
    assert window.released == 1
    assert window.nativeEvent(b"windows_generic_MSG", 1) == (False, 0)
    assert window.released == 1


@pytest.mark.parametrize("dpr", [1.0, 1.25, 1.5, 2.0])
def test_native_move_uses_the_primary_screens_scale(dpr: float) -> None:
    screen = NativeScreen(Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), dpr)
    width, height = round(960 * dpr), round(300 * dpr)

    kept, kept_preset = native_adjusted_move(
        Rect(round(1500 * dpr), 200, width, height), [screen]
    )
    snapped, snapped_preset = native_adjusted_move(
        Rect(round(483 * dpr), round(653 * dpr), width, height), [screen]
    )

    assert kept.right == round(1920 * dpr)
    assert kept_preset is Preset.CUSTOM
    assert snapped == Rect(round(480 * dpr), round(650 * dpr), width, height)
    assert snapped_preset is Preset.BOTTOM_CENTRE


def test_native_move_uses_the_scale_at_a_second_screens_native_origin() -> None:
    screens = [
        NativeScreen(Rect(0, 0, 2560, 1440), Rect(0, 0, 2560, 1400), 1.0),
        NativeScreen(Rect(2560, 0, 1920, 1080), Rect(2560, 0, 1920, 1040), 1.5),
    ]
    width, height = 1440, 450

    kept, _preset = native_adjusted_move(Rect(4100, 300, width, height), screens)
    snapped, preset = native_adjusted_move(Rect(3284, 980, width, height), screens)

    assert kept.right == 5440
    assert snapped == Rect(3280, 975, width, height)
    assert preset is Preset.BOTTOM_CENTRE


@pytest.mark.parametrize("dpr", [1.0, 1.25, 1.5, 2.0])
def test_native_move_coordinate_round_trip_is_within_one_pixel(dpr: float) -> None:
    screen = NativeScreen(
        Rect(2560, -900, 1920, 1080), Rect(2560, -900, 1920, 1040), dpr
    )
    proposed = Rect(3001, -713, 1001, 317)

    converted, _preset = native_adjusted_move(proposed, [screen])

    assert abs(converted.x - proposed.x) <= 1
    assert abs(converted.y - proposed.y) <= 1
    assert abs(converted.width - proposed.width) <= 1
    assert abs(converted.height - proposed.height) <= 1
