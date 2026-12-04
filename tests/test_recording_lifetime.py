from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from polyglotic_desktop.adapters.sqlite_history import SqliteHistory
from polyglotic_desktop.core.history import KeepFor, Retention
from polyglotic_desktop.core.history.audio_lifetime import (
    AskAnswer,
    RecordingMode,
    finish_session,
)
from polyglotic_desktop.platform.clip_store import ClipStore, flac
from polyglotic_desktop.ports.clips import Recording
from polyglotic_desktop.ports.history import SessionHeader, SessionLine

NOW = datetime(2026, 12, 4, tzinfo=UTC)
SAVED_PACKET = np.array([101, -202, 303], dtype="int16")
NEIGHBOUR_PACKET = np.array([-404, 505], dtype="int16")


class FolderAudio:
    def __init__(self, root: Path) -> None:
        self.root = root

    def add(self, session_id: str) -> None:
        folder = self.root / session_id
        folder.mkdir(parents=True)
        (folder / "recording.opus").write_bytes(b"synthetic-opus")
        (folder / "recording.json").write_text("{}")

    def delete(self, session_id: str) -> None:
        folder = self.root / session_id
        if folder.exists():
            for item in folder.iterdir():
                item.unlink()
            folder.rmdir()

    def exists(self, session_id: str) -> bool:
        return (self.root / session_id / "recording.opus").exists()


def add_session(history: SqliteHistory, session_id: str) -> None:
    header = SessionHeader(
        session_id,
        NOW.isoformat(),
        NOW.isoformat(),
        "video",
        "source",
        "ja,en",
        "Synthetic",
        "",
        False,
    )
    history.add_session(header)
    history.add_lines(
        header, [SessionLine(session_id, 1, NOW.isoformat(), "架空", "synthetic")]
    )


def fixture(
    tmp_path: Path, *session_ids: str
) -> tuple[SqliteHistory, FolderAudio, ClipStore]:
    history = SqliteHistory(
        tmp_path / "history.sqlite", rules=Retention(KeepFor.FOREVER), now=NOW
    )
    audio = FolderAudio(tmp_path / "audio")
    clips = ClipStore(tmp_path / "clips.sqlite")
    for session_id in session_ids:
        add_session(history, session_id)
        audio.add(session_id)
    return history, audio, clips


def assert_consistent(
    history: SqliteHistory, audio: FolderAudio, *session_ids: str
) -> None:
    rows = {row.id for row in history.list_sessions()}
    for session_id in session_ids:
        assert (session_id in rows) == audio.exists(session_id)


def add_clip(
    clips: ClipStore, key: str, session: str, mode: str, packet: np.ndarray
) -> None:
    clips.append(Recording(key, session, 1.0, mode, "source", 1), [(0, flac(packet))])


def playback(clips: ClipStore, key: str) -> bytes:
    return b"".join(packet for packet, _rate in clips.playback(key))


def test_auto_save_keeps_lines_and_audio_until_deleted(tmp_path: Path) -> None:
    history, audio, clips = fixture(tmp_path, "one")
    finish_session(
        history,
        audio,
        clips,
        session_id="one",
        mode=RecordingMode.AUTO_SAVE,
        answer=None,
        captured_ms=1,
        explicit_discard=False,
    )
    assert history.open_at("one", 1)
    assert audio.exists("one")
    assert_consistent(history, audio, "one")


@pytest.mark.parametrize(
    ("answer", "kept"),
    [(AskAnswer.KEEP, True), (AskAnswer.DONT_KEEP, False), (None, True)],
    ids=["keep", "dont_keep", "no_answer"],
)
def test_ask_keep_keeps_both_and_ask_dont_keep_removes_header_lines_and_audio(
    tmp_path: Path, answer: AskAnswer | None, kept: bool
) -> None:
    history, audio, clips = fixture(tmp_path, "one")
    finish_session(
        history,
        audio,
        clips,
        session_id="one",
        mode=RecordingMode.ASK,
        answer=answer,
        captured_ms=1,
        explicit_discard=False,
    )
    assert bool(history.list_sessions()) is kept
    assert audio.exists("one") is kept
    assert_consistent(history, audio, "one")


def test_never_keeps_no_session_content_but_saved_clips_still_play(
    tmp_path: Path,
) -> None:
    history, audio, clips = fixture(tmp_path, "one")
    add_clip(clips, "saved", "one", "sentence", SAVED_PACKET)
    finish_session(
        history,
        audio,
        clips,
        session_id="one",
        mode=RecordingMode.NEVER,
        answer=None,
        captured_ms=1,
        explicit_discard=False,
    )
    assert history.list_sessions() == []
    assert not audio.exists("one")
    assert clips.has("saved")
    assert playback(clips, "saved") == SAVED_PACKET.tobytes()


def test_explicit_discard_spares_the_neighbouring_session_and_saved_clips(
    tmp_path: Path,
) -> None:
    history, audio, clips = fixture(tmp_path, "one", "two")
    add_clip(clips, "saved", "one", "sentence", SAVED_PACKET)
    add_clip(clips, "session-one", "one", "session", SAVED_PACKET)
    add_clip(clips, "session-two", "two", "session", NEIGHBOUR_PACKET)
    finish_session(
        history,
        audio,
        clips,
        session_id="one",
        mode=RecordingMode.ASK,
        answer=AskAnswer.KEEP,
        captured_ms=1,
        explicit_discard=True,
    )
    assert {row.id for row in history.list_sessions()} == {"two"}
    assert audio.exists("two") and clips.has("saved")
    assert not clips.has("session-one")
    assert clips.has("session-two")
    assert playback(clips, "saved") == SAVED_PACKET.tobytes()
    assert playback(clips, "session-two") == NEIGHBOUR_PACKET.tobytes()
    assert_consistent(history, audio, "one", "two")


def test_an_empty_capture_leaves_no_header_and_no_folder(tmp_path: Path) -> None:
    history, audio, clips = fixture(tmp_path, "one")
    finish_session(
        history,
        audio,
        clips,
        session_id="one",
        mode=RecordingMode.AUTO_SAVE,
        answer=None,
        captured_ms=0,
        explicit_discard=False,
    )
    assert history.list_sessions() == []
    assert not (audio.root / "one").exists()


@pytest.mark.parametrize("value", ["Never ", "auto_save", "keep", "", "NEVER"])
def test_an_unknown_recording_mode_is_refused_not_read_as_keep(
    tmp_path: Path, value: str
) -> None:
    """A mode outside the learner's three choices is refused at the
    session-end boundary - never read as keep everything - and the
    session is left as it was (desk FIX item 4)."""
    history, audio, clips = fixture(tmp_path, "one")
    with pytest.raises(ValueError):
        finish_session(
            history,
            audio,
            clips,
            session_id="one",
            mode=value,  # type: ignore[arg-type]  # as an untyped caller might
            answer=None,
            captured_ms=1,
            explicit_discard=False,
        )
    assert audio.exists("one")
    assert_consistent(history, audio, "one")
