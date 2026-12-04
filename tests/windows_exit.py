"""On Windows a pytest run ends as the app ends itself: with the run's own
status, at once, once pytest has finished (polyglotic-hq 1112).

Everything the run writes is done by then: the summary (the budget tests'
among it), the JUnit report, the cache and the clean-up of older temporary
folders all happen in or before `pytest_sessionfinish`, and this is the last
`pytest_unconfigure`. What it skips is Python's and the libraries' own
teardown: a whole-suite run leaves thousands of the tests' windows behind,
and on Windows Qt's native teardown then crashed after every test had passed
(GitHub's Windows machine, 2026-11-29: "Fatal Python error: Aborted", then
access violations, no Python frame), so the checks ended non-zero - 1 on the
second PC - with nothing printed. The app's quit ends that way for the same
reason (`run_health.hard_exit`, polyglotic-hq 1009).
"""

from __future__ import annotations

import sys

import pytest

SESSION = pytest.StashKey[pytest.Session]()


@pytest.hookimpl(tryfirst=True)
def pytest_sessionfinish(session: pytest.Session) -> None:
    """The session kept, to read its status once it's final (a `pytest.exit`
    during the session's finish still changes it)."""
    session.config.stash[SESSION] = session


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config: pytest.Config) -> None:
    session = config.stash.get(SESSION, None)
    if sys.platform != "win32" or session is None:
        return  # elsewhere, or a run that never got that far: as pytest ends it
    for stream in (sys.stdout, sys.stderr, sys.__stdout__, sys.__stderr__):
        try:
            if stream is not None:
                stream.flush()
        except (OSError, ValueError):
            pass  # closed by a test: nothing of the run's own is waiting there
    from polyglotic_desktop.adapters.run_health import hard_exit

    hard_exit(int(session.exitstatus))
