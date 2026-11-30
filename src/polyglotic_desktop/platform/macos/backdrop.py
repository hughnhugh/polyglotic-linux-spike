"""A Mac's frosted material behind a caption window or its menus
(`ports.system.WindowBackdrop`, polyglotic-hq 1105): an
`NSVisualEffectView` - the HUD material, blending what's behind the
window - placed under Qt's own view in the window's frame view, the size
of the window and rounded like the panel (its layer's corners). Qt's view
stays the window's content view and draws the learner's tint on top.

With System Settings > Accessibility > Display > Reduce transparency on,
macOS draws the material solid: Frosted is then the plain tint (`offered`
False), as the learner asked the system for.

Through the app's own Objective-C bridge (`objc`, ctypes: no new
dependency, decision 0006); the app's Mac build is Apple silicon only
(`macos-arm64`), where `objc_msgSend` returns an `NSRect` as it is.
"""

import ctypes
import ctypes.util
from collections.abc import Callable
from typing import Protocol

from polyglotic_desktop.platform.macos import objc

HUD_MATERIAL = 13
"""`NSVisualEffectMaterialHUDWindow`: the dark, strongly blurred material
macOS gives heads-up panels - the nearest to Control Centre's tiles."""
_BEHIND_WINDOW = 0  # NSVisualEffectBlendingModeBehindWindow
_ACTIVE = 1  # NSVisualEffectStateActive: blurred even while another app is
_WINDOW_BELOW = -1  # NSWindowBelow
_FOLLOW_SIZE = 2 | 16  # NSViewWidthSizable | NSViewHeightSizable


class NSRect(ctypes.Structure):
    _fields_ = (
        ("x", ctypes.c_double),
        ("y", ctypes.c_double),
        ("width", ctypes.c_double),
        ("height", ctypes.c_double),
    )


class AppKit(Protocol):
    """The AppKit calls the material takes (the Qt view is `view`)."""

    def reduce_transparency(self) -> bool: ...

    def scale(self, view: int) -> float:
        """Device pixels per point where `view` is (2 on a Retina screen)."""
        ...

    def add_effect(self, view: int, dark: bool, radius: float) -> int:
        """An effect view under `view`, `radius` points round; 0 if it can't."""
        ...

    def set_dark(self, effect: int, dark: bool) -> None: ...

    def remove_effect(self, effect: int) -> None: ...


def _send_bool(receiver: int, selector: str, value: bool) -> None:
    objc.send(receiver, selector, value, restype=None, argtypes=[ctypes.c_bool])


def _send_long(receiver: int, selector: str, value: int) -> None:
    objc.send(receiver, selector, value, restype=None, argtypes=[ctypes.c_long])


class CtypesAppKit:
    """`AppKit` through `objc` (a Mac only; AppKit loaded when first made)."""

    def __init__(self) -> None:
        path = ctypes.util.find_library("AppKit")
        if path is None:
            raise OSError("macOS's AppKit framework isn't here")
        objc.load("AppKit")
        self._appkit = ctypes.CDLL(path)

    def reduce_transparency(self) -> bool:
        workspace = objc.send(objc.cls("NSWorkspace"), "sharedWorkspace")
        return bool(
            objc.send(
                workspace,
                "accessibilityDisplayShouldReduceTransparency",
                restype=ctypes.c_bool,
            )
        )

    def scale(self, view: int) -> float:
        window = objc.send(view, "window")
        if not window:
            return 1.0
        found = float(objc.send(window, "backingScaleFactor", restype=ctypes.c_double))
        return found if found > 0 else 1.0

    def add_effect(self, view: int, dark: bool, radius: float) -> int:
        frame_view = int(objc.send(view, "superview") or 0)
        if not frame_view or not objc.send(view, "window"):
            return 0
        bounds = objc.send(view, "frame", restype=NSRect)
        made = objc.send(objc.cls("NSVisualEffectView"), "alloc")
        effect = int(objc.send(made, "initWithFrame:", bounds, argtypes=[NSRect]) or 0)
        if not effect:
            return 0
        _send_long(effect, "setMaterial:", HUD_MATERIAL)
        _send_long(effect, "setBlendingMode:", _BEHIND_WINDOW)
        _send_long(effect, "setState:", _ACTIVE)
        objc.send(
            effect,
            "setAutoresizingMask:",
            _FOLLOW_SIZE,
            restype=None,
            argtypes=[ctypes.c_ulong],
        )
        self.set_dark(effect, dark)
        _send_bool(effect, "setWantsLayer:", True)
        layer = objc.send(effect, "layer")
        if layer:
            objc.send(
                layer,
                "setCornerRadius:",
                radius,
                restype=None,
                argtypes=[ctypes.c_double],
            )
            _send_bool(layer, "setMasksToBounds:", True)
        objc.send(
            frame_view,
            "addSubview:positioned:relativeTo:",
            effect,
            _WINDOW_BELOW,
            view,
            restype=None,
            argtypes=[ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p],
        )
        return effect

    def set_dark(self, effect: int, dark: bool) -> None:
        name = "NSAppearanceNameVibrantDark" if dark else "NSAppearanceNameVibrantLight"
        named = ctypes.c_void_p.in_dll(self._appkit, name).value
        appearance = objc.send(
            objc.cls("NSAppearance"),
            "appearanceNamed:",
            named,
            argtypes=[ctypes.c_void_p],
        )
        objc.send(
            effect,
            "setAppearance:",
            appearance,
            restype=None,
            argtypes=[ctypes.c_void_p],
        )

    def remove_effect(self, effect: int) -> None:
        objc.send(effect, "removeFromSuperview", restype=None)
        objc.send(effect, "release", restype=None)  # ours since `alloc`


class MacBackdrop:
    """`ports.system.WindowBackdrop` on a Mac. `appkit`: the calls (made
    on first use)."""

    def __init__(self, appkit: Callable[[], AppKit] = CtypesAppKit) -> None:
        self._make_appkit = appkit
        self._appkit: AppKit | None = None
        self._effects: dict[int, tuple[int, bool]] = {}
        """Each Qt view with an effect view under it, and whether it's dark."""

    def offered(self) -> bool:
        try:
            return not self._calls().reduce_transparency()
        except OSError:
            return False

    def rounds_corners(self) -> bool:
        return False  # the effect view takes the panel's own radius

    def frost(
        self, window: int, dark: bool, radius: int, size: tuple[int, int]
    ) -> bool:
        # `size`: the effect view follows its window's (autoresizing)
        found = self._effects.get(window)
        if found is not None:
            if found[1] != dark:
                self._calls().set_dark(found[0], dark)
                self._effects[window] = (found[0], dark)
            return True
        if not self.offered():
            return False
        appkit = self._calls()
        effect = appkit.add_effect(window, dark, radius / appkit.scale(window))
        if not effect:
            return False
        self._effects[window] = (effect, dark)
        return True

    def clear(self, window: int) -> None:
        found = self._effects.pop(window, None)
        if found is not None:
            self._calls().remove_effect(found[0])

    def _calls(self) -> AppKit:
        if self._appkit is None:
            self._appkit = self._make_appkit()
        return self._appkit
