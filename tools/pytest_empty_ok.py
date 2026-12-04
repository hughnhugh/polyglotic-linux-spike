"""Let a deliberately marker-filtered pytest shard report an empty success."""

from __future__ import annotations

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--empty-selection-ok",
        action="store_true",
        help="return success when collection selected no tests",
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Exit 5 alone is expected; collection errors and test failures stay failures."""
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED and session.config.getoption(
        "--empty-selection-ok"
    ):
        session.exitstatus = pytest.ExitCode.OK
