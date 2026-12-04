"""Editable shortcuts which only act inside Polyglotic windows.

These are deliberately separate from :mod:`hotkeys`: a window action is never
offered to an operating-system global-hotkey adapter, even if persisted input
or a future caller mistakenly describes its scope as ``EVERYWHERE``.
"""

from collections.abc import Mapping
from enum import StrEnum

from polyglotic_desktop.core.listening.dictation_keys import DictationKey
from polyglotic_desktop.core.listening.hotkeys import Platform, is_typing_key


class WindowAction(StrEnum):
    """Stable IDs already used by the owning window controls."""

    FIND = "find"
    BACK = "back"
    RENAME = "rename"


ORDER = tuple(WindowAction)

_DEFAULT_TEXT = {
    WindowAction.FIND: "ctrl+f",
    WindowAction.RENAME: "f2",
}

_BACK_TEXT = {
    Platform.WINDOWS: "alt+left",
    Platform.MAC: "win+bracket_left",
    Platform.LINUX: "alt+left",
}


def defaults(
    platform: Platform = Platform.WINDOWS,
) -> dict[WindowAction, DictationKey]:
    """The existing window shortcuts for ``platform``."""
    found: dict[WindowAction, DictationKey] = {}
    for action in ORDER:
        text = (
            _BACK_TEXT[platform]
            if action is WindowAction.BACK
            else _DEFAULT_TEXT[action]
        )
        key = DictationKey.parse(text)
        assert key is not None
        found[action] = key
    return found


def assignments(
    chosen: Mapping[str, str], platform: Platform = Platform.WINDOWS
) -> dict[WindowAction, DictationKey | None]:
    """Resolve saved edits by action ID; ``""`` clears an assignment.

    Unreadable values retain the default, matching the existing hotkey
    assignment contract. Duplicate keys are resolved at press time in
    ``ORDER`` so the first action owns the chord.
    """
    found: dict[WindowAction, DictationKey | None] = dict(defaults(platform))
    for action in ORDER:
        if action.value not in chosen:
            continue
        text = chosen[action.value]
        if text == "":
            found[action] = None
        elif (key := DictationKey.parse(text)) is not None:
            found[action] = key
    return found


def resolve(
    pressed: DictationKey,
    assigned: Mapping[WindowAction, DictationKey | None],
    *,
    eligible_window: bool,
    editing: bool = False,
) -> WindowAction | None:
    """Return the action for a press, only in an eligible app window.

    A typing key remains ordinary text while an editable control has focus.
    Modified commands and non-typing keys remain available there.
    """
    if not eligible_window or (editing and is_typing_key(pressed)):
        return None
    return next((action for action in ORDER if assigned.get(action) == pressed), None)
