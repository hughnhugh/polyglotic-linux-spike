"""Windows' frosted material (`platform.windows.backdrop`, polyglotic-hq 1105)
through a fake DWM: which Windows gets the system backdrop and which a plain
tint, what is set on the window, and that clearing puts it back exactly.
Pure Python: runs on any OS."""

import logging
from dataclasses import dataclass, field

import pytest

from polyglotic_desktop.platform.windows.backdrop import (
    DEFAULTS,
    DWMSBT_TRANSIENTWINDOW,
    DWMWA_BORDER_COLOR,
    DWMWA_COLOR_NONE,
    DWMWA_SYSTEMBACKDROP_TYPE,
    DWMWA_USE_IMMERSIVE_DARK_MODE,
    DWMWA_WINDOW_CORNER_PREFERENCE,
    DWMWCP_ROUND,
    PER_PIXEL,
    SYSTEM_BACKDROP_BUILD,
    WindowsBackdrop,
    WindowsSystem,
    offered_on,
)

HWND = 0x1A2B
E_INVALIDARG = 0x80070057
WINDOWS_11 = WindowsSystem(26200, workstation=True, transparency=True)  # 25H2


@dataclass
class FakeDwm:
    """DWM's state for each window: its attributes and its frame margin."""

    attributes: dict[int, dict[int, int]] = field(default_factory=dict)
    margins: dict[int, int] = field(default_factory=dict)
    calls: list[tuple[str, int, int]] = field(default_factory=list)
    refuse: int | None = None
    """An attribute DWM refuses to set (a failing call)."""

    def get_attribute(self, hwnd: int, attribute: int) -> int | None:
        return self.attributes.get(hwnd, {}).get(attribute, DEFAULTS[attribute])

    def set_attribute(self, hwnd: int, attribute: int, value: int) -> int:
        self.calls.append(("set", attribute, value))
        if attribute == self.refuse:
            return E_INVALIDARG
        self.attributes.setdefault(hwnd, {})[attribute] = value
        return 0

    def extend_frame(self, hwnd: int, margin: int) -> int:
        self.calls.append(("extend", -1, margin))
        self.margins[hwnd] = margin
        return 0

    def layering(self, hwnd: int) -> str:
        return PER_PIXEL  # as Qt makes a frameless, translucent window

    def window(self, hwnd: int) -> tuple[dict[int, int], int]:
        """Everything DWM holds for the window, defaults filled in."""
        return (
            {a: self.get_attribute(hwnd, a) or 0 for a in DEFAULTS},
            self.margins.get(hwnd, 0),
        )


def backdrop_on(system: WindowsSystem, dwm: FakeDwm) -> WindowsBackdrop:
    return WindowsBackdrop(lambda: system, lambda: dwm)


@pytest.mark.parametrize(
    ("system", "offered"),
    [
        (WINDOWS_11, True),
        (WindowsSystem(SYSTEM_BACKDROP_BUILD, True, True), True),  # 22H2, the first
        (WindowsSystem(22000, True, True), False),  # 21H2: no documented backdrop
        (WindowsSystem(19045, True, True), False),  # Windows 10 22H2 (gpubox)
        (WindowsSystem(20348, False, True), False),  # Server 2022 (GitHub's)
        (WindowsSystem(26100, False, True), False),  # Server 2025: a Server still
        (WindowsSystem(26200, True, False), False),  # Transparency effects off
    ],
)
def test_the_system_backdrop_only_where_windows_draws_it(
    system: WindowsSystem, offered: bool
) -> None:
    assert offered_on(system) is offered
    dwm = FakeDwm()
    backdrop = backdrop_on(system, dwm)
    assert backdrop.offered() is offered
    assert backdrop.frost(HWND, True, 12, (800, 260)) is offered
    if not offered:  # a plain tint: the window is never touched
        assert dwm.calls == []


def test_frosting_asks_for_desktop_acrylic_over_the_whole_window() -> None:
    dwm = FakeDwm()
    assert backdrop_on(WINDOWS_11, dwm).frost(HWND, True, 12, (800, 260))
    attributes, margin = dwm.window(HWND)
    assert attributes[DWMWA_SYSTEMBACKDROP_TYPE] == DWMSBT_TRANSIENTWINDOW
    assert attributes[DWMWA_USE_IMMERSIVE_DARK_MODE] == 1  # under a dark tint
    assert attributes[DWMWA_WINDOW_CORNER_PREFERENCE] == DWMWCP_ROUND
    assert attributes[DWMWA_BORDER_COLOR] == DWMWA_COLOR_NONE
    assert margin == -1


def test_a_light_tint_gets_the_light_material() -> None:
    dwm = FakeDwm()
    backdrop_on(WINDOWS_11, dwm).frost(HWND, False, 12, (800, 260))
    assert dwm.window(HWND)[0][DWMWA_USE_IMMERSIVE_DARK_MODE] == 0


def test_turning_frosted_off_puts_the_window_back_exactly() -> None:
    """Qt may have set the window's dark mode (a dark system): kept."""
    dwm = FakeDwm(attributes={HWND: {DWMWA_USE_IMMERSIVE_DARK_MODE: 1}})
    before = dwm.window(HWND)
    backdrop = backdrop_on(WINDOWS_11, dwm)
    backdrop.frost(HWND, False, 12, (800, 260))
    backdrop.frost(HWND, True, 12, (800, 260))  # the tint changed: dark now
    assert dwm.window(HWND) != before
    backdrop.clear(HWND)
    assert dwm.window(HWND) == before
    calls = len(dwm.calls)
    backdrop.clear(HWND)  # twice: nothing more
    assert len(dwm.calls) == calls


def test_asking_again_changes_nothing() -> None:
    """Every resize asks (KDE's region follows the size): Windows' is set once."""
    dwm = FakeDwm()
    backdrop = backdrop_on(WINDOWS_11, dwm)
    backdrop.frost(HWND, True, 12, (800, 260))
    sets = [c for c in dwm.calls if c[0] == "set"]
    for width in range(800, 900, 10):
        assert backdrop.frost(HWND, True, 12, (width, 260))
    assert [c for c in dwm.calls if c[0] == "set"] == sets


def test_a_handle_used_again_by_another_window_is_frosted_again() -> None:
    dwm = FakeDwm()
    backdrop = backdrop_on(WINDOWS_11, dwm)
    backdrop.frost(HWND, True, 12, (800, 260))
    dwm.attributes.pop(HWND)  # the window went; a new one has its handle
    dwm.margins.pop(HWND)
    assert backdrop.frost(HWND, True, 12, (800, 260))
    assert dwm.window(HWND)[0][DWMWA_SYSTEMBACKDROP_TYPE] == DWMSBT_TRANSIENTWINDOW


def test_a_refused_call_leaves_the_window_as_it_was() -> None:
    dwm = FakeDwm(refuse=DWMWA_SYSTEMBACKDROP_TYPE)
    before = dwm.window(HWND)
    assert not backdrop_on(WINDOWS_11, dwm).frost(HWND, True, 12, (800, 260))
    assert dwm.window(HWND) == before


def test_frosting_logs_why_for_the_preview(caplog: pytest.LogCaptureFixture) -> None:
    """One content-free line each time the material is asked for: each
    call's HRESULT and how the window is layered - so a plain tint in the
    founder's preview says why. A refused call is named with its code."""
    dwm = FakeDwm(refuse=DWMWA_SYSTEMBACKDROP_TYPE)
    with caplog.at_level(logging.INFO, "polyglotic_desktop.platform.windows.backdrop"):
        backdrop_on(WINDOWS_11, dwm).frost(HWND, True, 12, (800, 260))
    (line,) = [r.getMessage() for r in caplog.records]
    assert line == (
        "frosted: frame S_OK, dark S_OK, corners S_OK, border S_OK, "
        "backdrop 0x80070057; window layered, per-pixel alpha; Windows build 26200"
    )


def test_nothing_is_logged_where_frosted_is_a_plain_tint(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        backdrop_on(WindowsSystem(19045, True, True), FakeDwm()).frost(
            HWND, True, 12, (800, 260)
        )
    assert caplog.records == []


def test_windows_rounds_the_material_itself() -> None:
    """At its own radius, whatever is asked: the panel matches it (the
    tunable `caption_window.frosted_system_corner`, 8 px)."""
    assert backdrop_on(WINDOWS_11, FakeDwm()).rounds_corners()
