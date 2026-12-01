"""Frosted against the display budgets (polyglotic-hq 1105; `perf.budgets`):
W1's new caption and a resize step, timed with Frosted off and on in the
same run on the same machine, each held to its budget. "On" is Windows
11's path with its DWM stubbed (`WindowsBackdrop`), so the app's own cost
is what's timed: the compositor draws the blur, not the app. The real
system calls are timed on a real window by `test_native_frost`. Each run
prints its medians for the report."""

import statistics
from collections.abc import Iterator
from dataclasses import replace
from functools import partial

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
from tests.budget_judge import Sampled, sampled, within
from tests.test_windows_backdrop import WINDOWS_11, FakeDwm
from tests.ui_next.made_up import arriving
from tests.ui_next.test_budgets import CAPTIONS, a_caption_window

from polyglotic_desktop.perf import budgets
from polyglotic_desktop.platform.windows.backdrop import WindowsBackdrop
from polyglotic_desktop.ui_next import window_backdrop
from polyglotic_desktop.ui_next.caption_window import CaptionWindow, _Drag
from polyglotic_desktop.ui_next.views.placement import Edge, Rect


@pytest.fixture(params=[False, True], ids=["frosted_off", "frosted_on"])
def w1(request: pytest.FixtureRequest, qapp: QApplication) -> Iterator[CaptionWindow]:
    window_backdrop.install(WindowsBackdrop(lambda: WINDOWS_11, FakeDwm))
    try:
        with a_caption_window(qapp) as window:
            window.set_look(replace(window.look, frosted=request.param))
            qapp.processEvents()
            assert bool(window.frost.handle) is request.param
            yield window
    finally:
        window_backdrop.install(window_backdrop.TINT)


def _say(what: str, window: CaptionWindow, medians: list[float]) -> None:
    state = "on" if window.look.frosted else "off"
    print(f"\n1105 {what} frosted {state}: median {statistics.median(medians):.3f} ms")


def test_w1_a_new_caption_frosted_or_not(w1: CaptionWindow, qapp: QApplication) -> None:
    updates = arriving(10, start=CAPTIONS)
    medians: list[float] = []

    def arrive() -> None:
        w1.view.apply(next(updates))
        w1.apply_changed(new_caption=True)
        w1.canvas.repaint()

    def run() -> Sampled:
        found = sampled(qapp, [arrive] * 10)
        medians.append(found.median)
        return found

    within(budgets.NEW_CAPTION, run)
    _say("new caption", w1, medians)


def test_w1_a_resize_step_frosted_or_not(w1: CaptionWindow, qapp: QApplication) -> None:
    start = Rect(w1.x(), w1.y(), w1.width(), w1.height())
    side = _Drag(Edge.RIGHT, QPointF(), start)
    steps = [partial(w1.resize_by, side, -9 * n, 0) for n in range(20)]
    medians: list[float] = []

    def run() -> Sampled:
        found = sampled(qapp, steps)
        medians.append(found.median)
        return found

    within(budgets.FRAME, run)
    _say("resize step", w1, medians)
