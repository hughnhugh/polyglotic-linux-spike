"""Qt for the view tests: one application, offscreen, so no window
appears (locally or in CI)."""

import os
from collections.abc import Callable, Iterable, Iterator

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QWidget

from polyglotic_desktop.ui.interface_language import install


@pytest.fixture(scope="session")
def qapp() -> Iterator[QApplication]:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    if not app.property("interface_language"):  # as the app starts (decision 0034):
        app.setProperty("interface_language", "en")  # English's counts, numbers
        install(app, "en")
    yield app


@pytest.fixture(autouse=True)
def close_the_tests_windows(
    retained_module_windows: list[Callable[[], Iterable[QWidget]]],
) -> Iterator[None]:
    """Destroy windows made by one test without touching broader fixtures."""
    app = QApplication.instance()
    # The widgets themselves, held until the sweep (polyglotic-hq 1850 L4):
    # `allWidgets()` makes a fresh wrapper for a widget Qt made (a combo
    # box's popup frame), so a weak reference to it died at once and the
    # sweep took that widget for the test's own.
    before = set(app.allWidgets()) if isinstance(app, QApplication) else set()
    yield
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    retained = {
        widget
        for windows in retained_module_windows
        for widget in windows()
        if shiboken6.isValid(widget)
    }
    for widget in app.topLevelWidgets():
        if (
            shiboken6.isValid(widget)
            and widget not in retained
            and widget not in before
        ):
            widget.close()
            widget.deleteLater()
    before.clear()  # nothing the test didn't make outlives it here
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(scope="module")
def retained_module_windows() -> list[Callable[[], Iterable[QWidget]]]:
    """Providers for windows created lazily but owned by module fixtures."""
    return []


@pytest.fixture(scope="module", autouse=True)
def close_the_files_windows() -> Iterator[None]:
    """A UI test file owns every top-level window it adds to the shared app."""
    app = QApplication.instance()
    before = (
        {id(widget) for widget in app.topLevelWidgets()}
        if isinstance(app, QApplication)
        else set()
    )
    yield
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    for widget in app.topLevelWidgets():
        if id(widget) not in before:
            widget.close()
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
