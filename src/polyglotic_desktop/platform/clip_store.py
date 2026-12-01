"""Local FLAC recordings. One SQLite transaction per sentence, snapshot or session block.

The file lives beside the learning files. The recorder serializes writes. A speaker
reads one block per short transaction, so deletion can interrupt long playback.
"""

import io
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing
from pathlib import Path

import numpy as np
import soundfile as sf

from polyglotic_desktop.core.listening.clip_limits import STORE_MIB
from polyglotic_desktop.core.listening.timing import VAD_SAMPLE_RATE
from polyglotic_desktop.ports.clips import Recording


def flac(pcm: np.ndarray) -> bytes:
    out = io.BytesIO()
    sf.write(
        out,
        pcm,
        VAD_SAMPLE_RATE,
        format="FLAC",
        subtype="PCM_16",
        compression_level=0.0,
    )
    return out.getvalue()


class ClipStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        try:
            db.execute("PRAGMA auto_vacuum=FULL")
            page = db.execute("PRAGMA page_size").fetchone()[0]
            db.execute(f"PRAGMA max_page_count={STORE_MIB.value * 1024**2 // page}")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS recordings (
                id TEXT PRIMARY KEY, session TEXT NOT NULL, created REAL NOT NULL,
                mode TEXT NOT NULL, source TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS blocks (
                recording TEXT REFERENCES recordings(id) ON DELETE CASCADE,
                position INTEGER, audio BLOB NOT NULL, PRIMARY KEY(recording, position))""")
        except BaseException:
            db.close()
            raise
        return db

    def append(self, recording: Recording, blocks: Sequence[tuple[int, bytes]]) -> None:
        if not blocks:
            return
        with closing(self._open()) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO recordings VALUES (?,?,?,?,?)",
                (
                    recording.key,
                    recording.session,
                    recording.created,
                    recording.mode,
                    recording.source,
                ),
            )
            db.executemany(
                "INSERT INTO blocks VALUES (?,?,?)",
                ((recording.key, pos, audio) for pos, audio in blocks),
            )

    def recordings(self) -> list[Recording]:
        if not self.path.exists():
            return []
        with closing(self._open()) as db:
            return [
                Recording(*row)
                for row in db.execute("""
                SELECT id,session,created,mode,source,SUM(length(audio))
                FROM recordings JOIN blocks ON id=recording GROUP BY id ORDER BY created DESC
            """)
            ]

    def has(self, key: str) -> bool:
        """Whether recording `key` (a saved sentence's id) has any audio: one
        indexed read, without `_open`'s writes."""
        if not self.path.exists():
            return False
        try:
            with closing(sqlite3.connect(self.path)) as db:
                found = db.execute(
                    "SELECT 1 FROM blocks WHERE recording=? LIMIT 1", (key,)
                ).fetchone()
        except sqlite3.Error:
            return False
        return found is not None

    def playback(self, key: str) -> Iterator[tuple[bytes, int]]:
        if not self.path.exists():
            return
        last = -1
        end = None
        with closing(sqlite3.connect(self.path)) as db:
            while True:
                row = db.execute(
                    "SELECT position,audio FROM blocks WHERE recording=? AND position>? "
                    "ORDER BY position LIMIT 1",
                    (key, last),
                ).fetchone()
                if row is None:
                    return
                last, encoded = row
                pcm, rate = sf.read(io.BytesIO(encoded), dtype="int16")
                # Capture can go quiet between packets. Keep the clock of the recording.
                while end is not None and end < last:
                    n = min(rate, last - end)
                    yield bytes(n * 2), rate
                    end += n
                yield pcm.tobytes(), rate
                end = last + len(pcm)

    def delete(
        self, *, sentence: str | None = None, session: str | None = None
    ) -> None:
        if not self.path.exists():
            return
        with closing(self._open()) as db, db:
            if sentence is not None:
                db.execute("DELETE FROM recordings WHERE id=?", (sentence,))
            elif session is not None:
                db.execute("DELETE FROM recordings WHERE session=?", (session,))
            else:
                db.execute("DELETE FROM recordings")
