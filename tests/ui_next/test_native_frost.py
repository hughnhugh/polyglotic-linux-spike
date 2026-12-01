"""Frosted's real system calls on a real window (polyglotic-hq 1105):
`native_frost_probe` in a process of its own on Windows' or a Mac's own
windowing (these tests' Qt is offscreen, whose windows have no native
handle), and the guard that keeps the real calls off offscreen windows."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tests import budget_judge

import polyglotic_desktop
from polyglotic_desktop.perf import budgets
from polyglotic_desktop.platform.linux.backdrop import KdeBlur
from polyglotic_desktop.ui_next import window_backdrop

PROBE = Path(__file__).with_name("native_frost_probe.py")
NATIVE = {"win32": "windows", "darwin": "cocoa"}


@pytest.mark.parametrize(
    ("platform", "real"),
    [("windows", True), ("cocoa", True), ("xcb", True), ("offscreen", False),
     ("minimal", False), ("wayland", False)],
)  # fmt: skip
def test_the_real_calls_take_only_the_systems_own_windows(
    platform: str, real: bool
) -> None:
    kde = KdeBlur({"XDG_CURRENT_DESKTOP": "KDE", "DISPLAY": ":0"})
    found = window_backdrop.native(kde, platform)
    assert (found is kde) is real
    assert found is kde or found is window_backdrop.TINT


@pytest.mark.skipif(sys.platform not in NATIVE, reason="Windows' or a Mac's own")
def test_the_real_calls_on_a_real_window() -> None:
    """GitHub's Windows Server or Mac: a real HWND or NSView, frosted and
    cleared through the real calls, within a frame."""
    source = Path(polyglotic_desktop.__file__).parents[1]
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": NATIVE[sys.platform],
        "PYTHONPATH": os.pathsep.join(
            [str(source), str(PROBE.parents[2]), os.environ.get("PYTHONPATH", "")]
        ),
    }
    done = subprocess.run(
        [sys.executable, str(PROBE)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    found = json.loads(done.stdout.strip().splitlines()[-1])
    budget_judge.NOTES.append(f"1105 native probe: {json.dumps(found)}")  # in the log
    assert found["platform"] == NATIVE[sys.platform]
    if sys.platform == "win32":
        if found["offered"]:
            assert found["native_line"] == found["line"]
            assert found["native_frosted"] == found["frosted"]
        else:
            assert found["native_line"] is None
            assert found["native_frosted"] is False
        assert found["line"].startswith("frosted: frame ")
        assert "; window " in found["line"]
        assert found["frosted"] == ("0x" not in found["line"])
        assert found["median_ms"] < budgets.FRAME.ms
    else:
        assert found["frosted"]
        assert found["on"] == [1, 0]  # one effect view, below Qt's
        assert found["follows_resize"]
        assert found["light"]
        assert found["cleared"] == [0, 0]
        assert found["frost_ms"] + found["clear_ms"] < budgets.FRAME.ms
