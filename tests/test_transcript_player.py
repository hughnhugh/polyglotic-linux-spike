import math
import time
import tracemalloc
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from polyglotic_desktop.adapters.opus_reader import OpusReader
from polyglotic_desktop.app.transcript_player import (
    CurrentWord,
    Stretch,
    TimedLine,
    TranscriptPlayer,
    WordSpan,
    current_word,
)

RATE = 8_000


def stretch(source: str, start_ms: int, pcm: np.ndarray, rate: int = RATE) -> Stretch:
    samples = pcm.astype(np.float32)
    return Stretch(
        source, start_ms, rate, len(samples), lambda at, n: samples[at : at + n]
    )


def all_pcm(player: TranscriptPlayer, block: int = 997) -> np.ndarray:
    chunks = []
    while len(chunk := player.read(block)):
        chunks.append(chunk)
    return np.concatenate(chunks) if chunks else np.empty(0, np.float32)


def test_gaps_longer_than_the_setting_are_skipped_and_shorter_ones_kept() -> None:
    sound = np.ones(RATE, np.float32) * 0.25
    player = TranscriptPlayer(
        [
            stretch("pc", 0, sound),
            stretch("pc", 2_000, sound),
            stretch("pc", 6_000, sound),
        ],
        RATE,
    )

    pcm = all_pcm(player)
    assert len(pcm) == 4 * RATE
    assert np.all(pcm[RATE : 2 * RATE] == 0)
    assert np.all(pcm[3 * RATE :] != 0)


@pytest.mark.parametrize("speed", [0.5, 2.0])
def test_each_speed_keeps_pitch(speed: float) -> None:
    seconds = 2
    at = np.arange(seconds * RATE) / RATE
    tone = (0.5 * np.sin(2 * math.pi * 440 * at)).astype(np.float32)
    player = TranscriptPlayer([stretch("pc", 0, tone)], RATE, speed=speed)

    pcm = all_pcm(player)
    crossings = np.count_nonzero((pcm[:-1] <= 0) & (pcm[1:] > 0))
    measured_hz = crossings / (len(pcm) / RATE)
    assert measured_hz == pytest.approx(440, rel=0.02)
    assert len(pcm) / RATE == pytest.approx(seconds / speed, rel=0.02)


def test_two_sources_overlapping_are_mixed_on_one_clock() -> None:
    half = np.ones(RATE, np.float32) * 0.6
    player = TranscriptPlayer([stretch("mic", 0, half), stretch("pc", 500, half)], RATE)

    pcm = all_pcm(player)
    assert np.allclose(pcm[: RATE // 2], 0.6)
    assert np.allclose(pcm[RATE // 2 : RATE], 1.0)
    assert np.allclose(pcm[RATE:], 0.6)
    assert len(pcm) == RATE + RATE // 2


def test_the_clock_after_a_seek_into_a_gap_is_the_next_audio() -> None:
    sound = np.ones(RATE, np.float32) * 0.25
    player = TranscriptPlayer(
        [stretch("pc", 0, sound), stretch("pc", 5_000, sound)], RATE, speed=2.0
    )

    assert player.seek(2_000) == 5_000
    player.read(RATE // 4)
    assert player.position_ms == pytest.approx(5_500)


def test_current_word_at_word_boundaries_gaps_and_untimed_lines() -> None:
    lines = (
        TimedLine(
            (0, 11), 100, 400, (WordSpan((0, 5), 100, 200), WordSpan((6, 11), 250, 400))
        ),
        TimedLine((12, 17), 500, 700),
    )

    assert current_word(lines, 99) is None
    assert current_word(lines, 100) == CurrentWord(0, 0, (0, 5))
    assert current_word(lines, 200) is None
    assert current_word(lines, 250) == CurrentWord(0, 1, (6, 11))
    assert current_word(lines, 400) is None
    assert current_word(lines, 550) == CurrentWord(1, None, (12, 17))
    assert current_word(lines, 700) is None


def test_reading_an_opus_file_from_an_offset(tmp_path: Path) -> None:
    path = tmp_path / "1321-recording.ogg"
    samples = np.linspace(-0.8, 0.8, RATE, dtype=np.float32)
    sf.write(path, samples, RATE, format="OGG", subtype="OPUS")
    decoded, _ = sf.read(path, dtype="float32")

    with OpusReader(path) as reader:
        block = reader.read(RATE // 2, 80)
        assert reader.sample_rate == RATE
        assert reader.frame_count == RATE
    assert block == pytest.approx(decoded[RATE // 2 : RATE // 2 + 80], abs=1e-6)


def test_a_three_hour_session_starts_at_once_and_stays_small() -> None:
    reads: list[tuple[int, int]] = []

    def lazy(at: int, count: int) -> np.ndarray:
        reads.append((at, count))
        return np.sin(2 * math.pi * 440 * np.arange(at, at + count) / RATE).astype(
            np.float32
        )

    player = TranscriptPlayer(
        [Stretch("pc", 0, RATE, 3 * 60 * 60 * RATE, lazy)], RATE, speed=1.5
    )
    player.seek(2.5 * 60 * 60 * 1000)
    tracemalloc.start()
    started = time.perf_counter()
    pcm = player.read(RATE)
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert len(pcm) == RATE
    assert elapsed < 0.2
    assert peak < 50 * 1024 * 1024
    assert reads and sum(count for _, count in reads) < 2 * RATE


def test_block_edges_are_seamless() -> None:
    at = np.arange(4 * RATE) / RATE
    tone = (0.5 * np.sin(2 * math.pi * 440 * at)).astype(np.float32)
    whole = TranscriptPlayer([stretch("pc", 0, tone)], RATE, speed=1.25)
    divided = TranscriptPlayer([stretch("pc", 0, tone)], RATE, speed=1.25)
    expected = whole.read(20_000)
    sizes = [173 + index * 11 for index in range(37)]
    actual = np.concatenate([divided.read(size) for size in sizes])
    assert actual == pytest.approx(expected[: len(actual)], abs=1e-7)
    assert np.max(np.abs(np.diff(actual))) <= 0.19


def test_changing_speed_mid_play_keeps_the_clock() -> None:
    sound = np.ones(4 * RATE, np.float32) * 0.25
    player = TranscriptPlayer([stretch("pc", 0, sound)], RATE)
    player.read(RATE // 2)
    assert player.position_ms == pytest.approx(500)
    player.speed = 2.0
    player.read(RATE // 2)
    assert player.position_ms == pytest.approx(1_500)
