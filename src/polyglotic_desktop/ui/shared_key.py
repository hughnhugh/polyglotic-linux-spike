"""One key for dictation and Type theirs: a hold dictates; a tap, then a hold, types what they said.

Moved here from `ui.respeaking` when legacy re-speaking was retired (unit
1871, DECISIONS #301); `main` hands it dictation's and Type theirs' holds.
"""

import time
from collections.abc import Callable
from typing import Protocol

from polyglotic_desktop.core.listening.respeaking import KeyGesture, Use
from polyglotic_desktop.ui.settings import Settings


class Held(Protocol):
    """A key's three calls, as `Dictating` takes them."""

    def key_down(self) -> None: ...

    def key_up(self) -> None: ...

    def key_other(self) -> None: ...


class SharedKey:
    """One key for dictation and Type theirs - optional (polyglotic-hq
    567): a hold dictates, as before; a tap, then a hold, types what the
    other person said (`core.listening.respeaking.KeyGesture`). Shared only
    while Type theirs is on and has no key of its own; legacy re-speaking
    in an older file is never read (1871). Its calls come on the key's own
    thread, as the key's do, and go on to the one the hold is for."""

    def __init__(
        self,
        dictating: Held,
        theirs: Held,
        settings: Settings,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._dictating, self._theirs = dictating, theirs
        self._settings, self._clock = settings, clock
        self._gesture = KeyGesture()

    def _shared(self) -> bool:
        value = self._settings.value
        return value.type_theirs and not value.respeak_key

    def down(self) -> None:
        use = self._gesture.down(
            self._clock(), self._settings.value.dictation, self._shared()
        )
        if use is Use.DICTATE:
            self._dictating.key_down()
        elif use is Use.RESPEAK:
            self._theirs.key_down()

    def up(self) -> None:
        use, tap = self._gesture.up(self._clock())
        if use is Use.DICTATE:
            if tap and self._shared():  # half of a tap and a hold: nothing said
                self._dictating.key_other()
            self._dictating.key_up()
        elif use is Use.RESPEAK:
            self._theirs.key_up()

    def other(self) -> None:
        """Another key with it held alone: a shortcut, for the one held."""
        self._gesture.other()
        if self._gesture.use is Use.DICTATE:
            self._dictating.key_other()
        elif self._gesture.use is Use.RESPEAK:
            self._theirs.key_other()
