"""The normal startup journey through the update composition boundary."""

from pathlib import Path

from tests.shell.test_shell_net import record_in_subprocess


def test_startup_checks_for_updates_before_paint_and_quits(tmp_path: Path) -> None:
    """An injected backend starts before the real window and the app quits cleanly."""
    startup = record_in_subprocess("linux_start_to_quit", tmp_path)
    started = startup["start"]
    grab = startup["notes"]["main_window_grab"]

    assert started.index("updater") < started.index("updates.check")
    assert started.index("updates.check") < started.index("desktop.show_window")
    assert grab["is_null"] is False
    assert (grab["width"], grab["height"]) > (0, 0)
    assert startup["exit_code"] == 0
    assert "updates.at_exit" in startup["stop"]
    assert "windows_deleted" in startup["stop"]
