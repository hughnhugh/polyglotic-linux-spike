"""Frosted keeps the contrast floors (`views.frost`, polyglotic-hq 1105):
the menus' tint is just solid enough for their inks over the worst video,
the setting is on by default (the founder's mark, 2026-11-29) and
round-trips through the settings file, a file from before it comes up
frosted, and the judgement values are tunables. Plain Python."""

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from polyglotic_desktop import tunable_config
from polyglotic_desktop.core.shared.tunables import declarations, install
from polyglotic_desktop.ui.settings import AppSettings
from polyglotic_desktop.ui_next.views.caption_window import CaptionLook
from polyglotic_desktop.ui_next.views.frost import (
    MENU_TEXT_FLOOR,
    SYSTEM_CORNER_PX,
    SYSTEM_READ_SEC,
    dark_tint,
    menu_tint,
)
from polyglotic_desktop.ui_next.views.panels import BACKGROUND_CHOICES, LookView
from polyglotic_desktop.ui_next.views.presets import _mix, contrast

SURFACE = "#191d24"  # settings_popover's (it imports Qt; these don't)
INKS = ("#e9ecf2", "#a0a8b6", "#7c9cff")  # its text, notes and accent
FLOOR = MENU_TEXT_FLOOR.value
CORPUS = Path(__file__).parents[1] / "tools" / "settings_corpus" / "files"


@pytest.fixture(autouse=True)
def shipped_tunables() -> Iterator[None]:
    yield
    install(tunable_config.configuration({}, {}, {}))


def test_a_frosted_menu_keeps_every_ink_over_a_white_or_black_video() -> None:
    alpha = menu_tint(SURFACE, INKS)
    assert 0.5 < alpha < 1.0  # translucent enough to see the frost
    for video in ("#ffffff", "#000000"):
        under = _mix(video, SURFACE, alpha)
        assert all(contrast(ink, under) >= FLOOR for ink in INKS)
    # and it's the least: a step fainter, an ink fails over white
    fainter = _mix("#ffffff", SURFACE, alpha - 0.01)
    assert min(contrast(ink, fainter) for ink in INKS) < FLOOR


def test_a_menu_no_tint_can_save_stays_solid() -> None:
    assert menu_tint("#808080", ("#8a8a8a",)) == 1.0


@pytest.mark.parametrize("colour", BACKGROUND_CHOICES)
def test_every_offered_panel_colour_takes_the_dark_material(colour: str) -> None:
    assert dark_tint(colour)


def test_a_light_panel_takes_the_light_material() -> None:
    assert not dark_tint("#fff4c2")


def test_frosted_is_on_by_default() -> None:
    """The founder's mark (2026-11-29 ~18:08): the setting and the look agree."""
    assert AppSettings().caption_frosted is True
    assert CaptionLook().frosted is AppSettings().caption_frosted


def test_a_settings_file_from_before_it_comes_up_frosted() -> None:
    assert AppSettings.from_stored({}).caption_frosted is True
    raw = json.loads(
        (CORPUS / "13_v0_1_13_hotkeys_and_scopes.json").read_text(encoding="utf-8")
    )
    assert "caption_frosted" not in json.dumps(raw)  # 0.1.13's: no such key
    assert AppSettings.from_stored(raw).caption_frosted is True


def test_a_stored_off_stays_off() -> None:
    raw = json.loads(
        (CORPUS / "14_v0_1_15_frosted_off.json").read_text(encoding="utf-8")
    )
    assert raw["caption_frosted"] is False and "caption_frosted" in raw["changed"]
    assert AppSettings.from_stored(raw).caption_frosted is False


@pytest.mark.parametrize("first", [None, CaptionLook()])
def test_looks_reset_turns_frosted_back_on(first: CaptionLook | None) -> None:
    view = LookView(replace(CaptionLook(), frosted=False), first=first)
    view.reset()
    assert view.value.frosted is True


@pytest.mark.parametrize("stored", [True, False])
def test_frosted_round_trips_through_the_settings_file(stored: bool) -> None:
    read = AppSettings.from_stored({"caption_frosted": stored})
    assert read.caption_frosted is stored
    assert read.to_stored()["caption_frosted"] is stored
    again = AppSettings.from_stored(read.to_stored())
    assert again.caption_frosted is stored


@pytest.mark.parametrize("stored", ["yes", 1, None, "frosted"])
def test_a_hand_edited_value_reads_as_the_default(stored: object) -> None:
    assert AppSettings.from_stored({"caption_frosted": stored}).caption_frosted is True


def test_frosteds_judgement_values_are_tunables() -> None:
    found = declarations()
    for each, unit in (
        (MENU_TEXT_FLOOR, "contrast ratio"),
        (SYSTEM_CORNER_PX, "pixels"),
        (SYSTEM_READ_SEC, "seconds"),
    ):
        assert found[each.name] is each and each.unit == unit and "1105" in each.source
    assert (MENU_TEXT_FLOOR.default, SYSTEM_CORNER_PX.default) == (4.5, 8)
    assert SYSTEM_READ_SEC.default == 2.0


def test_a_tuned_floor_changes_the_menus_tint() -> None:
    shipped = menu_tint(SURFACE, INKS)
    install(tunable_config.configuration({}, {MENU_TEXT_FLOOR.name: 7.0}, {}))
    assert menu_tint(SURFACE, INKS) > shipped
