"""The file-level guard against Qt windows surviving their tests."""

from pathlib import Path

import pytest
from tests import windows_left

pytest_plugins = ("pytester",)


def _can_import_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    assert windows_left.__file__ is not None
    monkeypatch.setenv("PYTHONPATH", str(Path(windows_left.__file__).parents[1]))


def test_a_file_that_leaves_a_window_fails_with_its_class_and_test(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    _can_import_plugin(monkeypatch)
    pytester.makeconftest('pytest_plugins = ("tests.windows_left",)')
    pytester.makepyfile(
        test_leaker="""
        from PySide6.QtWidgets import QApplication, QWidget

        app = QApplication.instance() or QApplication([])
        left_open = None

        def test_leaks_one_window():
            global left_open
            left_open = QWidget()
            left_open.show()
        """
    )

    result = pytester.runpytest_subprocess("-q")

    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(
        [
            "*test file left 1 top-level Qt window(s):*",
            "*PySide6.QtWidgets.QWidget*test_leaker.py::test_leaks_one_window*",
        ]
    )


def test_a_leaking_ui_file_is_reported_then_swept(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    _can_import_plugin(monkeypatch)
    pytester.makeconftest('pytest_plugins = ("tests.windows_left",)')
    ui = pytester.path / "ui"
    ui.mkdir()
    (ui / "conftest.py").write_text(
        """
from collections.abc import Iterator
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="module", autouse=True)
def close_the_files_windows() -> Iterator[None]:
    app = QApplication.instance() or QApplication([])
    before = {id(widget) for widget in app.topLevelWidgets()}
    yield
    for widget in app.topLevelWidgets():
        if id(widget) not in before:
            widget.close()
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
""",
        encoding="utf-8",
    )
    (ui / "test_leaker.py").write_text(
        """
from PySide6.QtWidgets import QApplication, QWidget
left_open = None

def test_leaks_one_window():
    global left_open
    left_open = QWidget()
    left_open.show()
""",
        encoding="utf-8",
    )

    result = pytester.runpytest_subprocess("-q", "ui")

    result.assert_outcomes(passed=1, warnings=1)
    result.stdout.fnmatch_lines(
        [
            "*test file swept 1 top-level Qt window(s):*QWidget*ui/test_leaker.py::test_leaks_one_window*",
            "*top test files whose Qt windows were swept*",
            "1  ui/test_leaker.py:*QWidget*ui/test_leaker.py::test_leaks_one_window*",
            "top-level Qt windows alive at session end: 0",
        ]
    )


def test_a_leaking_window_making_tools_file_is_reported_then_swept(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    _can_import_plugin(monkeypatch)
    pytester.makeconftest('pytest_plugins = ("tests.windows_left",)')
    tools = pytester.path / "tools"
    tools.mkdir()
    (tools / "conftest.py").write_text(
        """
from collections.abc import Iterator
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="module", autouse=True)
def close_the_files_windows() -> Iterator[None]:
    app = QApplication.instance() or QApplication([])
    before = {id(widget) for widget in app.topLevelWidgets()}
    yield
    for widget in app.topLevelWidgets():
        if id(widget) not in before:
            widget.close()
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
""",
        encoding="utf-8",
    )
    (tools / "test_ui_lab_open_beta.py").write_text(
        """
from PySide6.QtWidgets import QWidget
left_open = None

def test_leaks_one_window():
    global left_open
    left_open = QWidget()
    left_open.show()
""",
        encoding="utf-8",
    )

    result = pytester.runpytest_subprocess(
        "-q", "-p", "no:cacheprovider", "tools/test_ui_lab_open_beta.py"
    )

    result.assert_outcomes(passed=1, warnings=1)
    result.stdout.fnmatch_lines(
        [
            "*test file swept 1 top-level Qt window(s):*QWidget*tools/test_ui_lab_open_beta.py::test_leaks_one_window*",
            "1  tools/test_ui_lab_open_beta.py:*QWidget*tools/test_ui_lab_open_beta.py::test_leaks_one_window*",
            "top-level Qt windows alive at session end: 0",
        ]
    )


def test_ui_report_works_without_pytest_cache(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("POLYGLOTIC_WINDOWS_LEFT_REPORT", raising=False)
    _can_import_plugin(monkeypatch)
    pytester.makeconftest('pytest_plugins = ("tests.windows_left",)')
    ui = pytester.path / "ui"
    ui.mkdir()
    (ui / "conftest.py").write_text(
        """
from collections.abc import Iterator
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="module", autouse=True)
def close_the_files_windows() -> Iterator[None]:
    app = QApplication.instance() or QApplication([])
    before = {id(widget) for widget in app.topLevelWidgets()}
    yield
    for widget in app.topLevelWidgets():
        if id(widget) not in before:
            widget.close()
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
""",
        encoding="utf-8",
    )
    (ui / "test_leaker.py").write_text(
        """
from PySide6.QtWidgets import QApplication, QWidget
left_open = None

def test_leaks_one_window():
    global left_open
    left_open = QWidget()
    left_open.show()
""",
        encoding="utf-8",
    )
    pytester.makepyfile(
        test_clean="""
        def test_does_not_use_qt():
            pass
        """
    )

    result = pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider")

    result.assert_outcomes(passed=2, warnings=1)
    result.stdout.fnmatch_lines(
        [
            "*test file swept 1 top-level Qt window(s):*QWidget*ui/test_leaker.py::test_leaks_one_window*",
            "*top test files whose Qt windows were swept*",
            "1  ui/test_leaker.py:*QWidget*ui/test_leaker.py::test_leaks_one_window*",
            "top-level Qt windows alive at session end: 0",
        ]
    )


def test_a_non_qt_run_does_not_load_qt(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _can_import_plugin(monkeypatch)
    pytester.makeconftest('pytest_plugins = ("tests.windows_left",)')
    pytester.makepyfile(
        test_plain="""
        import sys

        def test_first_plain_test():
            assert "PySide6" not in sys.modules

        def test_plugin_did_not_load_qt_after_the_first_call():
            assert "PySide6" not in sys.modules
        """
    )

    result = pytester.runpytest_subprocess("-q")

    result.assert_outcomes(passed=2)


def test_a_file_that_deletes_its_window_passes(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    _can_import_plugin(monkeypatch)
    pytester.makeconftest('pytest_plugins = ("tests.windows_left",)')
    pytester.makepyfile(
        test_clean="""
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication, QWidget

        app = QApplication.instance() or QApplication([])

        def test_deletes_its_window():
            window = QWidget()
            window.show()
            window.close()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        """
    )

    result = pytester.runpytest_subprocess("-q")

    result.assert_outcomes(passed=1)
