"""Frosted: the system's blurred material under a caption window's tint and
its menus' (polyglotic-hq 1105; `ui_next.window_backdrop` puts it there).

Legibility comes first. The compositor's blur sits *under* the tint, and a
blurred scene is never lighter than the white or darker than the black a
translucent panel is already checked over (`presets.VIDEOS`,
`tone.floor_alpha`, `presets.minimum_panel_opacity`): Frosted changes
nothing those floors decide, so a caption window keeps the learner's tint
and opacity as they are. The menus, solid until now, become a tint just
solid enough for every ink on them to keep `MENU_TEXT_FLOOR` over the
worst video (`menu_tint`).
"""

from functools import lru_cache

from polyglotic_desktop.core.shared.tunables import tunable
from polyglotic_desktop.ui_next.views.presets import (
    AA_TEXT,
    contrast,
    minimum_panel_opacity,
)

MENU_TEXT_FLOOR = tunable(
    "caption_window.frosted_menu_text_floor",
    AA_TEXT,
    "contrast ratio",
    (3.0, 7.0),
    source="1105: normal text's WCAG 2.2 floor, 4.5, since a menu's text is small",
)
"""The contrast every ink on a frosted menu keeps over its tint, seen over
a white or a black video (`menu_tint`; WCAG 2.2 ratios run 1-21)."""

SYSTEM_CORNER_PX = tunable(
    "caption_window.frosted_system_corner",
    8,
    "pixels",
    (0.0, 16.0),
    source=(
        "1105: Windows 11 rounds a top-level window and its material to 8 px "
        "(Microsoft, Geometry in Windows 11, read 2026-11-29)"
    ),
)
"""A frosted panel's and menu's corner radius, logical px, where the system
rounds the material itself (`ports.system.WindowBackdrop.rounds_corners`:
Windows 11): matching it, so no material shows past the panel's corners.
Microsoft's "Apply rounded corners in desktop apps" (read 2026-11-29) says
a window with per-pixel alpha, as Qt's translucent ones are, can't be
rounded: the founder's preview shows which (the `frosted:` log line names
the window's layering)."""

SYSTEM_READ_SEC = tunable(
    "caption_window.frosted_system_read",
    2.0,
    "seconds",
    (0.0, 60.0),
    source="1105: a look changes many times a second while a slider moves",
)
"""How long whether the system blurs (`window_backdrop.offered`: Windows'
Transparency effects, a Mac's Reduce transparency) is kept before it's
read again; 0 reads it every time."""


def dark_tint(colour: str) -> bool:
    """Whether the material under `colour` ("#rrggbb") should be the
    system's dark one: white reads better on it than black does."""
    return contrast("#ffffff", colour) >= contrast("#000000", colour)


def menu_tint(surface: str, inks: tuple[str, ...], floor: float | None = None) -> float:
    """The least opacity (0-1, in steps of 0.01) of a frosted menu's
    `surface` at which every one of `inks` keeps `floor` (`MENU_TEXT_FLOOR`
    if None) over it, seen over a white or a black video; 1.0 (solid, as
    before) if none less does."""
    return _menu_tint(surface, inks, MENU_TEXT_FLOOR.value if floor is None else floor)


@lru_cache(maxsize=64)
def _menu_tint(surface: str, inks: tuple[str, ...], floor: float) -> float:
    return max(
        (minimum_panel_opacity(surface, ink, ink, floor) for ink in inks), default=1.0
    )
