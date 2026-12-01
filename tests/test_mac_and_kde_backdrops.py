"""A Mac's and KDE's frosted material (`platform.macos.backdrop`,
`platform.linux.backdrop`; polyglotic-hq 1105) through fakes of their
system calls: where each blurs and where it's a plain tint (Reduce
transparency, GNOME, no compositor), the KDE region's rounded shape, and
that clearing takes everything away. Pure Python: runs on any OS."""

from dataclasses import dataclass, field

import pytest

from polyglotic_desktop.platform.linux.backdrop import (
    KdeBlur,
    Rect,
    kde_session,
    rounded_region,
)
from polyglotic_desktop.platform.macos.backdrop import MacBackdrop

VIEW = 0x6000_0123_4560
SIZE = (800, 260)


# -- KDE ---------------------------------------------------------------------------


def covered(rects: list[Rect]) -> set[tuple[int, int]]:
    return {
        (x, y)
        for rx, ry, w, h in rects
        for x in range(rx, rx + w)
        for y in range(ry, ry + h)
    }


def test_the_region_is_the_panel_rounded_at_its_corners() -> None:
    rects = rounded_region((40, 30), 12)
    pixels = covered(rects)
    assert len(pixels) == sum(w * h for _, _, w, h in rects)  # no overlaps
    assert (0, 0) not in pixels and (39, 29) not in pixels  # corners left out
    assert (12, 0) in pixels and (0, 12) in pixels and (20, 15) in pixels
    assert all(0 <= x < 40 and 0 <= y < 30 for x, y in pixels)
    # mirrored: the same shape top and bottom, left and right
    assert (
        pixels == {(39 - x, y) for x, y in pixels} == {(x, 29 - y) for x, y in pixels}
    )
    # every pixel whose centre is inside the 12 px quarter circle at a corner
    inside = {
        (x, y)
        for x in range(12)
        for y in range(12)
        if (12 - x - 0.5) ** 2 + (12 - y - 0.5) ** 2 <= 144
    }
    assert {(x, y) for x, y in pixels if x < 12 and y < 12} == inside


@pytest.mark.parametrize(
    ("size", "radius"), [((10, 4), 12), ((300, 100), 0), ((0, 5), 3)]
)
def test_a_region_that_cant_round_is_what_fits(
    size: tuple[int, int], radius: int
) -> None:
    rects = rounded_region(size, radius)
    assert covered(rects) <= {(x, y) for x in range(size[0]) for y in range(size[1])}
    if radius == 0:
        assert rects == [(0, 0, *size)]


@pytest.mark.parametrize(
    ("desktop", "kde"),
    [("KDE", True), ("kde:plasma", True), ("KDE:Plasma", True), ("GNOME", False),
     ("ubuntu:GNOME", False), ("", False)],
)  # fmt: skip
def test_kde_is_told_apart_from_gnome(desktop: str, kde: bool) -> None:
    assert kde_session({"XDG_CURRENT_DESKTOP": desktop}) is kde


@dataclass
class FakeX11:
    announced: bool = True
    regions: dict[int, list[Rect]] = field(default_factory=dict)
    sets: int = 0

    def blur_announced(self) -> bool:
        return self.announced

    def set_region(self, window: int, rects: list[Rect]) -> bool:
        self.sets += 1
        self.regions[window] = rects
        return True

    def delete_region(self, window: int) -> None:
        self.regions.pop(window, None)


KDE = {"XDG_CURRENT_DESKTOP": "KDE", "DISPLAY": ":0"}


def test_kde_blurs_the_panels_shape_and_follows_its_size() -> None:
    x11 = FakeX11()
    blur = KdeBlur(KDE, lambda: x11)
    assert blur.offered() and not blur.rounds_corners()  # the panel's own shape
    assert blur.frost(VIEW, True, 12, SIZE)
    assert x11.regions[VIEW] == rounded_region(SIZE, 12)
    assert blur.frost(VIEW, True, 12, SIZE) and x11.sets == 1  # unchanged: not asked
    assert blur.frost(VIEW, True, 12, (820, 260))  # resized: asked again
    assert x11.regions[VIEW] == rounded_region((820, 260), 12)
    blur.clear(VIEW)
    assert x11.regions == {}


@pytest.mark.parametrize(
    ("environ", "announced"),
    [
        ({"XDG_CURRENT_DESKTOP": "GNOME", "DISPLAY": ":0"}, True),  # GNOME: no blur
        ({"XDG_CURRENT_DESKTOP": "KDE"}, True),  # no X display
        (KDE, False),  # KWin's blur effect off, or no compositor
    ],
)
def test_elsewhere_it_is_a_plain_tint(environ: dict[str, str], announced: bool) -> None:
    x11 = FakeX11(announced=announced)
    blur = KdeBlur(environ, lambda: x11)
    assert not blur.offered()
    assert not blur.frost(VIEW, True, 12, SIZE)
    assert x11.regions == {}


def test_gnome_never_opens_the_display() -> None:
    def no_x11() -> FakeX11:
        raise AssertionError("asked X11 on GNOME")

    assert not KdeBlur(
        {"XDG_CURRENT_DESKTOP": "GNOME", "DISPLAY": ":0"}, no_x11
    ).offered()


# -- a Mac -------------------------------------------------------------------------


@dataclass
class FakeAppKit:
    reduced: bool = False
    effects: dict[int, tuple[int, bool, float]] = field(default_factory=dict)
    """Each effect view: the Qt view it's under, dark, its corners (points)."""
    made: int = 0

    def reduce_transparency(self) -> bool:
        return self.reduced

    def scale(self, view: int) -> float:
        return 2.0  # a Retina screen

    def add_effect(self, view: int, dark: bool, radius: float) -> int:
        self.made += 1
        effect = 0x7000 + self.made
        self.effects[effect] = (view, dark, radius)
        return effect

    def set_dark(self, effect: int, dark: bool) -> None:
        view, _, radius = self.effects[effect]
        self.effects[effect] = (view, dark, radius)

    def remove_effect(self, effect: int) -> None:
        del self.effects[effect]


def test_a_mac_puts_one_effect_view_under_the_window() -> None:
    appkit = FakeAppKit()
    mac = MacBackdrop(lambda: appkit)
    assert mac.offered() and not mac.rounds_corners()  # the panel's own radius
    assert mac.frost(VIEW, True, 24, SIZE)  # 12 points on a Retina screen
    assert list(appkit.effects.values()) == [(VIEW, True, 12.0)]
    assert mac.frost(VIEW, True, 24, (820, 260)) and appkit.made == 1  # it follows
    assert mac.frost(VIEW, False, 24, SIZE)  # a light tint: the light material
    assert list(appkit.effects.values()) == [(VIEW, False, 12.0)]
    mac.clear(VIEW)
    mac.clear(VIEW)
    assert appkit.effects == {}


def test_reduce_transparency_makes_it_a_plain_tint() -> None:
    appkit = FakeAppKit(reduced=True)
    mac = MacBackdrop(lambda: appkit)
    assert not mac.offered()
    assert not mac.frost(VIEW, True, 24, SIZE)
    assert appkit.effects == {}
