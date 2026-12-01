"""Public FLEURS speech through the local recorder, caption sender and speaker port."""

import io
import sqlite3
import threading
import time
import tracemalloc
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from tests.learning.fakes import MemoryLearningStore
from tests.learning.test_sentences import PARTS, vocabulary
from tests.test_exchange import AT, Rig
from tests.test_speaking import HUIHUI, Output, Voices, speaker_with
from tests.test_speech_pipeline import APP, T0, FakeCapture, LoudnessDetector, drain

from polyglotic_desktop.connection.listening import SESSION_ENDED, session_ended
from polyglotic_desktop.core.listening.clip_limits import MARGIN, STORE_MIB
from polyglotic_desktop.core.listening.summary import SessionSummary
from polyglotic_desktop.core.listening.timing import (
    CaptionId,
    CaptionTiming,
    Decision,
    TranscriptionRequest,
)
from polyglotic_desktop.platform.clip_recorder import ClipRecorder
from polyglotic_desktop.platform.clip_store import ClipStore
from polyglotic_desktop.platform.speech_pipeline import SpeechPipeline
from polyglotic_desktop.ports.clips import ClipMode, Recording
from polyglotic_desktop.ports.speaker import ClipSpeaker

PUBLIC = Path(__file__).parent / "audio/fleurs-en-10098964113747380446.flac"
RATE = 16000


def audio() -> np.ndarray:
    samples, rate = sf.read(PUBLIC, dtype="float32")
    assert rate == RATE
    return samples


def pcm(samples: np.ndarray) -> bytes:
    return np.rint(samples * 32768).astype("int16").tobytes()


def read(store: ClipStore, key: str) -> bytes:
    return b"".join(block for block, rate in store.playback(key) if rate == RATE)


def test_sentence_uses_both_margins_and_an_early_save_waits_off_thread(
    tmp_path: Path,
) -> None:
    samples = audio()
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: 0.25)
    recorder.start("app", "Public fixture", ClipMode.SENTENCE)
    try:
        recorder.frame("app", 0, samples[: 2 * RATE])
        recorder.mark("app", "c", 1, 2)
        recorder.save_sentence("s", [("app", "c")])
        recorder.drain()
        assert not store.path.exists()
        assert recorder.has("s")  # still being saved: Listen plays it first
        assert not recorder.has("never-saved")
        recorder.frame("app", 2, samples[2 * RATE :])
        recorder.drain()
        margin = round(MARGIN.value * RATE)
        assert read(store, "s") == pcm(samples[RATE - margin : 2 * RATE + margin])
        assert recorder.has("s") and store.has("s")
        recorder.delete_sentence("s")
        recorder.drain()
        assert not store.recordings()
        assert not recorder.has("s")  # gone: Listen uses the PC's voice
        recorder.stop("app")
        recorder.save_sentence("off", [("app", "c")])
        recorder.drain()
        assert not store.recordings()
    finally:
        recorder.close()


def test_sentence_history_evicts_oldest_and_keeps_recording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    import polyglotic_desktop.platform.clip_recorder as recording

    samples = audio()
    margin = round(MARGIN.value * RATE)
    one_caption = recording.flac(
        np.rint(samples[RATE - margin : 2 * RATE + margin] * 32768).astype("int16")
    )
    limit = len(one_caption) * 2 + 1
    monkeypatch.setattr(
        recording, "HISTORY_MIB", SimpleNamespace(value=limit / 1024**2)
    )
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: 0)
    try:
        recorder.start("app", "Public fixture", ClipMode.SENTENCE)
        recorder.frame("app", 0, samples)
        for key in ("oldest", "middle", "newest"):
            recorder.mark("app", key, 1, 2)
            recorder.drain()

        held = recorder._active["app"]
        assert recorder.mode("app") == ClipMode.SENTENCE
        assert held.history_bytes <= limit
        assert len(held.captions) == 2

        recorder.save_sentence("evicted", [("app", "oldest")])
        recorder.save_sentence("saved", [("app", "newest")])
        recorder.drain()
        assert read(store, "evicted") == b""
        assert read(store, "saved") == pcm(samples[RATE - margin : 2 * RATE + margin])
    finally:
        recorder.close()


def test_whole_session_and_last_two_minutes_keep_exact_samples_and_delete(
    tmp_path: Path,
) -> None:
    samples = audio()
    step = len(samples)
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: 0.125)
    try:
        recorder.start("app", "Public fixture", ClipMode.SESSION)
        recorder.frame("app", 0, samples)
        recorder.frame("other", 0, samples)
        recorder.end_session()
        recorder.drain()
        [whole] = store.recordings()
        assert read(store, whole.key) == pcm(samples[RATE // 8 :])
        assert whole.size < len(pcm(samples))
        recorder.start("app", "Public fixture", ClipMode.RECENT)
        for index in range(32):
            recorder.frame("app", index * step / RATE, samples)
            recorder.drain()
        assert store.recordings() == [whole]
        recorder.clip_recent("app")
        recorder.drain()
        recent, _ = store.recordings()
        assert read(store, recent.key) == pcm(np.tile(samples, 32)[-120 * RATE :])
        assert whole.session != recent.session
        recorder.delete(whole.session)
        recorder.drain()
        assert store.recordings() == [recent]
        recorder.delete()
        recorder.drain()
        assert store.recordings() == []
        assert recorder.mode("app") is None
    finally:
        recorder.close()


def test_recent_action_ages_out_speech_during_a_quiet_gap(tmp_path: Path) -> None:
    store = ClipStore(tmp_path / "clips.sqlite")
    now = 0.0
    recorder = ClipRecorder(store, clock=lambda: now)
    try:
        recorder.start("app", "Public fixture", ClipMode.RECENT)
        recorder.frame("app", 0, audio()[:RATE])
        now = 125.0
        recorder.clip_recent("app")
        recorder.drain()
        [snapshot] = store.recordings()
        assert read(store, snapshot.key) == bytes(120 * RATE * 2)
    finally:
        recorder.close()


def test_session_deletion_also_removes_attached_sentences(tmp_path: Path) -> None:
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: 0)
    try:
        recorder.start("app", "Public fixture", ClipMode.SENTENCE)
        recorder.frame("app", 0, audio())
        recorder.mark("app", "a", 1, 2)
        recorder.mark("app", "b", 2, 3)
        recorder.save_sentence("combined", [("app", "a"), ("app", "b")])
        recorder.drain()
        margin = round(MARGIN.value * RATE)
        assert read(store, "combined") == pcm(
            audio()[RATE - margin : 3 * RATE + margin]
        )
        [saved] = store.recordings()
        recorder.delete(saved.session)
        recorder.drain()
        assert read(store, saved.key) == b""
    finally:
        recorder.close()


def test_removing_a_category_after_restart_deletes_its_sentence_audio(
    tmp_path: Path,
) -> None:
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: 0)
    learning = MemoryLearningStore()
    vocab = vocabulary(learning)
    vocab.sentence_clips = recorder
    try:
        recorder.start("app", "Public fixture", ClipMode.SENTENCE)
        recorder.frame("app", 0, audio())
        recorder.mark("app", "c", 1, 2)
        category = vocab.add_category("Trip").id
        kept = vocab.save_sentence(
            PARTS, "Public sample", "", category, captions=[("app", "c")]
        )
        recorder.drain()
        assert read(store, kept.id)
        reopened = vocabulary(learning)
        reopened.sentence_clips = recorder
        reopened.remove_category(category)
        recorder.drain()
        assert store.recordings() == []
    finally:
        recorder.close()


def test_cap_keeps_existing_clips_when_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    import polyglotic_desktop.platform.clip_store as storage

    monkeypatch.setattr(storage, "STORE_MIB", SimpleNamespace(value=1))
    store = ClipStore(tmp_path / "clips.sqlite")
    rec = Recording("one", "session", 1, ClipMode.SESSION, "public", 0)
    first = PUBLIC.read_bytes()
    store.append(rec, [(0, first)])
    with pytest.raises(sqlite3.OperationalError, match="full"):
        store.append(rec, [(RATE, first * 128)])
    assert store.path.stat().st_size <= 1024**2
    assert store.recordings()[0].size == len(first)
    assert STORE_MIB.default == 256


def test_speaker_prefers_saved_clip_and_uses_voice_after_deletion(
    tmp_path: Path,
) -> None:
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: 0)
    voices = Voices(length=0.05)
    outputs: list[Output] = []
    device = speaker_with(voices, outputs)
    player: ClipSpeaker = device
    try:
        recorder.start("app", "Public fixture", ClipMode.SENTENCE)
        recorder.frame("app", 0, audio())
        recorder.mark("app", "c", 1, 1.1)
        recorder.save_sentence("s", [("app", "c")])
        for recorded in (True, False):
            if not recorded:
                recorder.delete_sentence("s")
            done = threading.Event()
            heard: list[bool] = []

            def ended(ok: bool, results=heard, signal=done) -> None:
                results.append(ok)
                signal.set()

            player.play_clip(
                lambda: recorder.playback("s"),
                lambda *_: None,
                ended,
                ("public", HUIHUI),
            )
            assert done.wait(3) and heard == [True]
            assert bool(voices.made) != recorded
            if recorded:
                assert outputs[0].clip is not None
                assert outputs[0].clip.pcm == read(store, "s")
    finally:
        device.close()
        recorder.close()


def test_stopping_a_long_recording_releases_caption_capture_promptly() -> None:
    from polyglotic_desktop.platform.speaking import HUSH_AHEAD_SEC

    outputs: list[Output] = []
    player = speaker_with(Voices(), outputs)
    sounding = threading.Event()
    done = threading.Event()
    durations: list[float] = []

    def hush(at: float, seconds: float) -> None:
        durations.append(seconds)
        # Capture is already hushed when the output receives its first sample.
        if outputs[0].clip is None:
            sounding.set()

    try:
        player.play_clip(
            lambda: iter([(bytes(120 * RATE * 2), RATE)]), hush, lambda _: done.set()
        )
        assert sounding.wait(3)
        player.stop()
        assert done.wait(3)
        assert durations == [HUSH_AHEAD_SEC]
    finally:
        player.close()


def test_public_caption_sender_and_usage_match_with_recording_on_and_off(
    tmp_path: Path,
) -> None:
    samples = np.concatenate([audio(), np.zeros(RATE, dtype="float32")])
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: T0)

    def run(on: bool) -> tuple:
        ids = iter(map(str, range(100)))
        timing = CaptionTiming(None, lambda: CaptionId(next(ids)))
        sent: list[tuple[Decision, bytes | None]] = []
        dispatch: list[int] = []
        client = Rig()
        client.exchange.choose_consent(usage=True, crashes=False, exposures=False)
        summary = SessionSummary(None, started=T0)

        class Capture(FakeCapture):
            def start(self, callback):
                for i in range(0, len(samples), 160):
                    self.index = i
                    callback(T0 + i / RATE, samples[i : i + 160].tobytes())

        capture = Capture(samples)

        def send() -> None:
            for decision, wire in drain(pipe):
                dispatch.append(capture.index)
                if isinstance(decision, TranscriptionRequest):
                    summary.speech_sent(decision, T0 + capture.index / RATE)
                if wire:
                    assert wire.startswith(b"OggS") and b"fLaC" not in wire
                    wire = sf.read(io.BytesIO(wire), dtype="int16")[0].tobytes()
                sent.append((decision, wire))

        pipe = SpeechPipeline(LoudnessDetector, timing, on_ready=send, clips=recorder)
        if on:
            recorder.start(APP.id, "local-only source label", ClipMode.SESSION)
        try:
            pipe.add_source(APP, capture)
            client.exchange.usage(
                SESSION_ENDED,
                session_ended(summary.ended(T0 + len(samples) / RATE)),
                AT,
            )
            messages = client.open()
            assert [
                e["name"] for m in messages if m["type"] == "usage" for e in m["events"]
            ] == [SESSION_ENDED]
        finally:
            pipe.stop()
        return sent, dispatch, messages

    try:
        off, on = run(False), run(True)
        assert off[0] and any(wire for _, wire in off[0])
        assert on == off
        recorder.drain()
        assert store.recordings()
        print(
            f"Caption dispatch shift: {max(abs(a - b) for a, b in zip(off[1], on[1], strict=True))} samples"
        )
    finally:
        recorder.close()


@pytest.mark.parametrize("mode", list(ClipMode))
def test_public_audio_holding_budgets(tmp_path: Path, mode: ClipMode) -> None:
    samples = audio()
    chunks = [samples[i : i + 160] for i in range(0, len(samples), 160)]
    duration = 16 * len(samples) / RATE
    store = ClipStore(tmp_path / "clips.sqlite")
    recorder = ClipRecorder(store, clock=lambda: 0)

    def play() -> float:
        start = time.process_time()
        for n in range(16):
            for i, chunk in enumerate(chunks):
                recorder.frame("app", (n * len(samples) + i * 160) / RATE, chunk)
            # Accelerated file replay: give the worker a barrier each 4 s of audio.
            recorder.mark(
                "app", str(n), n * len(samples) / RATE + 1, n * len(samples) / RATE + 2
            )
            recorder.drain()
        return time.process_time() - start

    try:
        off = play()
        recorder.start("app", "public", mode)
        on = play()
        assert recorder.mode("app") == mode
        added = 100 * (on - off) / duration
        vocab = vocabulary(MemoryLearningStore())
        vocab.sentence_clips = recorder
        before = time.perf_counter()
        vocab.save_sentence(
            PARTS, "Public sample", "", "saved", captions=[("app", "15")]
        )
        save_ms = (time.perf_counter() - before) * 1000
        recorder.drain()
        size = sum(clip.size for clip in store.recordings())
        print(
            f"Public audio {mode}: added CPU {added:.3f}% of one core, sentence save {save_ms:.3f} ms, FLAC {size} bytes"
        )
        assert added < 1
        assert save_ms < 50
        if mode == ClipMode.RECENT:
            recorder.stop("app")
            recorder.drain()
            tracemalloc.start()
            try:
                before_bytes = tracemalloc.get_traced_memory()[0]
                recorder.start("app", "public", mode)
                recorder.frame("app", 0, samples)
                recorder.drain()
                peak = tracemalloc.get_traced_memory()[1] - before_bytes
                print(f"Holding peak including ring {peak} bytes")
                assert 120 * RATE * 2 <= peak < 10_000_000
            finally:
                tracemalloc.stop()
    finally:
        recorder.close()
