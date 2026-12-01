"""Frosted's real calls on a real window (polyglotic-hq 1105), run by
`test_native_frost` in a process of its own on the platform's own
windowing: the tests' Qt is offscreen, whose windows have no native
handle. A frameless, translucent Qt window, as a caption window is, is
frosted through the OS's adapter with the system taken to blur (GitHub's
machines are Windows Server, and a Mac there may reduce transparency), then
cleared. Prints what it found as one JSON line; content-free."""

import ctypes
import json
import logging
import statistics
import sys
import time
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

ROUNDS = 20


def a_window(app: QApplication) -> QWidget:
    made = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
    made.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    made.resize(400, 200)
    made.show()
    for _ in range(5):
        app.processEvents()
    return made


def on_windows(window: QWidget) -> dict[str, Any]:
    from polyglotic_desktop.platform.windows.backdrop import (
        CtypesDwm,
        WindowsBackdrop,
        this_system,
    )

    lines: list[str] = []

    class Kept(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(record.getMessage())

    log = logging.getLogger("polyglotic_desktop.platform.windows.backdrop")
    log.addHandler(Kept())
    log.setLevel(logging.INFO)
    here = this_system()
    handle = int(window.winId())
    native = WindowsBackdrop()
    offered = native.offered()
    native_frosted = native.frost(handle, True, 12, (400, 200))
    native.clear(handle)
    native_line = lines.pop() if lines else None

    class ProbeBackdrop(WindowsBackdrop):
        def offered(self) -> bool:
            # Exercise the real DWM calls even on a build that only offers tint.
            return True

    backdrop = ProbeBackdrop(lambda: here, CtypesDwm)
    frosted = backdrop.frost(handle, True, 12, (400, 200))
    backdrop.clear(handle)
    took: list[float] = []
    for _ in range(ROUNDS):
        started = time.perf_counter()
        backdrop.frost(handle, True, 12, (400, 200))
        backdrop.clear(handle)
        took.append((time.perf_counter() - started) * 1000)
    return {
        "system": {
            "build": here.build,
            "workstation": here.workstation,
            "transparency": here.transparency,
        },
        "frosted": frosted,
        "offered": offered,
        "native_frosted": native_frosted,
        "native_line": native_line,
        "line": lines[0] if lines else None,
        "median_ms": statistics.median(took),
    }


def on_a_mac(app: QApplication, window: QWidget) -> dict[str, Any]:
    from polyglotic_desktop.platform.macos import objc
    from polyglotic_desktop.platform.macos.backdrop import (
        CtypesAppKit,
        MacBackdrop,
        NSRect,
    )

    class Forced(CtypesAppKit):
        def reduce_transparency(self) -> bool:
            return False

    view = int(window.winId())
    kind = objc.cls("NSVisualEffectView")

    def effects() -> list[int]:
        """Effect views below Qt's view in its frame view, and above it."""
        frame = int(objc.send(view, "superview") or 0)
        views = objc.items(objc.send(frame, "subviews"))
        found = [
            bool(
                objc.send(
                    each,
                    "isKindOfClass:",
                    kind,
                    restype=ctypes.c_bool,
                    argtypes=[ctypes.c_void_p],
                )
            )
            for each in views
        ]
        qt = views.index(view)
        return [sum(found[:qt]), sum(found[qt + 1 :])]

    def width(each: int) -> float:
        return float(objc.send(each, "frame", restype=NSRect).width)

    reduced = CtypesAppKit().reduce_transparency()
    mac = MacBackdrop(Forced)
    started = time.perf_counter()
    frosted = mac.frost(view, True, 24, (800, 400))
    frost_ms = (time.perf_counter() - started) * 1000
    on = effects()
    effect = mac._effects[view][0] if frosted else 0
    window.resize(440, 200)
    for _ in range(5):
        app.processEvents()
    follows = bool(effect) and abs(width(effect) - width(view)) < 0.5
    light = mac.frost(view, False, 24, (880, 400))
    started = time.perf_counter()
    mac.clear(view)
    clear_ms = (time.perf_counter() - started) * 1000
    return {
        "reduce_transparency": reduced,
        "frosted": frosted,
        "on": on,
        "follows_resize": follows,
        "light": light,
        "cleared": effects(),
        "frost_ms": frost_ms,
        "clear_ms": clear_ms,
    }


def main() -> None:
    app = QApplication([])
    window = a_window(app)
    found: dict[str, Any] = {"platform": app.platformName()}
    try:
        if sys.platform == "win32":
            found |= on_windows(window)
        elif sys.platform == "darwin":
            found |= on_a_mac(app, window)
    finally:
        window.close()
    print(json.dumps(found))


if __name__ == "__main__":
    main()
