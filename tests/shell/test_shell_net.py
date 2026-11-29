"""The shell net (933 unit shell-2, polyglotic-hq 1008): records and pins the
exact order in which `polyglotic_desktop.main` starts parts, wires Qt signal
connections, and stops parts across:

- a normal start-to-quit run (identical on three runs);
- Linux start-to-quit (runs in Linux CI);
- a normal run with a second (`beside`) learning store;
- language-change relaunch (`packs.close`, `windows_deleted`, `copy_lock.release`,
  `relaunch_app`);
- the three early exits (`moved_to_applications`, `RestartForLanguage`,
  `NotAgreed`);
- each `--check-*` path (`--check-install`, `--check-capture`, `--check-parity`,
  `--check-tls`, `--check-release`);
- every quit path (tray Quit, closing the last window, a second copy asking the
  first to quit, an update's ordinary and forced restart, and Windows' session
  end);
- planted faults (a swapped close, a doubled `aboutToQuit` connection, and a
  doubled settings connection) that must each fail the net.

Each scenario executes `polyglotic_desktop.main.main` in a clean offscreen
subprocess against a temporary data folder, sample dictionaries and a local
stand-in server, leaving no global Qt state behind in pytest.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

# Keep `tests/conftest.py`'s `NEEDS_QT` detector aware that this file runs Qt
# (in offscreen subprocesses) so environments without libGL/libEGL skip it.
import PySide6.QtWidgets  # noqa: F401
import pytest
from tests.shell.recorder import ALL_SCENARIOS

RECORDED_PATH = Path(__file__).with_name("recorded_order.json")


def load_recorded() -> dict[str, dict[str, Any]]:
    return dict(json.loads(RECORDED_PATH.read_text(encoding="utf-8")))


def record_in_subprocess(
    scenario: str,
    work_dir: Path,
    *,
    fault: str | None = None,
) -> dict[str, Any]:
    """Run `tests.shell.recorder` in a fresh offscreen Python subprocess."""
    out = work_dir / f"{scenario}.json"
    cmd = [
        sys.executable,
        "-m",
        "tests.shell.recorder",
        scenario,
        "--work-dir",
        str(work_dir / "run"),
        "--out",
        str(out),
    ]
    if fault is not None:
        cmd.extend(["--fault", fault])
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    done = subprocess.run(
        cmd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, (
        f"recorder failed for {scenario!r} (fault={fault!r}, exit={done.returncode}):\n"
        f"STDOUT:\n{done.stdout[-2000:]}\nSTDERR:\n{done.stderr[-2000:]}"
    )
    return dict(json.loads(out.read_text(encoding="utf-8")))


def assert_matches_net(
    recorded: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    """Assert a recorded trace matches the committed shell-net baseline."""
    name = expected["scenario"]
    assert recorded["exit_code"] == expected["exit_code"], (
        f"{name}: exit_code mismatch: got {recorded['exit_code']!r}, "
        f"expected {expected['exit_code']!r}"
    )
    assert recorded["start"] == expected["start"], (
        f"{name}: start order mismatch:\n"
        f"  got:      {recorded['start']}\n"
        f"  expected: {expected['start']}"
    )
    assert recorded["stop"] == expected["stop"], (
        f"{name}: stop order mismatch:\n"
        f"  got:      {recorded['stop']}\n"
        f"  expected: {expected['stop']}"
    )
    if "connections" in expected:
        got_conn = recorded.get("connections", {})
        exp_conn = expected["connections"]
        if got_conn != exp_conn:
            diffs = [
                f"  {key}: got {got_conn.get(key)!r}, expected {exp_conn.get(key)!r}"
                for key in sorted(set(got_conn) | set(exp_conn))
                if got_conn.get(key) != exp_conn.get(key)
            ]
            raise AssertionError(f"{name}: connections mismatch:\n" + "\n".join(diffs))
    if "notes" in expected:
        assert recorded.get("notes") == expected["notes"], (
            f"{name}: notes mismatch:\n"
            f"  got:      {recorded.get('notes')}\n"
            f"  expected: {expected['notes']}"
        )


def test_recorded_baseline_covers_all_scenarios() -> None:
    recorded = load_recorded()
    assert tuple(recorded) == ALL_SCENARIOS


def test_normal_run_is_identical_across_three_runs(tmp_path: Path) -> None:
    """Criterion 0.11: the normal start-to-quit order is identical on three
    independent runs and matches the committed shell-net baseline."""
    expected = load_recorded()["normal_tray_quit"]
    runs = [
        record_in_subprocess("normal_tray_quit", tmp_path / f"run-{index}")
        for index in range(3)
    ]
    assert runs[0] == runs[1] == runs[2]
    assert_matches_net(runs[0], expected)

    stop = runs[0]["stop"]
    assert stop.index("second_starts.close") < stop.index("timer.resending.stop")
    assert stop.index("pipeline.stop") < stop.index("connection.close")
    assert stop.index("interface.close") < stop.index("store.close")
    assert stop.index("connection.close") < stop.index("outbox.close")
    assert stop.index("outbox.close") < stop.index("learning_store.close")
    assert stop.index("learning_store.close") < stop.index("packs.close")
    assert stop.index("packs.close") < stop.index("windows_deleted")
    # Today, DesktopApp._quit() calls desktop.close() before app.exit(0), and
    # stop() calls desktop.close() a second time on aboutToQuit.
    assert stop.count("desktop.close") == 2


def test_linux_start_to_quit(tmp_path: Path) -> None:
    """Acceptance #3: a full start-to-quit run executes and passes in Linux CI."""
    expected = load_recorded()["linux_start_to_quit"]
    recorded = record_in_subprocess("linux_start_to_quit", tmp_path)
    assert_matches_net(recorded, expected)
    assert recorded["exit_code"] == 0
    assert "packs.close" in recorded["stop"]
    assert "windows_deleted" in recorded["stop"]


def test_normal_run_with_beside_closes_beside_after_primary_and_before_packs(
    tmp_path: Path,
) -> None:
    expected = load_recorded()["normal_with_beside"]
    recorded = record_in_subprocess("normal_with_beside", tmp_path)
    assert_matches_net(recorded, expected)
    stop = recorded["stop"]
    assert (
        stop.index("learning_store.close")
        < stop.index("beside_learning_store_1.close")
        < stop.index("packs.close")
    )


def test_language_relaunch_releases_lock_and_relaunches_after_windows_deleted(
    tmp_path: Path,
) -> None:
    expected = load_recorded()["language_relaunch"]
    recorded = record_in_subprocess("language_relaunch", tmp_path)
    assert_matches_net(recorded, expected)
    stop = recorded["stop"]
    assert (
        stop.index("packs.close")
        < stop.index("windows_deleted")
        < stop.index("copy_lock.release")
        < stop.index("relaunch_app")
    )
    # restart_for_language() checks may_quit(), then desktop.quit.trigger()
    # invokes DesktopApp._quit() which checks may_quit() a second time.
    assert stop.count("desktop.may_quit") == 2


@pytest.mark.parametrize(
    "scenario",
    [
        "early_exit_moved_to_applications",
        "early_exit_restart_for_language",
        "early_exit_not_agreed",
    ],
)
def test_early_exits_match_recorded_order(scenario: str, tmp_path: Path) -> None:
    expected = load_recorded()[scenario]
    recorded = record_in_subprocess(scenario, tmp_path)
    assert_matches_net(recorded, expected)


@pytest.mark.parametrize(
    "scenario",
    [
        "check_install",
        "check_capture_non_windows",
        "check_capture_windows",
        "check_parity_non_macos",
        "check_tls",
        "check_release",
    ],
)
def test_check_paths_match_recorded_order(scenario: str, tmp_path: Path) -> None:
    expected = load_recorded()[scenario]
    recorded = record_in_subprocess(scenario, tmp_path)
    assert_matches_net(recorded, expected)


@pytest.mark.parametrize(
    "scenario",
    [
        "quit_close_last_window_with_tray",
        "quit_close_last_window_no_tray_quit",
        "quit_close_last_window_no_tray_keep",
        "quit_close_last_window_neither",
        "quit_second_copy_asks_quit",
        "quit_second_copy_second_process_show",
        "quit_second_copy_cli_flag",
        "quit_update_restart_windows",
        "quit_update_restart_linux",
        "quit_update_restart_forced",
        "quit_windows_session_end",
    ],
)
def test_quit_paths_match_recorded_order(scenario: str, tmp_path: Path) -> None:
    expected = load_recorded()[scenario]
    recorded = record_in_subprocess(scenario, tmp_path)
    assert_matches_net(recorded, expected)


def test_planted_swapped_close_fails(tmp_path: Path) -> None:
    """Acceptance #4: swapping two close calls in `stop()` must fail the net."""
    expected = load_recorded()["normal_tray_quit"]
    mutated = record_in_subprocess("normal_tray_quit", tmp_path, fault="swapped_close")
    with pytest.raises(AssertionError, match="stop order mismatch"):
        assert_matches_net(mutated, expected)


def test_planted_doubled_about_to_quit_fails(tmp_path: Path) -> None:
    """Acceptance #4: doubling `app.aboutToQuit.connect(stop)` must fail both
    the stop-order check and the signal receiver-count check."""
    expected = load_recorded()["normal_tray_quit"]
    mutated = record_in_subprocess(
        "normal_tray_quit", tmp_path, fault="doubled_about_to_quit"
    )
    assert (
        mutated["connections"]["app.aboutToQuit()"]
        == expected["connections"]["app.aboutToQuit()"] + 1
    )
    with pytest.raises(AssertionError, match="stop order mismatch"):
        assert_matches_net(mutated, expected)


def test_planted_doubled_connection_fails(tmp_path: Path) -> None:
    """Acceptance #4: doubling a wiring `.connect(...)` in `_start_and_run`
    must fail the net even when the stop list itself is unchanged."""
    expected = load_recorded()["normal_tray_quit"]
    mutated = record_in_subprocess(
        "normal_tray_quit", tmp_path, fault="doubled_connection"
    )
    assert mutated["stop"] == expected["stop"]
    with pytest.raises(AssertionError, match=r"desktop\.settings\.changed\(\)"):
        assert_matches_net(mutated, expected)
