"""Crash-tolerant whole-session audio in the learner's non-roaming data folder."""

from __future__ import annotations

import json
import shutil
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from polyglotic_desktop.core.listening.clip_limits import OPUS_BITRATE_KBPS
from polyglotic_desktop.core.listening.timing import VAD_SAMPLE_RATE


class SessionAudio:
    """Own session Opus files; callers serialize writes on the clip worker."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._condition = threading.Condition()
        self._readers: dict[str, int] = {}
        self.recover()

    def recover(self) -> None:
        """Keep interrupted files and complete their sidecars from playable audio."""
        if not self.root.exists():
            return
        for sidecar in sorted(self.root.glob("*/*.json")):
            metadata = json.loads(sidecar.read_text(encoding="utf-8"))
            if metadata.get("end_ms") is not None:
                continue
            audio = sidecar.with_suffix(".opus")
            try:
                info = sf.info(audio)
            except sf.LibsndfileError:  # missing, or not parsed
                if not _headers_only(audio):
                    continue  # may hold audio: kept as it is
                info = None
            except OSError:
                continue  # can't be opened now: kept, tried again next start
            if info is None or info.frames == 0:
                # Ended before its first packet: nothing to play, so nothing
                # is kept (2058, DECISIONS #299).
                with suppress(OSError):  # held open: left for the next start
                    self._remove_empty(audio, sidecar)
                continue
            metadata["end_ms"] = metadata["start_ms"] + round(
                1000 * info.frames / info.samplerate
            )
            self._write_sidecar(sidecar, metadata)

    def open(
        self, session: str, source: str, label: str, start_ms: int
    ) -> SessionAudioWriter:
        stem = f"{start_ms:012d}-{uuid.uuid4().hex}"
        with self._condition:  # not while an empty stretch removes the folder
            folder = self.root / session
            folder.mkdir(parents=True, exist_ok=True)
            writer = SessionAudioWriter(folder / stem, source, label, start_ms)
        writer.owner = self
        return writer

    def _remove_empty(self, audio: Path, sidecar: Path) -> None:
        """Remove a stretch with no audio, and its folder if that leaves the
        folder empty and nothing is reading its session."""
        with self._condition:
            audio.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            folder = audio.parent
            if (
                not self._readers.get(folder.name, 0)
                and folder.is_dir()
                and not any(folder.iterdir())
            ):
                folder.rmdir()

    def free_gib(self) -> float:
        self.root.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(self.root).free / 1024**3

    def adopt(self, provisional: str, durable: str) -> None:
        """Move a provisional session folder under its durable History id."""
        if provisional == durable:
            return
        source = self.root / provisional
        if source.exists():
            source.rename(self.root / durable)

    @contextmanager
    def read(self, session: str, name: str) -> Iterator[Path]:
        """Pin a recording until a player closes it (notably required on Windows)."""
        with self._condition:
            self._readers[session] = self._readers.get(session, 0) + 1
        try:
            yield self.root / session / name
        finally:
            with self._condition:
                self._readers[session] -= 1
                self._condition.notify_all()

    def delete(self, session: str) -> None:
        with self._condition:
            while self._readers.get(session, 0):
                self._condition.wait()
            folder = self.root / session
            if folder.exists():
                for item in folder.iterdir():
                    item.unlink()
                folder.rmdir()

    def delete_all(self) -> None:
        """Delete every session's recordings, each once its readers close."""
        if not self.root.exists():
            return
        for folder in sorted(self.root.iterdir()):
            if folder.is_dir():
                self.delete(folder.name)

    @staticmethod
    def _write_sidecar(path: Path, metadata: dict[str, Any]) -> None:
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(metadata, sort_keys=True), encoding="utf-8")
        temporary.replace(path)


HEADERS_ONLY_BYTES = 1024
"""Bytes, at most, of a stretch that ended before its first packet: the Ogg
Opus headers alone, 869 bytes from today's libsndfile. A file libsndfile
can't parse is removed at start only if it is no bigger than this, leaving
room for a longer encoder tag; anything larger may hold audio and is kept."""


def _headers_only(audio: Path) -> bool:
    """Whether a stretch's file is missing or no bigger than its headers."""
    try:
        return audio.stat().st_size <= HEADERS_ONLY_BYTES
    except FileNotFoundError:
        return True
    except OSError:
        return False


class SessionAudioWriter:
    owner: SessionAudio | None = None
    """The `SessionAudio` that opened it, whose lock an empty close takes."""

    def __init__(self, stem: Path, source: str, label: str, start_ms: int) -> None:
        self.path = stem.with_suffix(".opus")
        self.sidecar = stem.with_suffix(".json")
        self.metadata: dict[str, Any] = {
            "source": source,
            "label": label,
            "start_ms": start_ms,
            "sample_rate": VAD_SAMPLE_RATE,
            "channels": 1,
            "end_ms": None,
            "bitrate_kbps": OPUS_BITRATE_KBPS.value,
        }
        SessionAudio._write_sidecar(self.sidecar, self.metadata)
        # libsndfile maps Opus's 0..256 kbit/s range onto compression 1..0.
        # Opus remains variable-rate, so the resulting file varies with speech.
        self.file = sf.SoundFile(
            self.path,
            "w",
            samplerate=VAD_SAMPLE_RATE,
            channels=1,
            format="OGG",
            subtype="OPUS",
            compression_level=1 - OPUS_BITRATE_KBPS.value / 256,
        )
        self.frames = 0

    def write(self, samples: np.ndarray) -> None:
        self.file.write(samples)
        self.file.flush()
        self.frames += len(samples)

    def adopt(self, session: str) -> None:
        """Follow the containing folder after SessionAudio adopts its id."""
        folder = self.path.parent.parent / session
        self.path = folder / self.path.name
        self.sidecar = folder / self.sidecar.name

    def close(self) -> None:
        self.file.close()
        if self.frames == 0 and self.owner is not None:
            self.owner._remove_empty(self.path, self.sidecar)
            return
        self.metadata["end_ms"] = self.metadata["start_ms"] + round(
            self.frames * 1000 / VAD_SAMPLE_RATE
        )
        SessionAudio._write_sidecar(self.sidecar, self.metadata)
