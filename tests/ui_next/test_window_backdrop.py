"""Frosted on real caption windows and their menus (polyglotic-hq 1105):
the material is asked for when a frosted window shows, follows its resizes,
goes when it hides or Frosted is off - and a window that isn't frosted is
never touched. A fake system material, and Windows 11's own path with a
stubbed DWM; GitHub's Windows machines (Windows Server) show the real
fallback."""

import sys
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from tests.test_mac_and_kde_backdrops import FakeAppKit
from tests.test_windows_backdrop import WINDOWS_11, FakeDwm

from polyglotic_desktop import tunable_config
from polyglotic_desktop.core.listening.sources import SourceLabel
from polyglotic_desktop.core.shared.tunables import install
from polyglotic_desktop.main import caption_look, look_settings
from polyglotic_desktop.platform.linux.backdrop import KdeBlur
from polyglotic_desktop.platform.macos.backdrop import MacBackdrop
from polyglotic_desktop.platform.windows.backdrop import (
    DWMSBT_TRANSIENTWINDOW,
    DWMWA_SYSTEMBACKDROP_TYPE,
    WindowsBackdrop,
    WindowsSystem,
)
from polyglotic_desktop.ui.recorded_captions import APP
from polyglotic_desktop.ui.settings import AppSettings
from polyglotic_desktop.ui_next import window_backdrop
from polyglotic_desktop.ui_next.caption_window import PANEL_RADIUS, CaptionWindow
from polyglotic_desktop.ui_next.panels import LookPanel
from polyglotic_desktop.ui_next.settings_popover import (
    RADIUS,
    SettingsPopover,
    frosted_tint,
)
from polyglotic_desktop.ui_next.views.caption_window import CaptionLook, WindowChoices
from polyglotic_desktop.ui_next.views.frost import SYSTEM_READ_SEC
from polyglotic_desktop.ui_next.views.panels import LookView
from polyglotic_desktop.ui_next.views.placement import Rect

FROSTED = CaptionLook(frosted=True)
PLAIN = CaptionLook(frosted=False)


@dataclass
class FakeMaterial:
    """A system that blurs behind windows (`offers`): which have it."""

    offers: bool = True
    on: dict[int, bool] = field(default_factory=dict)
    sizes: list[tuple[int, int]] = field(default_factory=list)
    radii: list[int] = field(default_factory=list)
    calls: int = 0

    def offered(self) -> bool:
        return self.offers

    def frost(
        self, window: int, dark: bool, radius: int, size: tuple[int, int]
    ) -> bool:
        self.calls += 1
        if not self.offers:
            return False
        self.on[window] = dark
        self.sizes.append(size)
        self.radii.append(radius)
        return True

    def clear(self, window: int) -> None:
        self.calls += 1
        self.on.pop(window, None)

    def rounds_corners(self) -> bool:
        return False  # as a Mac's and KDE's: the panel's own radius


@pytest.fixture
def material() -> Iterator[FakeMaterial]:
    fake = FakeMaterial()
    window_backdrop.install(fake)
    try:
        yield fake
    finally:
        window_backdrop.install(window_backdrop.TINT)


@pytest.fixture
def windows(qapp: QApplication) -> Iterator[list[CaptionWindow]]:
    made: list[CaptionWindow] = []
    yield made
    for window in made:
        window.close()
        shiboken6.delete(window)
    qapp.processEvents()


def shown(
    qapp: QApplication, made: list[CaptionWindow], look: CaptionLook = FROSTED
) -> CaptionWindow:
    window = CaptionWindow(
        "app",
        APP,
        WindowChoices(),
        SourceLabel("App", "#4dd0e1"),
        look=look,
        areas=lambda: [Rect(0, 0, 1920, 1040)],
    )
    made.append(window)
    window.resize(800, 260)
    window.show()
    qapp.processEvents()
    return window


def window_state(window: CaptionWindow) -> tuple[object, ...]:
    """What Qt holds for the native window: Frosted must leave all of it."""
    return (
        int(window.winId()),
        window.windowFlags(),
        window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground),
        window.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating),
        window.windowOpacity(),
        window.geometry(),
        window.isVisible(),
    )


def test_a_window_that_isnt_frosted_is_never_touched(
    qapp: QApplication, material: FakeMaterial, windows: list[CaptionWindow]
) -> None:
    window = shown(qapp, windows, PLAIN)
    window.resize(900, 300)
    window.hide()
    window.show()
    qapp.processEvents()
    assert material.calls == 0
    assert not window.frost._watching  # its events cost what they did


def test_a_frosted_window_has_the_material_while_it_shows(
    qapp: QApplication, material: FakeMaterial, windows: list[CaptionWindow]
) -> None:
    window = shown(qapp, windows)
    handle = int(window.winId())
    ratio = window.devicePixelRatioF()
    assert material.on == {handle: True}  # dark: the default panel is
    assert material.radii[-1] == round(12 * ratio)
    window.resize(840, 300)
    qapp.processEvents()
    assert material.sizes[-1] == (round(840 * ratio), round(300 * ratio))
    window.hide()
    qapp.processEvents()
    assert material.on == {}
    window.show()
    qapp.processEvents()
    assert material.on == {handle: True}


def test_turning_frosted_on_and_off_restores_the_window_exactly(
    qapp: QApplication, material: FakeMaterial, windows: list[CaptionWindow]
) -> None:
    window = shown(qapp, windows, PLAIN)
    before = window_state(window)
    window.set_look(replace(window.look, frosted=True))
    qapp.processEvents()
    assert material.on == {int(window.winId()): True}  # at once: not made again
    window.set_look(replace(window.look, frosted=False))
    qapp.processEvents()
    assert material.on == {}
    assert window_state(window) == before
    assert not window.frost._watching


def test_a_light_panel_asks_for_the_light_material(
    qapp: QApplication, material: FakeMaterial, windows: list[CaptionWindow]
) -> None:
    window = shown(qapp, windows, replace(FROSTED, background="#fff4c2"))
    assert material.on == {int(window.winId()): False}


def test_the_settings_popover_is_frosted_with_its_window(
    qapp: QApplication, material: FakeMaterial, windows: list[CaptionWindow]
) -> None:
    window = shown(qapp, windows)
    popover = SettingsPopover(window)
    popover.show()
    qapp.processEvents()
    try:
        assert int(popover.winId()) in material.on
        assert popover.frost.tint(frosted_tint()) == frosted_tint() < 1.0
        popover.hide()
        qapp.processEvents()
        assert int(popover.winId()) not in material.on
        assert popover.frost.tint(frosted_tint()) == 1.0  # solid, as always
    finally:
        popover.close()
        shiboken6.delete(popover)


def test_a_popover_stays_solid_where_the_system_doesnt_blur(
    qapp: QApplication, material: FakeMaterial, windows: list[CaptionWindow]
) -> None:
    material.offers = False
    window = shown(qapp, windows)
    popover = SettingsPopover(window)
    popover.show()
    qapp.processEvents()
    try:
        assert popover.frost.tint(frosted_tint()) == 1.0
    finally:
        popover.close()
        shiboken6.delete(popover)


def test_the_windows_11_path_on_a_real_window_with_a_stubbed_dwm(
    qapp: QApplication, windows: list[CaptionWindow]
) -> None:
    dwm = FakeDwm()
    window_backdrop.install(WindowsBackdrop(lambda: WINDOWS_11, lambda: dwm))
    try:
        window = shown(qapp, windows)
        handle = int(window.winId())
        assert (
            dwm.window(handle)[0][DWMWA_SYSTEMBACKDROP_TYPE] == DWMSBT_TRANSIENTWINDOW
        )
        assert dwm.margins[handle] == -1
        window.set_look(replace(window.look, frosted=False))
        qapp.processEvents()
        assert dwm.window(handle) == FakeDwm().window(handle)  # as it was
    finally:
        window_backdrop.install(window_backdrop.TINT)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own DWM")
def test_windows_server_and_older_windows_fall_back_to_a_plain_tint(
    qapp: QApplication, windows: list[CaptionWindow]
) -> None:
    """GitHub's machines are Windows Server: the real adapter offers nothing
    there, and a frosted window is the plain tint, untouched."""
    found = sys.getwindowsversion()  # type: ignore[attr-defined,unused-ignore]
    real = WindowsBackdrop()
    if found.product_type == 1 and found.build >= 22621:
        pytest.skip("a Windows 11 workstation: the material is offered here")
    assert not real.offered()
    window_backdrop.install(real)
    try:
        window = shown(qapp, windows)
        assert window.frost.handle == 0
    finally:
        window_backdrop.install(window_backdrop.TINT)


def test_the_look_panel_offers_frosted_and_says_when_its_a_tint(
    qapp: QApplication,
) -> None:
    view = LookView(CaptionLook())
    panel = LookPanel(view, notes=True)
    try:
        assert panel.frosted.isChecked()  # on by default (the founder's mark)
        assert "plain tint" in panel.frosted.toolTip()
        panel.frosted.click()
        assert not view.value.frosted
    finally:
        panel.deleteLater()
        qapp.processEvents()


def test_frosted_reaches_the_look_and_back_to_the_settings() -> None:
    look = caption_look(AppSettings(caption_frosted=True))
    assert look.frosted
    assert look_settings(look)["caption_frosted"] is True
    assert look_settings(caption_look(AppSettings()))["caption_frosted"] is True
    off = caption_look(AppSettings(caption_frosted=False))
    assert look_settings(off)["caption_frosted"] is False


def panel_radius(window: CaptionWindow, qapp: QApplication) -> int:
    """The corner radius its panel was last drawn with."""
    window.canvas.repaint()
    qapp.processEvents()
    kept = window.canvas._panel_kept
    assert kept is not None  # drawn once and copied, as on a screen
    radius = kept[0][-1]
    assert isinstance(radius, int)
    return radius


def test_a_frosted_panel_takes_windows_11s_corners(
    qapp: QApplication, windows: list[CaptionWindow]
) -> None:
    """Windows rounds the material to 8 px whatever is asked: the panel and
    its popover follow, so none shows past their corners; off, their own."""
    window_backdrop.install(WindowsBackdrop(lambda: WINDOWS_11, FakeDwm))
    try:
        window = shown(qapp, windows)
        assert window.frost.corner(PANEL_RADIUS) == 8
        assert panel_radius(window, qapp) == 8
        popover = SettingsPopover(window)
        popover.show()
        qapp.processEvents()
        try:
            assert popover.frost.corner(RADIUS) == 8
        finally:
            popover.close()
            shiboken6.delete(popover)
        window.set_look(replace(window.look, frosted=False))
        qapp.processEvents()
        assert window.frost.corner(PANEL_RADIUS) == PANEL_RADIUS == 12
        assert panel_radius(window, qapp) == 12
    finally:
        window_backdrop.install(window_backdrop.TINT)


def test_other_systems_keep_the_panels_own_corners(
    qapp: QApplication, material: FakeMaterial, windows: list[CaptionWindow]
) -> None:
    window = shown(qapp, windows)
    assert material.on  # frosted, by a system that takes the radius asked
    assert material.radii[-1] == round(PANEL_RADIUS * window.devicePixelRatioF())
    assert panel_radius(window, qapp) == PANEL_RADIUS


def test_gnome_is_a_plain_tint_on_a_real_window(
    qapp: QApplication, windows: list[CaptionWindow]
) -> None:
    from polyglotic_desktop.platform.linux.backdrop import KdeBlur

    window_backdrop.install(KdeBlur({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}))
    try:
        window = shown(qapp, windows)
        assert window.frost.handle == 0
        assert not window.frost._watching
        assert panel_radius(window, qapp) == PANEL_RADIUS
    finally:
        window_backdrop.install(window_backdrop.TINT)


def nothing_asked() -> Any:
    raise AssertionError("a system that can't blur was asked to")


def looks(window: CaptionWindow, qapp: QApplication) -> tuple[object, ...]:
    """All Frosted could change: Qt's window, the panel as drawn and its
    picture (the app's own grab()), and its settings menu's tint and corners."""
    window.canvas.repaint()
    qapp.processEvents()
    kept = window.canvas._panel_kept
    assert kept is not None
    seen = (window_state(window), kept[0], window.grab().toImage(), window.frost.handle)
    popover = SettingsPopover(window)
    popover.show()
    qapp.processEvents()
    try:
        frost = popover.frost
        menu: tuple[object, ...] = (frost.tint(frosted_tint()), frost.corner(RADIUS))
        menu += (frost.handle, frost._watching)
    finally:
        popover.close()
        shiboken6.delete(popover)
    return (*seen, menu, window.frost._watching)


FALLBACKS = {
    "no material (offscreen, Wayland)": lambda: window_backdrop.TINT,
    "Windows Server": lambda: WindowsBackdrop(
        lambda: WindowsSystem(26100, False, True), nothing_asked
    ),
    "Windows 10": lambda: WindowsBackdrop(
        lambda: WindowsSystem(19045, True, True), nothing_asked
    ),
    "Transparency effects off": lambda: WindowsBackdrop(
        lambda: WindowsSystem(26200, True, False), nothing_asked
    ),
    "GNOME": lambda: KdeBlur(
        {"XDG_CURRENT_DESKTOP": "GNOME", "DISPLAY": ":0"}, nothing_asked
    ),
    "Reduce transparency": lambda: MacBackdrop(lambda: FakeAppKit(reduced=True)),
}


@pytest.mark.parametrize("system", FALLBACKS)
def test_on_where_the_system_cant_blur_is_exactly_off(
    qapp: QApplication, windows: list[CaptionWindow], system: str
) -> None:
    """Frosted is on by default (the founder's mark, 2026-11-29): where the
    system can't blur, on must be today's look exactly - the window, the
    panel as drawn, its picture and its menu all as with Frosted off, and
    no system call made."""
    window_backdrop.install(FALLBACKS[system]())
    try:
        window = shown(qapp, windows, CaptionLook())  # the default: on
        assert window.look.frosted
        on = looks(window, qapp)
        window.set_look(replace(window.look, frosted=False))
        qapp.processEvents()
        off = looks(window, qapp)
        assert on == off
        assert on[-2] == (1.0, RADIUS, 0, False)  # the menu: solid, its corners
        window.set_look(replace(window.look, frosted=True))
        qapp.processEvents()
        assert looks(window, qapp) == off
    finally:
        window_backdrop.install(window_backdrop.TINT)


def test_whether_the_system_blurs_is_kept_a_while(material: FakeMaterial) -> None:
    """A look slider dragged asks many times a second: the system's answer
    is kept for `caption_window.frosted_system_read`, then read again."""
    assert window_backdrop.offered()
    material.offers = False
    assert window_backdrop.offered()  # kept
    install(tunable_config.configuration({}, {SYSTEM_READ_SEC.name: 0.0}, {}))
    try:
        assert not window_backdrop.offered()  # read again
    finally:
        install(tunable_config.configuration({}, {}, {}))
