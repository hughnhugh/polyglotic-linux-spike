CREATE TABLE sessions (id TEXT PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT,
 app_category TEXT NOT NULL, source_id TEXT NOT NULL, languages TEXT NOT NULL,
 title TEXT NOT NULL, notes TEXT NOT NULL, keep INTEGER NOT NULL, digest TEXT NOT NULL);
CREATE TABLE lines (session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
 number INTEGER NOT NULL, at TEXT NOT NULL, original TEXT NOT NULL, translation TEXT NOT NULL,
 edited TEXT, PRIMARY KEY(session_id, number));
CREATE TABLE marks (session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
 line INTEGER NOT NULL, kind TEXT NOT NULL, saved_id TEXT NOT NULL,
 span_start INTEGER NOT NULL, span_end INTEGER NOT NULL,
 PRIMARY KEY(session_id, line, kind, saved_id));
CREATE TABLE heard_in (word_id TEXT NOT NULL,
 session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
 line INTEGER NOT NULL, heard_at TEXT NOT NULL,
 PRIMARY KEY(word_id, session_id, line));
CREATE TABLE state (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE INDEX sessions_newest ON sessions(started_at DESC);
CREATE INDEX heard_in_newest ON heard_in(word_id, heard_at DESC);
PRAGMA user_version=1;
