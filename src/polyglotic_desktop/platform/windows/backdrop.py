"""Windows 11's frosted material behind a caption window or its menus: the
system backdrop (`ports.system.WindowBackdrop`, polyglotic-hq 1105).

- **Windows 11 2022 Update (build 22621) and later:** the documented
  `DwmSetWindowAttribute(DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_TRANSIENTWINDOW)`
  - Desktop Acrylic, the material Windows gives its own flyouts - over the
  whole window, with its frame extended into the window
  (`DwmExtendFrameIntoClientArea`, all -1) so the compositor draws it
  there. The window stays the layered window Qt makes a frameless,
  translucent one (its per-pixel alpha, the fade, click-through): a
  layered window still shows a backdrop (polyglotic-hq 1105's sources).
  Dark mode follows the tint (`DWMWA_USE_IMMERSIVE_DARK_MODE`), so the
  material under a dark panel is the dark one; the corners are Windows'
  round ones and the 1 px system border is off.
- **Everything else is a plain tint** (`offered` False): Windows 10 and
  Windows 11 before 22621, whose only blur is the undocumented
  `SetWindowCompositionAttribute` accent (its acrylic lags a dragged window
  on Windows 10 1903 and later: not used, 1105); Windows Server, GitHub's
  machines among them, which has no system backdrop; and a PC with
  Settings > Personalization > Colors > Transparency effects off, where
  Windows draws the material solid.

The DWM calls are behind `Dwm`, so tests run on any OS with a fake one.
"""

import ctypes
import logging
import sys
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from typing import Protocol

SYSTEM_BACKDROP_BUILD = 22621
"""The first Windows 11 build with `DWMWA_SYSTEMBACKDROP_TYPE` (Microsoft's
`DWM_SYSTEMBACKDROP_TYPE` page: minimum client "Windows 11 Build 22621",
read 2026-11-29)."""

log = logging.getLogger(__name__)

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWCP_DEFAULT, DWMWCP_ROUND = 0, 2
DWMWA_COLOR_DEFAULT, DWMWA_COLOR_NONE = 0xFFFFFFFF, 0xFFFFFFFE
DWMSBT_AUTO, DWMSBT_TRANSIENTWINDOW = 0, 3

DEFAULTS = {
    DWMWA_USE_IMMERSIVE_DARK_MODE: 0,
    DWMWA_WINDOW_CORNER_PREFERENCE: DWMWCP_DEFAULT,
    DWMWA_BORDER_COLOR: DWMWA_COLOR_DEFAULT,
    DWMWA_SYSTEMBACKDROP_TYPE: DWMSBT_AUTO,
}
"""Each attribute `frost` sets, as Windows has it on a window nobody set
it on: what `clear` puts back where it couldn't read the window's own."""

_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


@dataclass(frozen=True, slots=True)
class WindowsSystem:
    """What decides whether this Windows has the material."""

    build: int
    workstation: bool
    """Not Windows Server (`product_type` 1, `VER_NT_WORKSTATION`)."""
    transparency: bool
    """Settings' Transparency effects on (`EnableTransparency`; on if unset)."""


def this_system() -> WindowsSystem:
    """This PC's Windows, read now (Transparency effects can change)."""
    found = sys.getwindowsversion()  # type: ignore[attr-defined,unused-ignore]
    return WindowsSystem(
        int(found.build), int(found.product_type) == 1, _transparency_on()
    )


def _transparency_on() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as key:  # type: ignore[attr-defined,unused-ignore]
            value, _ = winreg.QueryValueEx(key, "EnableTransparency")  # type: ignore[attr-defined,unused-ignore]
    except (ImportError, OSError):
        return True
    return value != 0


def offered_on(system: WindowsSystem) -> bool:
    """Whether `system` draws the material behind a window."""
    return (
        system.workstation
        and system.build >= SYSTEM_BACKDROP_BUILD
        and system.transparency
    )


class Dwm(Protocol):
    """The Desktop Window Manager's calls the material takes, each giving
    its HRESULT (0: S_OK), and how the window is layered (`layering`)."""

    def get_attribute(self, hwnd: int, attribute: int) -> int | None:
        """A 4-byte attribute's value; None if DWM didn't say."""
        ...

    def set_attribute(self, hwnd: int, attribute: int, value: int) -> int:
        """Sets a 4-byte attribute."""
        ...

    def extend_frame(self, hwnd: int, margin: int) -> int:
        """The frame extended `margin` px into the window on every side (-1:
        the whole window; 0: none, as Qt leaves a frameless one)."""
        ...

    def layering(self, hwnd: int) -> str:
        """`NOT_LAYERED`, `PER_PIXEL` or `CONSTANT_ALPHA`."""
        ...


NOT_LAYERED = "not layered"
PER_PIXEL = "layered, per-pixel alpha"
"""`WS_EX_LAYERED` drawn with `UpdateLayeredWindow`: Qt's frameless,
translucent windows (`GetLayeredWindowAttributes` fails on them)."""
CONSTANT_ALPHA = "layered, constant alpha"
"""`WS_EX_LAYERED` with `SetLayeredWindowAttributes` (`LWA_ALPHA`)."""

_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000


class _Margins(ctypes.Structure):
    _fields_ = (
        ("left", ctypes.c_int),
        ("right", ctypes.c_int),
        ("top", ctypes.c_int),
        ("bottom", ctypes.c_int),
    )


class CtypesDwm:
    """`Dwm` through dwmapi.dll and user32 (Windows only; loaded when
    first made)."""

    def __init__(self) -> None:
        load = getattr(ctypes, "WinDLL")  # noqa: B009 - Windows only
        dll, user32 = load("dwmapi"), load("user32")
        dll.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
        ]  # fmt: skip
        dll.DwmSetWindowAttribute.restype = ctypes.c_long
        dll.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
        ]  # fmt: skip
        dll.DwmGetWindowAttribute.restype = ctypes.c_long
        dll.DwmExtendFrameIntoClientArea.argtypes = [
            wintypes.HWND, ctypes.POINTER(_Margins)
        ]  # fmt: skip
        dll.DwmExtendFrameIntoClientArea.restype = ctypes.c_long
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.GetLayeredWindowAttributes.argtypes = [
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(ctypes.c_ubyte), ctypes.POINTER(wintypes.DWORD),
        ]  # fmt: skip
        user32.GetLayeredWindowAttributes.restype = wintypes.BOOL
        self._dll, self._user32 = dll, user32

    def get_attribute(self, hwnd: int, attribute: int) -> int | None:
        value = ctypes.c_uint(0)
        found = self._dll.DwmGetWindowAttribute(
            hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
        )
        return int(value.value) if found == 0 else None

    def set_attribute(self, hwnd: int, attribute: int, value: int) -> int:
        data = ctypes.c_uint(value)
        return int(
            self._dll.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data)
            )
        )

    def extend_frame(self, hwnd: int, margin: int) -> int:
        margins = _Margins(margin, margin, margin, margin)
        return int(self._dll.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins)))

    def layering(self, hwnd: int) -> str:
        if not self._user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_LAYERED:
            return NOT_LAYERED
        key, alpha, flags = wintypes.DWORD(), ctypes.c_ubyte(), wintypes.DWORD()
        if self._user32.GetLayeredWindowAttributes(
            hwnd, ctypes.byref(key), ctypes.byref(alpha), ctypes.byref(flags)
        ):
            return CONSTANT_ALPHA
        return PER_PIXEL


def hresult(found: int) -> str:
    """An HRESULT as Windows' tools write it ("0x80070057"; "S_OK")."""
    return "S_OK" if found == 0 else f"0x{found & 0xFFFFFFFF:08X}"


class WindowsBackdrop:
    """`ports.system.WindowBackdrop` on Windows. `system`: this PC's
    Windows, read when asked (`this_system`); `dwm`: the calls (made on
    first use)."""

    def __init__(
        self,
        system: Callable[[], WindowsSystem] = this_system,
        dwm: Callable[[], Dwm] = CtypesDwm,
    ) -> None:
        self._system = system
        self._make_dwm = dwm
        self._dwm: Dwm | None = None
        self._frosted: dict[int, bool] = {}
        """Each window with the material, and whether it's the dark one."""
        self._before: dict[int, dict[int, int]] = {}
        """Each such window's attributes as they were (`clear`)."""

    def offered(self) -> bool:
        return offered_on(self._system())  # kept a while by `window_backdrop`

    def rounds_corners(self) -> bool:
        return True  # DWMWCP_ROUND, at Windows' own radius

    def frost(
        self, window: int, dark: bool, radius: int, size: tuple[int, int]
    ) -> bool:
        # Windows rounds its own corners (DWMWCP_ROUND, `rounds_corners`); the
        # material follows the window's size: `radius` and `size` are KDE's
        dwm = self._calls()
        if window in self._frosted and (
            dwm.get_attribute(window, DWMWA_SYSTEMBACKDROP_TYPE)
            != DWMSBT_TRANSIENTWINDOW
        ):  # another window with a handle that went: it was never frosted
            del self._frosted[window]
            self._before.pop(window, None)
        if self._frosted.get(window) == dark:
            return True
        if window not in self._frosted:
            if not self.offered():
                return False
            self._before[window] = {
                attribute: found
                for attribute in DEFAULTS
                if (found := dwm.get_attribute(window, attribute)) is not None
            }
        results = {
            "frame": dwm.extend_frame(window, -1),
            "dark": dwm.set_attribute(window, DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark)),
            "corners": dwm.set_attribute(
                window, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND
            ),
            "border": dwm.set_attribute(window, DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE),
            "backdrop": dwm.set_attribute(
                window, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_TRANSIENTWINDOW
            ),
        }
        done = not any(results.values())
        # for the founder's preview, why a frosted window may show a plain
        # tint: content-free (the calls' results, the window's kind), the
        # app's own log only
        log.info(
            "frosted: %s; window %s; Windows build %d",
            ", ".join(f"{name} {hresult(code)}" for name, code in results.items()),
            dwm.layering(window),
            self._system().build,
        )
        self._frosted[window] = dark
        if not done:
            self.clear(window)
        return done

    def clear(self, window: int) -> None:
        if self._frosted.pop(window, None) is None:
            return
        before = {**DEFAULTS, **self._before.pop(window, {})}
        dwm = self._calls()
        for attribute in reversed(DEFAULTS):  # the material goes first
            dwm.set_attribute(window, attribute, before[attribute])
        dwm.extend_frame(window, 0)

    def _calls(self) -> Dwm:
        if self._dwm is None:
            self._dwm = self._make_dwm()
        return self._dwm
