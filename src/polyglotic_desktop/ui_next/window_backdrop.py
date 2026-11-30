"""The frosted material behind the caption windows and their menus
(polyglotic-hq 1105): what's behind them, blurred by the system's
compositor, under the tint the learner chose (`views.frost`).

`main` installs the OS's `ports.system.WindowBackdrop` (`install`); where
none is installed, or the system doesn't blur behind windows (`offered`
False), Frosted is a plain tint and the Look panel says so. Each floating
window that can take it keeps a `Frost`, which asks for the material when
its native window shows, is made again or resizes, and lets it go when
Frosted is off, the window becomes a joined window's column, or it goes.
With Frosted off a window's `Frost` watches nothing, so the window's events
cost what they did (the display budget's 4 ms a caption, idle CPU).
"""

import time
from collections.abc import Callable
from contextlib import suppress

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from polyglotic_desktop.ports.system import WindowBackdrop
from polyglotic_desktop.ui_next.views.frost import (
    SYSTEM_CORNER_PX,
    SYSTEM_READ_SEC,
    dark_tint,
)


class _Tint:
    """No material anywhere: Frosted is the plain tint."""

    def offered(self) -> bool:
        return False

    def frost(
        self, window: int, dark: bool, radius: int, size: tuple[int, int]
    ) -> bool:
        return False

    def clear(self, window: int) -> None:
        pass

    def rounds_corners(self) -> bool:
        return False


TINT: WindowBackdrop = _Tint()
_backdrop: WindowBackdrop = TINT
_offered: tuple[float, bool] | None = None
"""When `offered` last asked, and the answer."""


NATIVE_PLATFORMS = frozenset({"windows", "cocoa", "xcb"})
"""Qt's platforms whose windows' handles are the system's own - an HWND,
an `NSView`, an X11 window - as the OS's material takes them (`native`).
Qt's offscreen and minimal ones (the tests', the UI lab's, CI's) give a
handle that is none of these: a call with it can crash, and on X11 end the
app (Xlib's default error handler), so there it's the plain tint (1105)."""


def native(backdrop: WindowBackdrop, platform: str | None = None) -> WindowBackdrop:
    """`backdrop` where Qt's windows are the system's own (`NATIVE_PLATFORMS`;
    `platform`: Qt's, the running application's if None), else the tint."""
    name = QGuiApplication.platformName() if platform is None else platform
    return backdrop if name in NATIVE_PLATFORMS else TINT


def install(backdrop: WindowBackdrop) -> None:
    """The OS's material, for every window from now (`main`, at the start)."""
    global _backdrop, _offered
    _backdrop, _offered = backdrop, None


def installed() -> WindowBackdrop:
    return _backdrop


def offered() -> bool:
    """Whether Frosted blurs on this system now (else it's a plain tint):
    the system's answer, asked again after `views.frost.SYSTEM_READ_SEC`."""
    global _offered
    now = time.monotonic()
    if _offered is None or now - _offered[0] >= SYSTEM_READ_SEC.value:
        try:
            found = _backdrop.offered()
        except OSError:
            found = False
        _offered = (now, found)
    return _offered[1]


_FOLLOWS = frozenset(
    {QEvent.Type.Show, QEvent.Type.Resize, QEvent.Type.WinIdChange, QEvent.Type.Hide}
)


class Frost(QObject):
    """One floating window's material, as `wanted` says now: whether it's
    frosted, and the colour of its tint ("#rrggbb"); `radius`: its panel's
    corners, in logical pixels. `follow` after a change of look."""

    def __init__(
        self, window: QWidget, wanted: Callable[[], tuple[bool, str]], radius: int
    ) -> None:
        super().__init__(window)
        self.window = window
        self._wanted = wanted
        self.radius = radius
        self.handle = 0
        """The native window that has the material now (0: none)."""
        self._watching = False
        self._wants = False
        """Frosted, on a system that blurs: as found at the last `follow`."""
        self.follow()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind in _FOLLOWS:
            if kind is QEvent.Type.Hide:
                self._let_go()  # asked again when it shows, before it's seen
            else:
                if kind is QEvent.Type.WinIdChange:
                    self._let_go()  # made again: the old one went, material and all
                self._apply()
        return False

    def follow(self) -> None:
        """Its look changed (or it's new): the material on its window if
        it's frosted, the system blurs and it shows as a window of its own;
        else gone. Where the system doesn't blur, it watches nothing."""
        self._wants = self._wanted()[0] and offered()
        self._watch(self._wants)
        self._apply()

    def _apply(self) -> None:
        window = self.window
        showing = (
            self._wants
            and window.isWindow()
            and window.isVisible()
            and window.testAttribute(Qt.WidgetAttribute.WA_WState_Created)
        )
        handle = int(window.winId()) if showing else 0
        if handle != self.handle:
            self._let_go()
        if not handle:
            return
        ratio = window.devicePixelRatioF()
        size = (round(window.width() * ratio), round(window.height() * ratio))
        tint = self._wanted()[1]
        try:
            done = _backdrop.frost(
                handle, dark_tint(tint), round(self.radius * ratio), size
            )
        except OSError:
            done = False
        had, self.handle = self.handle, handle if done else 0
        if bool(had) != bool(self.handle):
            window.update()  # its corners and a menu's tint follow (`corner`, `tint`)

    def corner(self, radius: int) -> int:
        """Its panel's corner radius, logical px: the system's while the
        material is on and the system rounds it (Windows 11's 8), so none
        shows past the panel; `radius`, its own, otherwise (1105)."""
        if not self.handle:
            return radius
        try:
            rounds = _backdrop.rounds_corners()
        except OSError:
            return radius
        return SYSTEM_CORNER_PX.value if rounds else radius

    def tint(self, alpha: float) -> float:
        """A menu's tint opacity: `alpha` (`views.frost.menu_tint`) while
        the material is behind it; solid, as it always was, otherwise."""
        return alpha if self.handle else 1.0

    def release(self) -> None:
        """Gone for good (its window closes): the material let go."""
        self._watch(False)
        self._let_go()

    def _let_go(self) -> None:
        if self.handle:
            handle, self.handle = self.handle, 0
            self.window.update()
            with suppress(OSError):
                _backdrop.clear(handle)

    def _watch(self, on: bool) -> None:
        if on != self._watching:
            self._watching = on
            if on:
                self.window.installEventFilter(self)
            else:
                self.window.removeEventFilter(self)
