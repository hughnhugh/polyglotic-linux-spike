"""The permanent motion gate. The same streams are inputs for the Rust replay."""

import string
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import shiboken6
from PySide6.QtWidgets import QApplication
from tests.ui_next.line_replay import FIXTURES, FRAME, load, measure
from tests.ui_next.paint_detector import (
    PaintDetector,
    RowTrackKey,
    fast_2x_caption_stream,
)
from tests.ui_next.test_caption_window import window_of
from tools.scene_replay.streams import line_update

from polyglotic_desktop.core.listening.display import RowKind
from polyglotic_desktop.ui_next.caption_surface import PAD
from polyglotic_desktop.ui_next.caption_window import CaptionWindow
from polyglotic_desktop.ui_next.views.caption_window import CaptionLook
from polyglotic_desktop.ui_next.views.cards import GLIDE_FASTEST
from polyglotic_desktop.ui_next.views.row_positions import run_on_stack

CASES = [*string.ascii_lowercase[:14], "motion"]


def _event(
    t: float,
    key: int,
    said: str,
    *,
    live: bool,
    translation: str = "",
    links: list[dict[str, list[int]]] | None = None,
) -> dict[str, Any]:
    return {
        "t": t,
        "key": key,
        "source": "video",
        "live": live,
        "language": "es",
        "clauses": [
            {
                "said": said,
                "words": said.split(),
                "reading": [],
                "translation": translation,
                "links": links or [],
            }
        ],
    }


def test_shared_contract_is_input_only_and_has_a_to_n_plus_ten_moments() -> None:
    for case in CASES:
        events = load(FIXTURES / f"{case}.json")["events"]
        assert events and [e["t"] for e in events] == sorted(e["t"] for e in events)
        for event in events:
            assert set(event) >= {"t", "key", "source", "live", "clauses"}
            for clause in event["clauses"]:
                assert set(clause) == {
                    "said",
                    "words",
                    "reading",
                    "translation",
                    "links",
                }
    motion = load(FIXTURES / "motion.json")
    assert len({e["moment"] for e in motion["events"] if e.get("moment")}) == 10


@pytest.mark.parametrize("case", CASES)
def test_real_window_has_no_line_discontinuity(qapp: QApplication, case: str) -> None:
    result = measure(load(FIXTURES / f"{case}.json"), qapp)
    assert result.jump == result.vanished == result.orphaned == 0, result
    assert result.peak_speed <= GLIDE_FASTEST.value + 1e-6, result
    assert result.bursts <= int(case == "m")


def test_real_window_2x_stream_has_no_blink_vanish_or_jump_back(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Sixty seconds at the founder's 2x rates, checked pixel-by-pixel on every paint."""
    stream = fast_2x_caption_stream(seed=1400, duration=60.0)
    detector = PaintDetector(strip_dir=tmp_path / "strips_2x")
    result = measure(stream, qapp, observe=detector.observe)
    report = detector.report()
    assert report.frames >= 59 * 60
    assert report.ok, (
        f"blinks={report.blinks}, vanishes={report.vanishes}, "
        f"jump_backs={report.jump_backs}; "
        f"first={report.events[:5]}; strips={[str(p) for p in report.strips]}"
    )
    assert result.vanished == result.jump == 0, result


def test_detector_rejects_one_hidden_row_frame(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Control: hiding one visible row for one frame in the real window fails the detector."""
    stream = fast_2x_caption_stream(seed=1400, duration=6.0)
    detector = PaintDetector(strip_dir=tmp_path / "strips_control")
    target: RowTrackKey | None = None
    planted_frame: int | None = None
    planted_done = False

    def observe_with_planted_flash(window: CaptionWindow, now: float) -> None:
        nonlocal target, planted_frame, planted_done
        frame_index = len(detector.snapshots)
        detector.observe(window, now)
        snapshot = detector.snapshots[-1]
        if planted_frame is not None and frame_index == planted_frame:
            monkeypatch.undo()
            planted_done = True
            return
        if target is None and now >= 2.2:
            picked = next(
                (
                    key
                    for key, obs in snapshot.rows.items()
                    if obs.inked
                    and key[0] < max(snapshot.live_captions)
                    and obs.clause_top >= PAD + 35.0
                    and obs.bottom <= snapshot.foot_edge - 35.0
                ),
                None,
            )
            if picked is not None:
                target = picked
                planted_frame = frame_index + 1
                real_paint = window.canvas.engine.paint

                def hide_target_row(
                    painter: Any,
                    line: Any,
                    laid: Any,
                    at: Any,
                    ink: Any,
                    marks: Any = None,
                    *,
                    pair_opacity: dict[int, float] | None = None,
                ) -> None:
                    if line.key == picked[0]:
                        kept = tuple(
                            r
                            for r in laid.rows
                            if (line.key, r.row.clause, r.row.kind, r.visual_line)
                            != picked
                        )
                        laid = replace(laid, rows=kept, link_paint=None)
                    real_paint(
                        painter,
                        line,
                        laid,
                        at,
                        ink,
                        marks,
                        pair_opacity=pair_opacity,
                    )

                monkeypatch.setattr(window.canvas.engine, "paint", hide_target_row)

    measure(stream, qapp, observe=observe_with_planted_flash)
    report = detector.report()
    assert planted_done, "control never found an in-view row to hide"
    assert (report.blinks, report.vanishes, report.jump_backs) == (1, 1, 0), report
    assert report.strips and report.strips[0].is_file()
    assert report.strips[0].stat().st_size > 0
    with pytest.raises(AssertionError):
        assert report.ok


def test_fading_wrapped_row_is_not_rehidden_when_next_caption_arrives(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Cause 1: a wrapped row already fading in must never re-hide on a fast arrival."""
    long_line = (
        "Cuando termina la lluvia salen las bicicletas por toda la avenida "
        "principal del barrio hacia el puerto viejo."
    )
    look = replace(
        CaptionLook(), lab=replace(CaptionLook().lab, arrival_gap=0, line_gap=0)
    )
    window = window_of(qapp, captions=0, look=look, show_mic=True)
    detector = PaintDetector(strip_dir=tmp_path / "strips_wrap_fade")
    try:
        window.resize(460, 460)
        qapp.processEvents()
        now = 0.0
        window.clock = lambda: now
        sent_next = False
        with patch(
            "polyglotic_desktop.ui_next.caption_window.reduced_motion",
            return_value=False,
        ):

            def step(frames: int) -> None:
                nonlocal now
                for _ in range(frames):
                    now += FRAME
                    window._tick()
                    window.canvas.repaint()
                    detector.observe(window, now)

            window.receive(
                line_update(
                    _event(
                        now,
                        1,
                        "El tren sale temprano desde la estacion central.",
                        live=False,
                        translation="The train leaves early from the central station.",
                    )
                )
            )
            step(60)
            window.receive(
                line_update(
                    _event(
                        now,
                        2,
                        "Cuando termina la lluvia",
                        live=True,
                        translation="When the rain ends.",
                    )
                )
            )
            step(60)
            # Grow caption 2 onto wrapped lines while its translation stays below;
            # the new wrapped row enters _wrap_fades and starts fading in once clear.
            window.receive(
                line_update(
                    _event(
                        now,
                        2,
                        long_line,
                        live=True,
                        translation="When the rain ends.",
                    )
                )
            )
            for _ in range(120):
                step(1)
                snap = detector.snapshots[-1]
                fading = [
                    key
                    for key, since in window._wrap_fades.items()
                    if key[0] == 2
                    and isinstance(since, float)
                    and since > 0.0
                    and snap.rows.get((key[0], 0, RowKind.ORIGINAL, key[1][1]))
                    is not None
                    and snap.rows[(key[0], 0, RowKind.ORIGINAL, key[1][1])].inked
                ]
                if fading and not sent_next:
                    sent_next = True
                    # Deliver caption 3 mid-fade so caption 2's translation sweep
                    # crosses the fading wrapped row's box.
                    window.receive(
                        line_update(
                            _event(
                                now,
                                3,
                                "Abrimos el mapa azul para revisar cada ruta.",
                                live=False,
                                translation="We open the blue map to review each route.",
                            )
                        )
                    )
                    break
            assert sent_next, "wrapped row never entered mid-fade state"
            step(90)
        assert window.bursts == 0
        report = detector.report()
        assert report.ok, report
    finally:
        window.close()
        shiboken6.delete(window)


def test_dismissed_top_row_does_not_flash_back_when_next_glide_starts(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Cause 2: rows dismissed at the top at rest must stay gone on the next glide."""
    lines = [
        (
            "El tren sale temprano desde la estacion central hacia la costa norte.",
            "The train leaves early from the central station toward the north coast.",
        ),
        (
            "Hoy probamos el nuevo micrófono cerca de la ventana abierta.",
            "Today we test the new microphone near the open window.",
        ),
        (
            "Las nubes pasan rápido sobre el puerto mientras llegan los barcos pequeños.",
            "The clouds move quickly over the harbor while the small boats arrive.",
        ),
        (
            "El taller abre a las ocho con herramientas limpias y mesas ordenadas.",
            "The workshop opens at eight with clean tools and tidy tables.",
        ),
    ]
    events: list[dict[str, Any]] = []
    t = 0.0
    for key in range(1, 10):
        said, trans = lines[(key - 1) % len(lines)]
        # Space arrivals at 1.0 s so each glide settles with a clipped top row
        # (without exceeding canvas height into a burst), then starts a new glide.
        events.append(_event(t, key, said, live=False, translation=trans))
        t += 1.0
    stream = {
        "window": {"width": 640, "height": 220, "arrows": False},
        "events": events,
    }
    detector = PaintDetector(strip_dir=tmp_path / "strips_top_dismiss")
    saw_dismissed = False

    def observe(window: CaptionWindow, now: float) -> None:
        nonlocal saw_dismissed
        detector.observe(window, now)
        if getattr(window.canvas, "_dismissed_top", ()):
            saw_dismissed = True

    result = measure(stream, qapp, observe=observe)
    report = detector.report()
    assert result.bursts == 0, result
    assert report.ok, report
    assert saw_dismissed, "no clipped top rows were dismissed at rest"
    assert result.vanished == result.jump == 0, result


def test_settled_live_caption_growth_does_not_jump_translation_slot(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Cause 4: growing an at-rest untranslated live caption must glide, never jump."""
    said = (
        "En el mercado venden frutas dulces, flores amarillas y quesos "
        "hechos en granjas cercanas."
    )
    trans = (
        "At the market they sell sweet fruit, yellow flowers, and cheeses "
        "made on nearby farms."
    )
    words = said.split()
    events = [
        _event(0.0, 1, said, live=False, translation=trans),
        _event(0.6, 2, said, live=False, translation=trans),
        _event(1.4, 3, " ".join(words[:5]), live=True),
        # Wait past glide settle so window.arriving is False before the live
        # caption grows onto a second visual line without a translation yet.
        _event(2.8, 3, said, live=False),
        _event(3.2, 3, said, live=False, translation=trans),
    ]
    stream = {"window": {"width": 720, "height": 420, "arrows": True}, "events": events}
    detector = PaintDetector(strip_dir=tmp_path / "strips_slot_growth")
    result = measure(stream, qapp, observe=detector.observe)
    report = detector.report()
    assert result.bursts == 0, result
    assert report.ok, report
    assert result.vanished == result.jump == 0, result
    assert result.peak_speed <= GLIDE_FASTEST.value + 1e-6, result


def test_glide_distance_bounds_row_travel_share_to_one(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Cause 5: glide distance uses max row travel so settle cannot amplify a snap."""
    events = [
        _event(
            0.0,
            1,
            "El tren sale temprano desde la estacion central.",
            live=False,
            translation="The train leaves early from the central station.",
        ),
        _event(
            0.5,
            2,
            "Abrimos el mapa azul para revisar cada ruta.",
            live=False,
            translation="We open the blue map to review each route.",
        ),
    ]
    stream = {"window": {"width": 720, "height": 420, "arrows": True}, "events": events}
    detector = PaintDetector(strip_dir=tmp_path / "strips_travel_share")
    max_share = 0.0

    def observe(window: CaptionWindow, now: float) -> None:
        nonlocal max_share
        detector.observe(window, now)
        shares = [
            abs(window._stack_travel),
            *(abs(s) for s in window._row_travel.values()),
        ]
        max_share = max(max_share, *shares)

    result = measure(stream, qapp, observe=observe)
    report = detector.report()
    assert max_share <= 1.0 + 1e-9, f"row travel share exceeded 1.0: {max_share}"
    assert report.ok, report
    assert result.vanished == result.jump == 0, result


def test_mid_glide_arrival_preserves_run_on_row_positions(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Cause 3: rest_rows during a glide must keep departing run-on rows in at_rest."""
    assert run_on_stack({1: 80.0}, {1: 120.0}, 30.0, {1: 1.0}, 1.0) == 70.0
    assert run_on_stack({2: 80.0}, {1: 120.0}, 30.0, {}, 1.0) == 0.0

    look = replace(
        CaptionLook(), lab=replace(CaptionLook().lab, arrival_gap=0, line_gap=0)
    )
    window = window_of(qapp, captions=0, look=look, show_mic=True)
    detector = PaintDetector(strip_dir=tmp_path / "strips_run_on")
    try:
        window.resize(600, 320)
        qapp.processEvents()
        now = 0.0
        window.clock = lambda: now
        with patch(
            "polyglotic_desktop.ui_next.caption_window.reduced_motion",
            return_value=False,
        ):
            for key in range(1, 7):
                update = line_update(
                    _event(
                        now,
                        key,
                        f"Frase numero {key} sobre el viaje en tren hacia el norte.",
                        live=False,
                        translation=f"Sentence number {key} about the train trip north.",
                    )
                )
                window.receive(update)
                frames = 4 if key == 6 else 40
                for _ in range(frames):
                    now += FRAME
                    window._tick()
                    window.canvas.repaint()
                    detector.observe(window, now)
            # Push a new caption mid-glide while the oldest visible caption is in run-on.
            left_before = window.glide.to(now)
            assert left_before > 0.0
            top_before = min(window.canvas.at_rest)
            window.receive(
                line_update(
                    _event(
                        now,
                        7,
                        "Una nueva linea llega mientras la anterior sube del borde superior.",
                        live=False,
                        translation="A new line arrives while the earlier one rises off the top.",
                    )
                )
            )
            assert top_before in window.canvas.at_rest
            for _ in range(50):
                now += FRAME
                window._tick()
                window.canvas.repaint()
                detector.observe(window, now)
        report = detector.report()
        assert report.ok, report
    finally:
        window.close()
        shiboken6.delete(window)


def test_late_translation_and_links_never_blink_or_reverse_shown_rows(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Late translations and word links arriving mid-stream never hide or reverse rows."""
    pairs = [
        (
            "Cuando termina la lluvia salen las bicicletas por toda la avenida principal del barrio.",
            "When the rain ends the bicycles come out all along the main avenue of the neighborhood.",
            [{"original": [18, 24], "translation": [9, 13]}],
        ),
        (
            "El libro describe varios pueblos de montaña donde todavía suenan campanas de bronce al amanecer.",
            "The book describes several mountain villages where bronze bells still ring at dawn.",
            [{"original": [3, 8], "translation": [4, 8]}],
        ),
    ]
    events: list[dict[str, Any]] = []
    for i in range(6):
        t0 = i * 1.1
        said, trans, links = pairs[i % len(pairs)]
        words = said.split()
        events.append(_event(t0, i + 1, " ".join(words[:5]), live=True))
        events.append(_event(t0 + 0.3, i + 1, said, live=False))
        events.append(_event(t0 + 0.65, i + 1, said, live=False, translation=trans))
        events.append(
            _event(t0 + 0.80, i + 1, said, live=False, translation=trans, links=links)
        )
    events.sort(key=lambda e: (e["t"], e["key"]))
    stream = {"window": {"width": 720, "height": 420, "arrows": True}, "events": events}
    detector = PaintDetector(strip_dir=tmp_path / "strips_late_trans")
    result = measure(stream, qapp, observe=detector.observe)
    report = detector.report()
    assert report.ok, report
    assert result.vanished == result.jump == 0, result


@pytest.mark.parametrize("case", ["a", "b"])
def test_planted_old_step_fault_jumps_at_least_60_px(
    qapp: QApplication, case: str
) -> None:
    assert measure(load(FIXTURES / f"{case}.json"), qapp, planted_step=True).jump >= 60


@pytest.mark.xfail(
    strict=True,
    reason="Unit 4 switches caption windows to the frozen line pairs from Unit 3",
)
def test_shown_characters_keep_their_horizontal_place(qapp: QApplication) -> None:
    assert measure(load(FIXTURES / "motion.json"), qapp).x_shift == 0


def test_a_final_split_keeps_shown_characters_on_their_line(qapp: QApplication) -> None:
    """A strict xfail until 984: a new row now waits where it stays, so a
    final split no longer moves shown characters to another line."""
    assert measure(load(FIXTURES / "a.json"), qapp).rewrap == 0
