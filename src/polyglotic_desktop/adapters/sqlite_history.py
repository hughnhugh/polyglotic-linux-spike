"""SQLite archive for caption sessions, kept only on this PC."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
import threading
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from polyglotic_desktop.core.history import (
    KeepFor,
    Retention,
    may_write_lines,
)
from polyglotic_desktop.ports.history import (
    HeardLine,
    SessionHeader,
    SessionLine,
    SessionMark,
)

SCHEMA_VERSION = 5
SEARCH_INDEX_CHUNK_LINES = 1_000
"""Lines indexed in one idle transaction: 1,000 (range 100-10,000), bounding
each background turn while amortising SQLite commit overhead."""
_SCHEMA = """
BEGIN;
CREATE TABLE sessions (id TEXT PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT,
 app_category TEXT NOT NULL, source_id TEXT NOT NULL, languages TEXT NOT NULL,
 title TEXT NOT NULL, notes TEXT NOT NULL, keep INTEGER NOT NULL, digest TEXT NOT NULL,
 clock_origin_at TEXT NOT NULL DEFAULT '');
CREATE TABLE lines (session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
 number INTEGER NOT NULL, at TEXT NOT NULL, original TEXT NOT NULL, translation TEXT NOT NULL,
 edited TEXT, spoken_language TEXT NOT NULL DEFAULT '', by_you INTEGER NOT NULL DEFAULT 0,
 source_id TEXT NOT NULL DEFAULT '', start_ms INTEGER, end_ms INTEGER,
 words_json TEXT NOT NULL DEFAULT '[]', links_json TEXT NOT NULL DEFAULT '[]',
 PRIMARY KEY(session_id, number));
CREATE TABLE marks (session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
 line INTEGER NOT NULL, kind TEXT NOT NULL, saved_id TEXT NOT NULL,
 span_start INTEGER NOT NULL, span_end INTEGER NOT NULL,
 PRIMARY KEY(session_id, line, kind, saved_id));
CREATE TABLE heard_in (word_id TEXT NOT NULL,
 session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
 line INTEGER NOT NULL, heard_at TEXT NOT NULL,
 PRIMARY KEY(word_id, session_id, line));
CREATE TABLE line_edits (session_id TEXT NOT NULL, line INTEGER NOT NULL,
 original TEXT NOT NULL, translation TEXT NOT NULL, edited_at TEXT NOT NULL,
 PRIMARY KEY(session_id, line),
 FOREIGN KEY(session_id, line) REFERENCES lines(session_id, number) ON DELETE CASCADE);
CREATE TABLE state (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE session_key_words (session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
 value TEXT NOT NULL);
CREATE INDEX sessions_newest ON sessions(started_at DESC);
CREATE INDEX heard_in_newest ON heard_in(word_id, heard_at DESC);
CREATE VIRTUAL TABLE lines_search USING fts5(original, translation, edited,
 content=lines, content_rowid=rowid, tokenize='trigram case_sensitive 0',
 detail=none, columnsize=0);
CREATE VIRTUAL TABLE line_edits_search USING fts5(original, translation,
 content=line_edits, content_rowid=rowid, tokenize='trigram case_sensitive 0',
 detail=none, columnsize=0);
CREATE TRIGGER line_edits_search_insert AFTER INSERT ON line_edits BEGIN
 INSERT INTO line_edits_search(rowid, original, translation)
 VALUES (new.rowid, new.original, new.translation);
END;
CREATE TRIGGER line_edits_search_delete AFTER DELETE ON line_edits BEGIN
 INSERT INTO line_edits_search(line_edits_search, rowid, original, translation)
 VALUES ('delete', old.rowid, old.original, old.translation);
END;
CREATE TRIGGER line_edits_search_update AFTER UPDATE ON line_edits BEGIN
 INSERT INTO line_edits_search(line_edits_search, rowid, original, translation)
 VALUES ('delete', old.rowid, old.original, old.translation);
 INSERT INTO line_edits_search(rowid, original, translation)
 VALUES (new.rowid, new.original, new.translation);
END;
-- New lines wait for the idle indexer: nothing runs on insert. SQLite gives
-- a new row the highest rowid + 1, so when the newest indexed lines are
-- deleted the watermark comes down to the highest left: a later line's
-- reused rowid then lies above it, in the scanned tail, until indexed.
CREATE TRIGGER lines_search_delete AFTER DELETE ON lines BEGIN
 INSERT INTO lines_search(lines_search, rowid, original, translation, edited)
 SELECT 'delete', old.rowid, old.original, old.translation, old.edited
 WHERE old.rowid <= (SELECT value FROM state WHERE key='search_indexed_through');
 UPDATE state SET value = (SELECT coalesce(max(rowid), 0) FROM lines)
 WHERE key='search_indexed_through' AND value > (SELECT coalesce(max(rowid), 0) FROM lines);
END;
CREATE TRIGGER lines_search_update AFTER UPDATE ON lines BEGIN
 INSERT INTO lines_search(lines_search, rowid, original, translation, edited)
 SELECT 'delete', old.rowid, old.original, old.translation, old.edited
 WHERE old.rowid <= (SELECT value FROM state WHERE key='search_indexed_through');
 INSERT INTO lines_search(rowid, original, translation, edited)
 SELECT new.rowid, new.original, new.translation, new.edited
 WHERE new.rowid <= (SELECT value FROM state WHERE key='search_indexed_through');
END;
INSERT INTO state VALUES ('search_indexed_through', 0);
PRAGMA user_version=5;
COMMIT;
"""

_OPENING = threading.Lock()
"""Held while a store reads the file's version and makes or migrates its
tables. The archive's worker and the interface thread both open the file at
the start: on a new file, one read version 0 while the other was making the
tables, and failed ("table sessions already exists"; the train's Linux
checks, 2026-12-01). The new file's tables are one transaction, so a stop
part-way leaves none."""

_MIGRATE_V1_TO_V2 = """
BEGIN;
CREATE VIRTUAL TABLE lines_search USING fts5(original, translation, edited,
 content=lines, content_rowid=rowid, tokenize='trigram case_sensitive 0',
 detail=none, columnsize=0);
-- New lines wait for the idle indexer: nothing runs on insert. SQLite gives
-- a new row the highest rowid + 1, so when the newest indexed lines are
-- deleted the watermark comes down to the highest left: a later line's
-- reused rowid then lies above it, in the scanned tail, until indexed.
CREATE TRIGGER lines_search_delete AFTER DELETE ON lines BEGIN
 INSERT INTO lines_search(lines_search, rowid, original, translation, edited)
 SELECT 'delete', old.rowid, old.original, old.translation, old.edited
 WHERE old.rowid <= (SELECT value FROM state WHERE key='search_indexed_through');
 UPDATE state SET value = (SELECT coalesce(max(rowid), 0) FROM lines)
 WHERE key='search_indexed_through' AND value > (SELECT coalesce(max(rowid), 0) FROM lines);
END;
CREATE TRIGGER lines_search_update AFTER UPDATE ON lines BEGIN
 INSERT INTO lines_search(lines_search, rowid, original, translation, edited)
 SELECT 'delete', old.rowid, old.original, old.translation, old.edited
 WHERE old.rowid <= (SELECT value FROM state WHERE key='search_indexed_through');
 INSERT INTO lines_search(rowid, original, translation, edited)
 SELECT new.rowid, new.original, new.translation, new.edited
 WHERE new.rowid <= (SELECT value FROM state WHERE key='search_indexed_through');
END;
INSERT INTO state VALUES ('search_indexed_through', 0);
PRAGMA user_version=2;
COMMIT;
"""

_MIGRATE_V2_TO_V3 = """
BEGIN;
CREATE TABLE line_edits (session_id TEXT NOT NULL, line INTEGER NOT NULL,
 original TEXT NOT NULL, translation TEXT NOT NULL, edited_at TEXT NOT NULL,
 PRIMARY KEY(session_id, line),
 FOREIGN KEY(session_id, line) REFERENCES lines(session_id, number) ON DELETE CASCADE);
CREATE VIRTUAL TABLE line_edits_search USING fts5(original, translation,
 content=line_edits, content_rowid=rowid, tokenize='trigram case_sensitive 0',
 detail=none, columnsize=0);
CREATE TRIGGER line_edits_search_insert AFTER INSERT ON line_edits BEGIN
 INSERT INTO line_edits_search(rowid, original, translation)
 VALUES (new.rowid, new.original, new.translation);
END;
CREATE TRIGGER line_edits_search_delete AFTER DELETE ON line_edits BEGIN
 INSERT INTO line_edits_search(line_edits_search, rowid, original, translation)
 VALUES ('delete', old.rowid, old.original, old.translation);
END;
CREATE TRIGGER line_edits_search_update AFTER UPDATE ON line_edits BEGIN
 INSERT INTO line_edits_search(line_edits_search, rowid, original, translation)
 VALUES ('delete', old.rowid, old.original, old.translation);
 INSERT INTO line_edits_search(rowid, original, translation)
 VALUES (new.rowid, new.original, new.translation);
END;
PRAGMA user_version=3;
COMMIT;
"""

_MIGRATE_V3_TO_V4 = """
BEGIN;
CREATE TABLE session_key_words (session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
 value TEXT NOT NULL);
PRAGMA user_version=4;
COMMIT;
"""

_MIGRATE_V4_TO_V5 = """
BEGIN;
ALTER TABLE sessions ADD COLUMN clock_origin_at TEXT NOT NULL DEFAULT '';
ALTER TABLE lines ADD COLUMN spoken_language TEXT NOT NULL DEFAULT '';
ALTER TABLE lines ADD COLUMN by_you INTEGER NOT NULL DEFAULT 0;
ALTER TABLE lines ADD COLUMN source_id TEXT NOT NULL DEFAULT '';
ALTER TABLE lines ADD COLUMN start_ms INTEGER;
ALTER TABLE lines ADD COLUMN end_ms INTEGER;
ALTER TABLE lines ADD COLUMN words_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE lines ADD COLUMN links_json TEXT NOT NULL DEFAULT '[]';
PRAGMA user_version=5;
COMMIT;
"""


class HistoryIntegrityError(RuntimeError):
    pass


_NO_LINES = hashlib.sha256(b"").hexdigest()


def _digest(rows: Iterable[tuple[object, ...]], start: str = _NO_LINES) -> str:
    """A session's lines, chained in order: each row's digest covers every
    row before it, so lines added after the last extend the stored digest,
    costing their own rows rather than the whole session's."""
    digest = start
    for row in rows:
        digest = hashlib.sha256(f"{digest}{row!r}".encode()).hexdigest()
    return digest


class SqliteHistory:
    """Version-one store, owned by the thread which constructs it."""

    def __init__(self, path: Path, *, rules: Retention, now: datetime) -> None:
        self.path, self.rules, self._owner = path, rules, threading.get_ident()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.create_function("casefold", 1, str.casefold, deterministic=True)
        self._db.execute("PRAGMA foreign_keys=ON")
        with _OPENING:  # one opener at a time reads the version and acts on it
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self._db.executescript(_SCHEMA)
            elif version == 1:
                # Only metadata is added here. The worker fills the index in
                # bounded idle turns, while searches scan this unindexed
                # backlog exactly.
                self._db.executescript(_MIGRATE_V1_TO_V2)
                self._db.executescript(_MIGRATE_V2_TO_V3)
                self._db.executescript(_MIGRATE_V3_TO_V4)
                self._db.executescript(_MIGRATE_V4_TO_V5)
            elif version == 2:
                self._db.executescript(_MIGRATE_V2_TO_V3)
                self._db.executescript(_MIGRATE_V3_TO_V4)
                self._db.executescript(_MIGRATE_V4_TO_V5)
            elif version == 3:
                self._db.executescript(_MIGRATE_V3_TO_V4)
                self._db.executescript(_MIGRATE_V4_TO_V5)
            elif version == 4:
                self._db.executescript(_MIGRATE_V4_TO_V5)
            elif version != SCHEMA_VERSION:
                raise RuntimeError("history database is from an unsupported version")
        self.sweep(now)

    def _thread(self) -> None:
        if threading.get_ident() != self._owner:
            raise RuntimeError("history write is not on its storage thread")

    def close(self) -> None:
        self._thread()
        self._db.close()

    def space_used(self) -> int:
        """Bytes currently allocated to History's SQLite database.

        SQLite already maintains both values, so this is constant-time and
        does not walk the profile directory when Settings is shown.
        """
        self._thread()
        page_count = self._db.execute("PRAGMA page_count").fetchone()[0]
        page_size = self._db.execute("PRAGMA page_size").fetchone()[0]
        return int(page_count) * int(page_size)

    def add_session(self, header: SessionHeader) -> None:
        self._thread()
        if header.source_id in self.rules.never_keep_from:
            return
        if self.rules.keep_for is KeepFor.NEVER and not header.keep:
            return
        self._db.execute(
            "INSERT OR IGNORE INTO sessions (id, started_at, ended_at, app_category, source_id, languages, title, notes, keep, digest, clock_origin_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                header.id,
                header.started_at,
                header.ended_at,
                header.app_category,
                header.source_id,
                header.languages,
                header.title,
                header.notes,
                header.keep,
                _digest(()),
                header.clock_origin_at,
            ),
        )
        if header.key_words:
            self._db.execute(
                "INSERT OR REPLACE INTO session_key_words(session_id,value) VALUES (?,?)",
                (header.id, header.key_words),
            )
        self._db.commit()

    def add_lines(
        self,
        header: SessionHeader,
        lines: Iterable[SessionLine],
    ) -> None:
        """Write a session's finished lines when retention permits."""
        self._thread()
        if not may_write_lines(
            header.source_id,
            kept=header.keep,
            rules=self.rules,
        ):
            return
        ready = sorted(lines, key=lambda item: item.number)
        if not ready:
            return
        # `add_lines` owns the complete write described by its header.  Most
        # streaming callers have already announced the session, but a first
        # finished batch must not silently disappear when they have not.
        self.add_session(header)
        found = self._db.execute(
            "SELECT (SELECT max(number) FROM lines WHERE session_id=?), digest"
            " FROM sessions WHERE id=?",
            (header.id, header.id),
        ).fetchone()
        if found is None:
            return  # no header was retained to write under
        last, stored = found
        self._db.executemany(
            "INSERT INTO lines (session_id, number, at, original, translation, edited,"
            " spoken_language, by_you, source_id, start_ms, end_ms, words_json, links_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(session_id, number) DO NOTHING",
            [
                (
                    x.session_id,
                    x.number,
                    x.at,
                    x.original,
                    x.translation,
                    x.edited,
                    x.spoken_language,
                    x.by_you,
                    x.source_id,
                    x.start_ms,
                    x.end_ms,
                    x.words_json,
                    x.links_json,
                )
                for x in ready
            ],
        )
        if last is None or ready[0].number > last:
            rows = (
                (x.number, x.at, x.original, x.translation, x.edited) for x in ready
            )
            digest = _digest(rows, stored)
        else:  # duplicates are ignored; preserve the digest over stored bytes
            digest = _digest(self._rows(header.id))
        self._db.execute("UPDATE sessions SET digest=? WHERE id=?", (digest, header.id))
        self._db.commit()

    def end_session(self, session_id: str, ended_at: str) -> None:
        """Record a session's end time."""
        self._thread()
        self._db.execute(
            "UPDATE sessions SET ended_at=? WHERE id=?", (ended_at, session_id)
        )
        self._db.commit()

    def _rows(self, session_id: str) -> list[tuple[object, ...]]:
        return self._db.execute(
            "SELECT number, at, original, translation, edited FROM lines WHERE session_id=? ORDER BY number",
            (session_id,),
        ).fetchall()

    def check(self, session_id: str) -> None:
        row = self._db.execute(
            "SELECT digest FROM sessions WHERE id=?", (session_id,)
        ).fetchone()
        if row is None or row[0] != _digest(self._rows(session_id)):
            raise HistoryIntegrityError(
                f"session {session_id!r} did not pass its digest"
            )

    def check_search_index(self) -> None:
        """Ask FTS5 to compare its postings with the external lines table."""
        try:
            self._db.execute(
                "INSERT INTO lines_search(lines_search, rank)"
                " VALUES ('integrity-check', 1)"
            )
            self._db.execute(
                "INSERT INTO line_edits_search(line_edits_search, rank)"
                " VALUES ('integrity-check', 1)"
            )
        except sqlite3.DatabaseError:
            raise HistoryIntegrityError("history search index is out of step") from None

    def index_search_chunk(self, limit: int = SEARCH_INDEX_CHUNK_LINES) -> bool:
        """Index one rowid-ordered backlog chunk; return whether work remains."""
        self._thread()
        watermark = self._search_watermark()
        rows = self._db.execute(
            "SELECT rowid, original, translation, edited FROM lines"
            " WHERE rowid>? ORDER BY rowid LIMIT ?",
            (watermark, limit),
        ).fetchall()
        if not rows:
            return False
        self._db.executemany(
            "INSERT INTO lines_search(rowid, original, translation, edited)"
            " VALUES (?, ?, ?, ?)",
            rows,
        )
        self._db.execute(
            "UPDATE state SET value=? WHERE key='search_indexed_through'",
            (rows[-1][0],),
        )
        self._db.commit()
        return (
            self._db.execute(
                "SELECT EXISTS(SELECT 1 FROM lines WHERE rowid>?)", (rows[-1][0],)
            ).fetchone()[0]
            == 1
        )

    def _search_watermark(self) -> int:
        return int(
            self._db.execute(
                "SELECT value FROM state WHERE key='search_indexed_through'"
            ).fetchone()[0]
        )

    def list_sessions(
        self, *, limit: int = 100, before: tuple[str, str] | None = None
    ) -> list[SessionHeader]:
        where = ""
        parameters: tuple[object, ...] = (limit,)
        if before is not None:
            where = " WHERE (sessions.started_at, sessions.id) < (?, ?)"
            parameters = (*before, limit)
        rows = self._db.execute(
            "SELECT sessions.id, started_at, ended_at, app_category, source_id, languages,"
            " title, notes, keep, coalesce(session_key_words.value, ''),"
            " count(marks.saved_id), count(DISTINCT CASE WHEN marks.kind='word' THEN marks.saved_id END),"
            " CASE WHEN ended_at IS NULL THEN 0 ELSE max(1, cast(round((julianday(ended_at)-julianday(started_at))*1440) AS INTEGER)) END,"
            " sessions.clock_origin_at"
            " FROM sessions LEFT JOIN session_key_words ON session_key_words.session_id=sessions.id"
            " LEFT JOIN marks ON marks.session_id=sessions.id"
            + where
            + " GROUP BY sessions.id ORDER BY started_at DESC, sessions.id DESC LIMIT ?",
            parameters,
        ).fetchall()
        return self._headers(rows)

    @staticmethod
    def _search_pattern(query: str) -> str:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{escaped}%"

    @staticmethod
    def _trigram_query(query: str) -> str:
        tokens = sorted({query[n : n + 3] for n in range(len(query) - 2)})
        return " AND ".join('"' + token.replace('"', '""') + '"' for token in tokens)

    def _matching_line_keys(self, query: str, pattern: str) -> tuple[str, list[object]]:
        if len(query) < 3:
            lines = "SELECT session_id, number FROM lines WHERE casefold(original) LIKE ? ESCAPE '\\' OR casefold(translation) LIKE ? ESCAPE '\\' OR casefold(coalesce(edited, '')) LIKE ? ESCAPE '\\'"
            edits = "SELECT session_id, line FROM line_edits WHERE casefold(original) LIKE ? ESCAPE '\\' OR casefold(translation) LIKE ? ESCAPE '\\'"
            parameters: list[object] = [pattern] * 5
        else:
            typed = query.lower()
            folded = query.casefold()
            match = self._trigram_query(typed)
            if folded != typed:
                match = f"({match}) OR ({self._trigram_query(folded)})"
            watermark = self._search_watermark()
            lines = "SELECT lines.session_id, lines.number FROM lines_search JOIN lines ON lines.rowid=lines_search.rowid WHERE lines.rowid<=? AND lines_search MATCH ? AND (casefold(lines.original) LIKE ? ESCAPE '\\' OR casefold(lines.translation) LIKE ? ESCAPE '\\' OR casefold(coalesce(lines.edited, '')) LIKE ? ESCAPE '\\') UNION ALL SELECT session_id, number FROM lines WHERE rowid>? AND (casefold(original) LIKE ? ESCAPE '\\' OR casefold(translation) LIKE ? ESCAPE '\\' OR casefold(coalesce(edited, '')) LIKE ? ESCAPE '\\')"
            edits = "SELECT line_edits.session_id, line_edits.line FROM line_edits_search JOIN line_edits ON line_edits.rowid=line_edits_search.rowid WHERE line_edits_search MATCH ? AND (casefold(line_edits.original) LIKE ? ESCAPE '\\' OR casefold(line_edits.translation) LIKE ? ESCAPE '\\')"
            parameters = [
                watermark,
                match,
                pattern,
                pattern,
                pattern,
                watermark,
                pattern,
                pattern,
                pattern,
                match,
                pattern,
                pattern,
            ]
        return lines + " UNION ALL " + edits, parameters

    def search_sessions(
        self,
        query: str,
        *,
        limit: int = 100,
        before: tuple[str, str] | None = None,
    ) -> list[SessionHeader]:
        """Page distinct headers matching metadata or any transcript line."""
        pattern = self._search_pattern(query.casefold())
        matches, parameters = self._matching_line_keys(query, pattern)
        boundary = (
            ""
            if before is None
            else " WHERE (sessions.started_at, sessions.id) < (?, ?)"
        )
        parameters.append(pattern)
        parameters.extend((*before, limit) if before is not None else (limit,))
        rows = self._db.execute(
            "WITH matching_sessions(id) AS (SELECT session_id FROM ("
            + matches
            + ") UNION SELECT sessions.id FROM sessions"
            " LEFT JOIN session_key_words ON session_key_words.session_id=sessions.id"
            " WHERE casefold(title || ' ' || notes || ' ' ||"
            " coalesce(session_key_words.value, '')) LIKE ? ESCAPE '\\'),"
            " candidates AS (SELECT sessions.id, sessions.started_at FROM matching_sessions"
            " JOIN sessions ON sessions.id=matching_sessions.id"
            + boundary
            + " ORDER BY sessions.started_at DESC, sessions.id DESC LIMIT ?"
            ") SELECT sessions.id, sessions.started_at, ended_at, app_category, source_id, languages, title, notes, keep, coalesce(session_key_words.value, ''), count(marks.saved_id), count(DISTINCT CASE WHEN marks.kind='word' THEN marks.saved_id END), CASE WHEN ended_at IS NULL THEN 0 ELSE max(1, cast(round((julianday(ended_at)-julianday(sessions.started_at))*1440) AS INTEGER)) END, sessions.clock_origin_at FROM candidates JOIN sessions ON sessions.id=candidates.id LEFT JOIN session_key_words ON session_key_words.session_id=sessions.id LEFT JOIN marks ON marks.session_id=sessions.id GROUP BY sessions.id ORDER BY sessions.started_at DESC, sessions.id DESC",
            parameters,
        ).fetchall()
        return self._headers(rows)

    def search_match_kinds(self, query: str) -> tuple[bool, bool]:
        """Return qualifier flags without loading every matching transcript line."""
        pattern = self._search_pattern(query.casefold())
        matches, parameters = self._matching_line_keys(query, pattern)
        parameters.extend([pattern] * 7)
        row = self._db.execute(
            "WITH matches(session_id, number) AS (" + matches + "),"
            " classified AS (SELECT CASE WHEN (casefold(lines.original) LIKE ? ESCAPE '\\' OR"
            " casefold(lines.translation) LIKE ? ESCAPE '\\') AND ("
            " lines.edited IS NOT NULL OR line_edits.line IS NOT NULL)"
            " THEN 1 ELSE 0 END AS heard, CASE WHEN NOT (casefold(lines.original) LIKE ? ESCAPE '\\' OR"
            " casefold(lines.translation) LIKE ? ESCAPE '\\') AND (casefold(coalesce(lines.edited, '')) LIKE ? ESCAPE '\\' OR"
            " casefold(coalesce(line_edits.original, '')) LIKE ? ESCAPE '\\' OR"
            " casefold(coalesce(line_edits.translation, '')) LIKE ? ESCAPE '\\')"
            " THEN 1 ELSE 0 END AS fixed FROM matches"
            " JOIN lines ON lines.session_id=matches.session_id AND lines.number=matches.number"
            " LEFT JOIN line_edits ON line_edits.session_id=matches.session_id AND line_edits.line=matches.number)"
            " SELECT coalesce(max(heard), 0), coalesce(max(fixed), 0)"
            " FROM classified",
            parameters,
        ).fetchone()
        return bool(row[0]), bool(row[1])

    def get_session(self, session_id: str) -> SessionHeader | None:
        """Read one session by durable identity, irrespective of its age."""
        rows = self._db.execute(
            "SELECT sessions.id, started_at, ended_at, app_category, source_id, languages,"
            " title, notes, keep, coalesce(session_key_words.value, ''),"
            " count(marks.saved_id), count(DISTINCT CASE WHEN marks.kind='word' THEN marks.saved_id END),"
            " CASE WHEN ended_at IS NULL THEN 0 ELSE max(1, cast(round((julianday(ended_at)-julianday(started_at))*1440) AS INTEGER)) END,"
            " sessions.clock_origin_at FROM sessions"
            " LEFT JOIN session_key_words ON session_key_words.session_id=sessions.id"
            " LEFT JOIN marks ON marks.session_id=sessions.id WHERE sessions.id=?"
            " GROUP BY sessions.id",
            (session_id,),
        ).fetchall()
        headers = self._headers(rows)
        return headers[0] if headers else None

    @staticmethod
    def _headers(rows: list[tuple[Any, ...]]) -> list[SessionHeader]:
        return [
            SessionHeader(
                row[0],
                row[1],
                row[2],
                row[3],
                row[4],
                row[5],
                row[6],
                row[7],
                bool(row[8]),
                row[9],
                row[10],
                row[11],
                row[12],
                row[13],
            )
            for row in rows
        ]

    def open_at(
        self, session_id: str, line: int, *, limit: int = 100
    ) -> list[SessionLine]:
        self.check(session_id)
        rows = self._db.execute(
            "SELECT lines.session_id, lines.number, lines.at, lines.original,"
            " lines.translation, lines.edited, line_edits.original,"
            " line_edits.translation, line_edits.edited_at, NULL,"
            " lines.spoken_language, lines.by_you, lines.source_id, lines.start_ms,"
            " lines.end_ms, lines.words_json, lines.links_json FROM lines"
            " LEFT JOIN line_edits ON line_edits.session_id=lines.session_id"
            " AND line_edits.line=lines.number WHERE lines.session_id=?"
            " AND lines.number>=? ORDER BY lines.number LIMIT ?",
            (session_id, line, limit),
        ).fetchall()
        return [SessionLine(*row) for row in rows]

    def edit_line(
        self,
        session_id: str,
        line: int,
        original: str,
        translation: str,
        edited_at: str,
    ) -> None:
        """Put the learner's correction beside the immutable heard line."""
        self._thread()
        self._db.execute(
            "INSERT INTO line_edits(session_id, line, original, translation, edited_at)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT(session_id, line) DO UPDATE SET"
            " original=excluded.original, translation=excluded.translation,"
            " edited_at=excluded.edited_at",
            (session_id, line, original, translation, edited_at),
        )
        self._db.commit()

    def restore_line(self, session_id: str, line: int) -> None:
        """Return a line to as heard by removing only its correction."""
        self._thread()
        self._db.execute(
            "DELETE FROM line_edits WHERE session_id=? AND line=?", (session_id, line)
        )
        self._db.commit()

    def search_lines(self, query: str, *, limit: int = 50) -> list[SessionLine]:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        if len(query) < 3:
            # FTS5's trigram tokenizer cannot match one- or two-character
            # queries. Keep the previous literal substring behaviour for them.
            rows = self._db.execute(
                "SELECT session_id, number, at, original, translation, edited"
                " FROM lines WHERE original LIKE ? ESCAPE '\\'"
                " OR translation LIKE ? ESCAPE '\\' OR edited LIKE ? ESCAPE '\\'"
                " ORDER BY at DESC LIMIT ?",
                (pattern, pattern, pattern, limit),
            ).fetchall()
        else:
            # A detail-less index stores no positions or column sizes, keeping
            # its disk cost bounded. Intersect its trigrams, then apply the old
            # literal predicate to reject non-contiguous and cross-column hits.
            trigrams = sorted({query[n : n + 3] for n in range(len(query) - 2)})
            match = " AND ".join(
                '"' + token.replace('"', '""') + '"' for token in trigrams
            )
            watermark = self._search_watermark()
            rows = self._db.execute(
                "SELECT session_id, number, at, original, translation, edited FROM ("
                " SELECT lines.session_id, lines.number, lines.at, lines.original,"
                " lines.translation, lines.edited FROM lines_search"
                " JOIN lines ON lines.rowid=lines_search.rowid"
                " WHERE lines.rowid<=? AND lines_search MATCH ?"
                " AND (lines.original LIKE ? ESCAPE '\\'"
                " OR lines.translation LIKE ? ESCAPE '\\'"
                " OR lines.edited LIKE ? ESCAPE '\\') UNION ALL"
                " SELECT session_id, number, at, original, translation, edited"
                " FROM lines WHERE rowid>? AND (original LIKE ? ESCAPE '\\'"
                " OR translation LIKE ? ESCAPE '\\' OR edited LIKE ? ESCAPE '\\'))"
                " ORDER BY at DESC LIMIT ?",
                (
                    watermark,
                    match,
                    pattern,
                    pattern,
                    pattern,
                    watermark,
                    pattern,
                    pattern,
                    pattern,
                    limit,
                ),
            ).fetchall()
        found = {(row[0], row[1]): row for row in rows}
        if len(query) < 3:
            edited_rows = self._db.execute(
                "SELECT lines.session_id, lines.number, lines.at, lines.original,"
                " lines.translation, lines.edited FROM line_edits"
                " JOIN lines ON lines.session_id=line_edits.session_id"
                " AND lines.number=line_edits.line WHERE line_edits.original LIKE ?"
                " ESCAPE '\\' OR line_edits.translation LIKE ? ESCAPE '\\'"
                " ORDER BY lines.at DESC LIMIT ?",
                (pattern, pattern, limit),
            ).fetchall()
        else:
            edited_rows = self._db.execute(
                "SELECT lines.session_id, lines.number, lines.at, lines.original,"
                " lines.translation, lines.edited FROM line_edits_search"
                " JOIN line_edits ON line_edits.rowid=line_edits_search.rowid"
                " JOIN lines ON lines.session_id=line_edits.session_id"
                " AND lines.number=line_edits.line WHERE line_edits_search MATCH ?"
                " AND (line_edits.original LIKE ? ESCAPE '\\'"
                " OR line_edits.translation LIKE ? ESCAPE '\\')"
                " ORDER BY lines.at DESC LIMIT ?",
                (match, pattern, pattern, limit),
            ).fetchall()
        found.update({(row[0], row[1]): row for row in edited_rows})
        ordered = sorted(found.values(), key=lambda row: row[2], reverse=True)[:limit]
        return [self._search_result(row, query) for row in ordered]

    def _search_result(
        self, row: tuple[str, int, str, str, str, str | None], query: str
    ) -> SessionLine:
        edit = self._db.execute(
            "SELECT original, translation, edited_at FROM line_edits"
            " WHERE session_id=? AND line=?",
            (row[0], row[1]),
        ).fetchone()
        item = self._with_metadata(SessionLine(*row, *(edit or (None, None, None))))
        needle = query.casefold()
        fields = (
            ("original", item.original),
            ("translation", item.translation),
            ("edited", item.edited or ""),
            ("edited_original", item.edited_original or ""),
            ("edited_translation", item.edited_translation or ""),
        )
        matched = next(name for name, text in fields if needle in text.casefold())
        return replace(item, matched=matched)

    def _with_metadata(self, item: SessionLine) -> SessionLine:
        row = self._db.execute(
            "SELECT spoken_language, by_you, source_id, start_ms, end_ms,"
            " words_json, links_json FROM lines WHERE session_id=? AND number=?",
            (item.session_id, item.number),
        ).fetchone()
        if row is None:
            return item
        return replace(
            item,
            spoken_language=row[0],
            by_you=bool(row[1]),
            source_id=row[2],
            start_ms=row[3],
            end_ms=row[4],
            words_json=row[5],
            links_json=row[6],
        )

    def add_mark(self, mark: SessionMark) -> None:
        self._thread()
        self._db.execute(
            "INSERT OR REPLACE INTO marks (session_id, line, kind, saved_id, span_start, span_end) VALUES (?, ?, ?, ?, ?, ?)",
            (
                mark.session_id,
                mark.line,
                mark.kind,
                mark.saved_id,
                mark.span_start,
                mark.span_end,
            ),
        )
        self._db.commit()

    def marks(self, session_id: str) -> list[SessionMark]:
        rows = self._db.execute(
            "SELECT session_id, line, kind, saved_id, span_start, span_end FROM marks WHERE session_id=? ORDER BY line",
            (session_id,),
        ).fetchall()
        return [SessionMark(*row) for row in rows]

    def heard_in(self, word_id: str, *, limit: int = 200) -> list[HeardLine]:
        rows = self._db.execute(
            "SELECT h.word_id, l.session_id, l.number, l.at, l.original, "
            "l.translation, l.edited, e.original, e.translation, e.edited_at, "
            "h.heard_at FROM heard_in h JOIN lines l ON "
            "(l.session_id, l.number)=(h.session_id, h.line) LEFT JOIN line_edits e "
            "ON (e.session_id, e.line)=(l.session_id, l.number) "
            "WHERE h.word_id=? ORDER BY h.heard_at DESC LIMIT ?",
            (word_id, limit),
        ).fetchall()
        return [
            HeardLine(row[0], self._with_metadata(SessionLine(*row[1:10])), row[10])
            for row in rows
        ]

    @property
    def notice_shown(self) -> bool:
        row = self._db.execute(
            "SELECT value FROM state WHERE key='notice_shown'"
        ).fetchone()
        return bool(row and row[0])

    def mark_notice_shown(self) -> None:
        self._thread()
        self._db.execute(
            "INSERT OR REPLACE INTO state (key, value) VALUES ('notice_shown', 1)"
        )
        self._db.commit()

    def sweep(self, now: datetime) -> None:
        self._thread()
        cutoff = self.rules.expires_before(now)
        if cutoff is not None:
            self._db.execute(
                "DELETE FROM sessions WHERE keep=0 AND started_at < ?",
                (cutoff.isoformat(),),
            )
            self._db.commit()

    def set_retention(
        self, rules: Retention, now: datetime, *, delete_existing: bool = True
    ) -> None:
        """Apply a changed choice immediately, including its shorter cutoff."""

        self._thread()
        self.rules = rules
        if rules.keep_for.value == 0:
            if delete_existing:
                self._db.execute("DELETE FROM sessions WHERE keep=0")
                self._db.commit()
        else:
            self.sweep(now)

    def delete_session(self, session_id: str) -> None:
        self._thread()
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        self._db.commit()

    def update_session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        notes: str | None = None,
        key_words: str | None = None,
    ) -> None:
        """Keep learner-written session metadata in the archive."""
        self._thread()
        if title is not None:
            self._db.execute(
                "UPDATE sessions SET title=? WHERE id=?", (title, session_id)
            )
        if notes is not None:
            self._db.execute(
                "UPDATE sessions SET notes=? WHERE id=?", (notes, session_id)
            )
        if key_words is not None:
            self._db.execute(
                "INSERT INTO session_key_words(session_id,value) VALUES (?,?) "
                "ON CONFLICT(session_id) DO UPDATE SET value=excluded.value",
                (session_id, key_words),
            )
        self._db.commit()

    def set_session_kept(self, session_id: str) -> None:
        """Keep a header which was recorded without its transcript."""
        self._thread()
        self._db.execute("UPDATE sessions SET keep=1 WHERE id=?", (session_id,))
        self._db.commit()

    def set_all_sessions_kept(self) -> bool:
        """Keep every session already in the archive in one transaction."""
        self._thread()
        try:
            with self._db:
                self._db.execute("UPDATE sessions SET keep=1 WHERE keep=0")
        except sqlite3.Error:
            return False
        return True

    def restore_session(self, header: SessionHeader, lines: list[SessionLine]) -> None:
        """Restore a just-deleted session while its Undo toast is available."""
        self.add_session(header)
        if header.key_words:
            self.update_session(header.id, key_words=header.key_words)
        self.add_lines(header, lines)

    def discard_session_lines(self, session_id: str) -> None:
        """Don't keep: forget the session's content and keep only a
        content-free header - when it started, when it ended (so how long it
        ran) and the kind of source. Its lines, marks, `heard_in` rows,
        title, notes, key words, source name and languages go (RULES #25,
        #28)."""
        self._thread()
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.execute("DELETE FROM marks WHERE session_id=?", (session_id,))
        self._db.execute("DELETE FROM heard_in WHERE session_id=?", (session_id,))
        self._db.execute("DELETE FROM lines WHERE session_id=?", (session_id,))
        self._db.execute(
            "DELETE FROM session_key_words WHERE session_id=?", (session_id,)
        )
        self._db.execute(
            "UPDATE sessions SET source_id='', languages='', title='', notes='',"
            " digest=? WHERE id=?",
            (_NO_LINES, session_id),
        )
        self._db.commit()

    def delete_all(self) -> None:
        self._thread()
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.execute("DELETE FROM sessions")
        self._db.commit()
        self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self._db.execute("VACUUM")

    def mark_heard(self, word_id: str, session_id: str, line: int, at: str) -> None:
        self._thread()
        self._db.execute(
            "INSERT OR REPLACE INTO heard_in (word_id, session_id, line, heard_at) VALUES (?, ?, ?, ?)",
            (word_id, session_id, line, at),
        )
        self._db.execute(
            "DELETE FROM heard_in WHERE word_id=? AND rowid NOT IN (SELECT rowid FROM heard_in WHERE word_id=? ORDER BY heard_at DESC LIMIT 10)",
            (word_id, word_id),
        )
        self._db.commit()


def history_path(
    *,
    platform: str | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """The OS-local (not roaming) archive location."""
    platform, environ, home = (
        platform or sys.platform,
        os.environ if environ is None else environ,  # an empty one is still given
        home or Path.home(),
    )
    if platform == "win32":
        return Path(environ["LOCALAPPDATA"]) / "Polyglotic" / "history.db"
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Polyglotic" / "history.db"
    # The XDG spec: an empty value means unset, and a relative one is ignored.
    given = environ.get("XDG_DATA_HOME", "")
    data = Path(given) if given and Path(given).is_absolute() else None
    return (data or home / ".local" / "share") / "polyglotic" / "history.db"
