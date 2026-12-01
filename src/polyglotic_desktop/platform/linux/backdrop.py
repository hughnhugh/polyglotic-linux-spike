"""KDE's blur behind a caption window or its menus
(`ports.system.WindowBackdrop`, polyglotic-hq 1105).

The app is an X11 program (`ui_next.above_all`), so it asks KWin the X11
way, on X11 and on XWayland alike: the window's
`_KDE_NET_WM_BLUR_BEHIND_REGION` property, a list of rectangles (x, y,
width, height) KWin blurs behind - here the panel's own rounded shape
(`rounded_region`), so no blur shows past its corners. KWin lists that
atom among the root window's properties while its blur effect is on,
which is how `offered` knows (as KDE's own KWindowEffects does). Elsewhere
- GNOME, whose compositor blurs nothing behind other apps' windows, or no
compositor - Frosted is the plain tint.

X11 is reached through libX11 with ctypes (no new dependency), loaded on
first use, behind `X11` so tests run anywhere.
"""

import ctypes
import ctypes.util
import math
import os
from collections.abc import Callable, Mapping
from typing import Protocol

BLUR_REGION = "_KDE_NET_WM_BLUR_BEHIND_REGION"
_XA_CARDINAL = 6
_PROP_MODE_REPLACE = 0

Rect = tuple[int, int, int, int]


def rounded_region(size: tuple[int, int], radius: int) -> list[Rect]:
    """A `size` (width, height) rectangle with corners rounded `radius`
    px, as rectangles (x, y, width, height): one row at a time through
    each corner's curve - rows with the same inset as one - and one
    rectangle between. Every pixel whose centre is inside the shape."""
    width, height = size
    if width <= 0 or height <= 0:
        return []
    r = max(0, min(radius, width // 2, height // 2))
    rows: list[Rect] = []
    for y in range(r):
        dy = r - (y + 0.5)
        inset = math.ceil(r - math.sqrt(max(0.0, r * r - dy * dy)) - 0.5)
        inset = max(0, inset)
        if rows and rows[-1][0] == inset:
            x, top, w, h = rows[-1]
            rows[-1] = (x, top, w, h + 1)
        else:
            rows.append((inset, y, width - 2 * inset, 1))
    middle = [(0, r, width, height - 2 * r)] if height > 2 * r else []
    bottom = [(x, height - top - h, w, h) for x, top, w, h in reversed(rows)]
    return rows + middle + bottom


def kde_session(environ: Mapping[str, str]) -> bool:
    """Whether the desktop is KDE's (`XDG_CURRENT_DESKTOP`: "KDE")."""
    desktops = environ.get("XDG_CURRENT_DESKTOP", "")
    return "KDE" in (part.strip().upper() for part in desktops.split(":"))


class X11(Protocol):
    """The X server calls KWin's blur takes."""

    def blur_announced(self) -> bool:
        """A compositor runs and KWin's blur effect is on."""
        ...

    def set_region(self, window: int, rects: list[Rect]) -> bool: ...

    def delete_region(self, window: int) -> None: ...


class CtypesX11:
    """`X11` through libX11 (Linux only; its own display connection, made
    when first asked - properties are the server's, so any connection may
    set them on the app's windows)."""

    def __init__(self) -> None:
        path = ctypes.util.find_library("X11")
        if path is None:
            raise OSError("no libX11")
        lib = ctypes.CDLL(path)
        p, c_int, c_ulong = ctypes.c_void_p, ctypes.c_int, ctypes.c_ulong
        for call, restype, argtypes in (
            (lib.XOpenDisplay, p, [ctypes.c_char_p]),
            (lib.XDefaultRootWindow, c_ulong, [p]),
            (lib.XInternAtom, c_ulong, [p, ctypes.c_char_p, c_int]),
            (lib.XListProperties, ctypes.POINTER(c_ulong), [p, c_ulong, ctypes.POINTER(c_int)]),
            (lib.XGetSelectionOwner, c_ulong, [p, c_ulong]),
            (lib.XDefaultScreen, c_int, [p]),
            (lib.XChangeProperty, c_int, [p, c_ulong, c_ulong, c_ulong, c_int, c_int, p, c_int]),
            (lib.XDeleteProperty, c_int, [p, c_ulong, c_ulong]),
            (lib.XFlush, c_int, [p]),
            (lib.XFree, c_int, [p]),
        ):  # fmt: skip
            call.restype = restype
            call.argtypes = list(argtypes)  # type: ignore[arg-type,unused-ignore]
        display = lib.XOpenDisplay(None)
        if not display:
            raise OSError("no X display")
        self._lib, self._display = lib, display

    def _atom(self, name: str, only_if_exists: bool = False) -> int:
        return int(
            self._lib.XInternAtom(self._display, name.encode(), int(only_if_exists))
        )

    def blur_announced(self) -> bool:
        lib, display = self._lib, self._display
        screen = lib.XDefaultScreen(display)
        if not lib.XGetSelectionOwner(display, self._atom(f"_NET_WM_CM_S{screen}")):
            return False  # no compositor
        blur = self._atom(BLUR_REGION, only_if_exists=True)
        if not blur:
            return False
        count = ctypes.c_int(0)
        listed = lib.XListProperties(
            display, lib.XDefaultRootWindow(display), ctypes.byref(count)
        )
        if not listed:
            return False
        try:
            return any(listed[i] == blur for i in range(count.value))
        finally:
            lib.XFree(listed)

    def set_region(self, window: int, rects: list[Rect]) -> bool:
        values = [n for rect in rects for n in rect]
        data = (ctypes.c_long * len(values))(*values)  # format 32: C longs
        self._lib.XChangeProperty(
            self._display, window, self._atom(BLUR_REGION), _XA_CARDINAL, 32,
            _PROP_MODE_REPLACE, ctypes.cast(data, ctypes.c_void_p), len(values),
        )  # fmt: skip
        self._lib.XFlush(self._display)
        return True

    def delete_region(self, window: int) -> None:
        self._lib.XDeleteProperty(self._display, window, self._atom(BLUR_REGION))
        self._lib.XFlush(self._display)


class KdeBlur:
    """`ports.system.WindowBackdrop` on Linux: KWin's blur, on KDE.
    `environ`: the session's variables; `x11`: the calls (made on first
    use, and only on KDE)."""

    def __init__(
        self,
        environ: Mapping[str, str] = os.environ,
        x11: Callable[[], X11] = CtypesX11,
    ) -> None:
        self._environ = environ
        self._make_x11 = x11
        self._x11: X11 | None = None
        self._regions: dict[int, list[Rect]] = {}

    def offered(self) -> bool:
        if not kde_session(self._environ) or not self._environ.get("DISPLAY"):
            return False
        try:
            return self._calls().blur_announced()
        except OSError:
            return False

    def frost(
        self, window: int, dark: bool, radius: int, size: tuple[int, int]
    ) -> bool:
        # dark: KWin's blur has no tint of its own - the app's is the tint
        rects = rounded_region(size, radius)
        if self._regions.get(window) == rects:
            return True
        if window not in self._regions and not self.offered():
            return False
        if not rects or not self._calls().set_region(window, rects):
            return False
        self._regions[window] = rects
        return True

    def clear(self, window: int) -> None:
        if self._regions.pop(window, None) is not None:
            self._calls().delete_region(window)

    def rounds_corners(self) -> bool:
        return False  # the region is the panel's own shape (`rounded_region`)

    def _calls(self) -> X11:
        if self._x11 is None:
            self._x11 = self._make_x11()
        return self._x11
