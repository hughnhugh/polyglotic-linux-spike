"""pytest's faulthandler on again after any test that turned it off
(polyglotic-hq 1112).

The crash trace's tests start and stop the app's own `CrashTrace`, whose
`stop` is `faulthandler.disable()`: from then on a crash printed nothing.
The 0.1.14 train's Windows checks ended with exit 1 and no trace, from a
crash in the process' native teardown that only a re-enabled faulthandler
showed (GitHub's Windows machine, 2026-11-29)."""

from __future__ import annotations

import faulthandler
import sys
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def pytests_faulthandler_kept() -> Iterator[None]:
    was = faulthandler.is_enabled()
    yield
    if was and not faulthandler.is_enabled() and sys.__stderr__ is not None:
        faulthandler.enable(sys.__stderr__, all_threads=True)
