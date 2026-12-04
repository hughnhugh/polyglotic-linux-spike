"""History's live side: each source's finished captions become a session.

`SessionRecorder` owns the store on its worker thread and writes in batches;
the interface thread only enqueues. The microphone is an ordinary source.
"""

from __future__ import annotations

import queue
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from polyglotic_desktop.core.history import (
    AppCategory,
    AppFacts,
    KeepFor,
    Retention,
    SourceFacts,
)
from polyglotic_desktop.core.listening.captions import CaptionUpdate
from polyglotic_desktop.core.listening.sources import DICTATION, MIC, SourceId
from polyglotic_desktop.ports.capture import PlayingApp, SourceCategory
from polyglotic_desktop.ports.history import LineRef, SessionHeader, SessionLine

HISTORY_ENABLED_DEFAULT = False
WRITE_BATCH_LINES = 50
"""Most lines in one write: 50 (range 1-500), so lines that queue up while
the disk is slow share a commit instead of one each."""
WRITE_BATCH_WAIT_SECONDS = 0.005
"""Worker batching wait: 5 ms (range 0-20 ms), keeping its Python and SQLite
work out of a caption's live path while adding imperceptible persistence delay."""
SWEEP_INTERVAL = timedelta(hours=24)
"""Running sweep interval: 24 hours (range 1-24 h), limiting stale data to a day."""
MAINTENANCE_POLL_SECONDS = 1.0
"""Idle clock poll: 1 second (range 0.1-60 s), so due sweeps need no writes."""
SEARCH_INDEX_IDLE_SECONDS = 0.1
"""Index idle wait: 0.1 seconds (range 0.05-5 s), keeping indexing off a held
write while making newly searchable history fast to index. Only while lines
wait to be indexed; otherwise the worker idles at MAINTENANCE_POLL_SECONDS."""
TICK_SECONDS = 5.0
"""How often `main` asks the archive to run due work: 5 seconds."""


def history_enabled(settings: object) -> bool:
    """Read the hidden switch defensively; absent and non-bools are off."""
    if not isinstance(settings, dict):
        return HISTORY_ENABLED_DEFAULT
    value = settings.get("history_enabled", HISTORY_ENABLED_DEFAULT)
    return value if isinstance(value, bool) else HISTORY_ENABLED_DEFAULT


@dataclass(slots=True)
class _Write:
    header: SessionHeader
    lines: list[SessionLine]


@dataclass(slots=True)
class _Finished:
    """An immutable caption snapshot whose joining is deferred to the worker."""

    header: SessionHeader
    number: int
    at: datetime
    clauses: tuple[tuple[str, str], ...]


@dataclass(slots=True)
class _End:
    session_id: str
    ended_at: str


@dataclass(slots=True)
class _Delete:
    session_id: str


@dataclass(slots=True)
class _RetentionChange:
    rules: Retention
    done: threading.Event


@dataclass(slots=True)
class _Maintain:
    done: threading.Event


@dataclass(slots=True)
class _Flush:
    done: threading.Event


type _Op = (
    _Write | _Finished | _End | _Delete | _RetentionChange | _Maintain | _Flush | None
)


def _stored(finished: _Finished) -> _Write:
    """Do the representation work that SQLite needs, off the live path."""
    return _Write(
        finished.header,
        [
            SessionLine(
                finished.header.id,
                finished.number,
                finished.at.isoformat(),
                "".join(original for original, _translation in finished.clauses),
                "".join(translation for _original, translation in finished.clauses),
            )
        ],
    )


@dataclass(frozen=True, slots=True)
class FinishedHistorySession:
    """The local facts the end card needs after a listening session."""

    session_ids: tuple[str, ...]
    captions: int
    never_kept: bool
    games: tuple[tuple[str, str], ...]


class _Store(Protocol):
    def add_session(self, header: SessionHeader) -> None: ...
    def add_lines(
        self,
        header: SessionHeader,
        lines: Iterable[SessionLine],
    ) -> None: ...
    def end_session(self, session_id: str, ended_at: str) -> None: ...
    def delete_session(self, session_id: str) -> None: ...
    def discard_session_lines(self, session_id: str) -> None: ...
    def sweep(self, now: datetime) -> None: ...
    def set_retention(self, rules: Retention, now: datetime) -> None: ...
    def close(self) -> None: ...
    def index_search_chunk(self) -> bool: ...


class SessionRecorder:
    """The store, built and used on its own thread (`history-store`);
    every method here only enqueues, except the waits named as such."""

    def __init__(
        self,
        write: Callable[[SessionHeader, list[SessionLine]], None],
        *,
        enabled: bool = HISTORY_ENABLED_DEFAULT,
        store_factory: Callable[[], _Store] | None = None,
        clock: Callable[[], datetime] | None = None,
        batch_clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.enabled = enabled
        self._write = write
        self._store_factory = store_factory
        self._clock = clock
        self._batch_clock = batch_clock
        # This queue is unbounded by design: dropping a finished caption would
        # break History's durability promise.  SimpleQueue has the same FIFO
        # and blocking operations we use without Queue's unused task-counting
        # condition lock on every caption arriving on the interface thread.
        self._queue: queue.SimpleQueue[_Op] = queue.SimpleQueue()
        self._thread = threading.Thread(
            target=self._run, name="history-store", daemon=True
        )
        self._thread.start()

    def finished(self, header: SessionHeader, line: SessionLine) -> None:
        """One finished line of a session, written soon on the worker."""
        self.write(header, [line])

    def finished_caption(
        self,
        header: SessionHeader,
        number: int,
        at: datetime,
        update: CaptionUpdate,
    ) -> None:
        """Queue an immutable caption snapshot; join it on the worker."""
        if self.enabled:
            clauses = tuple(
                (clause.original, next(iter(clause.translations.values()), ""))
                for clause in update.clauses
            )
            self._queue.put_nowait(_Finished(header, number, at, clauses))

    def write(
        self,
        header: SessionHeader,
        lines: list[SessionLine],
    ) -> None:
        """A session's lines, queued for the storage worker."""
        if self.enabled:
            self._queue.put_nowait(_Write(header, lines))

    def header(self, header: SessionHeader) -> None:
        """Persist a header without text."""
        if self.enabled:
            self._queue.put_nowait(_Write(header, []))

    def end(self, session_id: str, ended_at: str) -> None:
        """A session's end time."""
        if self.enabled:
            self._queue.put_nowait(_End(session_id, ended_at))

    def delete(self, session_id: str) -> None:
        """Delete one session on the storage thread."""
        if self.enabled:
            self._queue.put_nowait(_Delete(session_id))

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until what was enqueued before is on disk."""
        done = threading.Event()
        self._queue.put(_Flush(done))
        return done.wait(timeout)

    def maintain(self) -> None:
        """Run due maintenance on the worker (the app's hourly tick calls this)."""
        done = threading.Event()
        self._queue.put(_Maintain(done))
        done.wait(5)

    def set_retention(self, rules: Retention) -> None:
        """Apply a learner's changed retention choice on the storage thread."""
        done = threading.Event()
        self._queue.put(_RetentionChange(rules, done))
        done.wait(5)

    def close(self) -> None:
        self._queue.put(None)
        self._thread.join()

    def _sweep_if_due(
        self, store: _Store | None, last: datetime | None, added: set[str]
    ) -> datetime | None:
        if store is None or self._clock is None or last is None:
            return last
        now = self._clock()
        if now - last < SWEEP_INTERVAL:
            return last
        store.sweep(now)
        added.clear()  # a swept session's header goes again with its next line
        return now

    def _run(self) -> None:
        store = self._store_factory() if self._store_factory is not None else None
        added: set[str] = set()
        last_sweep = self._clock() if self._clock is not None else None
        taken: deque[_Op] = deque()  # taken while batching, not yet done
        backlog = store is not None  # lines may wait to be indexed for search
        while True:
            if taken:
                item = taken.popleft()
            else:
                try:
                    item = self._queue.get(
                        timeout=SEARCH_INDEX_IDLE_SECONDS
                        if backlog
                        else MAINTENANCE_POLL_SECONDS
                    )
                except queue.Empty:
                    last_sweep = self._sweep_if_due(store, last_sweep, added)
                    if store is not None:
                        backlog = store.index_search_chunk()
                    continue
            if item is None:
                break
            if isinstance(item, _Finished):
                item = _stored(item)
            if isinstance(item, _Write):
                lines = list(item.lines)
                batch_deadline = self._batch_clock() + WRITE_BATCH_WAIT_SECONDS
                while len(lines) < WRITE_BATCH_LINES:
                    remaining = batch_deadline - self._batch_clock()
                    if remaining <= 0:
                        break
                    try:
                        following = self._queue.get(timeout=remaining)
                    except queue.Empty:
                        break
                    if isinstance(following, _Finished):
                        following = _stored(following)
                    if (
                        isinstance(following, _Write)
                        and following.header == item.header
                    ):
                        lines.extend(following.lines)
                    else:
                        taken.append(following)
                        break
                if store is None:
                    self._write(item.header, lines)
                else:
                    if item.header.id not in added:
                        store.add_session(item.header)
                        added.add(item.header.id)
                    if lines:
                        store.add_lines(item.header, lines)
                        backlog = True
            elif isinstance(item, _End):
                if store is not None:
                    store.end_session(item.session_id, item.ended_at)
            elif isinstance(item, _Delete):
                if store is not None:
                    store.discard_session_lines(item.session_id)
            elif isinstance(item, _RetentionChange):
                if store is not None and self._clock is not None:
                    store.set_retention(item.rules, self._clock())
                    added.clear()
                item.done.set()
            elif isinstance(item, _Maintain):
                last_sweep = self._sweep_if_due(store, last_sweep, added)
                item.done.set()
            else:
                item.done.set()
            last_sweep = self._sweep_if_due(store, last_sweep, added)
        if store is not None:
            store.close()


def sqlite_recorder(
    store_factory: Callable[[], _Store],
    *,
    now: Callable[[], datetime],
    enabled: bool,
) -> SessionRecorder:
    """Build the injected history store on the worker; off builds nothing."""
    if not enabled:
        return SessionRecorder(lambda _header, _lines: None, enabled=False)
    return SessionRecorder(
        lambda _header, _lines: None,
        enabled=True,
        store_factory=store_factory,
        clock=now,
    )


@dataclass(frozen=True, slots=True)
class _Line:
    """A finished line held in memory, not yet any session's."""

    at_s: float
    at: str
    original: str
    translation: str
    category: AppCategory
    source: str
    languages: str


class CaptionArchiveSubscription:
    """Finished captions into ordinary per-source sessions."""

    def __init__(
        self,
        recorder: SessionRecorder,
        now: Callable[[], datetime],
        rules: Retention,
    ) -> None:
        self.recorder = recorder
        self._now = now
        self._rules = rules
        self.describe: Callable[[str], SourceFacts] = lambda _source_id: SourceFacts(
            AppFacts(AppCategory.OTHER)
        )
        self._sessions: dict[str, SessionHeader] = {}
        self._written: dict[str, int] = {}
        self._never_kept = False
        self._lines: dict[str, LineRef] = {}

    def line_for(self, caption_key: object) -> LineRef | None:
        """The archive identity assigned when this caption finished."""
        return self._lines.get(str(caption_key))

    def __call__(self, update: CaptionUpdate) -> None:
        if self._rules.keep_for is KeepFor.NEVER:
            return
        source_id = str(update.source_id)
        facts = self.describe(source_id)
        if self._rules.never_from(facts.app.names):
            self._never_kept = True
            return
        now = self._now()
        source = facts.app.names[0] if facts.app.names else source_id
        header = self._sessions.get(source_id)
        if header is None:
            category = AppCategory.MICROPHONE if facts.mine else facts.app.category
            header = SessionHeader(
                str(uuid.uuid4()),
                now.isoformat(),
                None,
                category.value,
                source,
                ",".join(str(language) for language in update.languages_heard),
                "",
                "",
                False,
            )
            self._sessions[source_id] = header
            self._written[source_id] = 0
        self._written[source_id] += 1
        number = self._written[source_id]
        reference = LineRef(header.id, number)
        for caption_id in (
            update.caption_id,
            update.continues,
            update.display_member,
            *update.replaces,
        ):
            if caption_id is not None:
                self._lines[str(caption_id)] = reference
        self.recorder.finished_caption(header, number, now, update)

    def tick(self) -> None:
        """History writes on its worker; there is no interface-thread due work."""

    def set_retention(self, rules: Retention) -> None:
        self._rules = rules
        self.recorder.set_retention(rules)

    def close(self) -> None:
        ended_at = self._now().isoformat()
        for header in self._sessions.values():
            self.recorder.end(header.id, ended_at)
        self.recorder.close()

    def finish_session(self) -> FinishedHistorySession:
        """Finish History's open sessions for the listening end's card.

        Every source's session ends here (the next caption starts a new
        one). The returned ids are deliberately local: they are the only
        identifiers the card may later ask the worker to discard.
        """
        ended_at = self._now().isoformat()
        ids = tuple(header.id for header in self._sessions.values())
        for session_id in ids:
            self.recorder.end(session_id, ended_at)
        games = tuple(
            (header.id, header.source_id)
            for header in self._sessions.values()
            if header.app_category == AppCategory.GAME.value
        )
        result = FinishedHistorySession(
            ids, sum(self._written.values()), self._never_kept, games
        )
        self._sessions.clear()
        self._written.clear()
        self._never_kept = False
        return result

    def delete_session(self, session_id: str) -> None:
        """Queue an end card's final Don't keep choice."""
        self.recorder.delete(session_id)


def _app_category(category: SourceCategory) -> AppCategory:
    if category is SourceCategory.MIC:
        return AppCategory.MICROPHONE
    if category is SourceCategory.CALL:
        # The capture layer's legacy category is not a History distinction.
        return AppCategory.OTHER
    return AppCategory(category.value)


def _app_facts(
    app: PlayingApp, titles: Callable[[int], tuple[str, ...] | None]
) -> AppFacts:
    category = _app_category(app.category)
    names = tuple(n for n in (app.name, app.known_name, app.own_name) if n)
    shown = titles(app.process_id) if category is AppCategory.BROWSER else ()
    return AppFacts(category, names, shown)


def source_facts(
    source_id: str,
    *,
    app_of: Callable[[str], tuple[int, str] | None],
    category_of: Callable[[SourceId], SourceCategory],
    playing: Callable[[], Sequence[PlayingApp]],
    titles: Callable[[int], tuple[str, ...] | None],
) -> SourceFacts:
    """What a captioned source is, from what `main` knows: `app_of`, the
    process id and name of the app captured as a source id; `category_of`,
    a source's category; `playing`, the apps with sound found last;
    `titles`, an app's window titles by process id (None where they can't
    be read). Names and titles stay in memory and are not written as metadata."""
    if source_id in (MIC, DICTATION):
        return SourceFacts(AppFacts(AppCategory.MICROPHONE, (source_id,)), mine=True)
    category = _app_category(category_of(SourceId(source_id)))
    found = app_of(source_id)
    if found is not None:
        process_id, name = found
        app = next((a for a in playing() if a.process_id == process_id), None)
        if app is not None:
            return SourceFacts(_app_facts(app, titles))
        shown = titles(process_id) if category is AppCategory.BROWSER else ()
        return SourceFacts(AppFacts(category, (name,), shown))
    if category is AppCategory.SYSTEM:
        heard_now = tuple(_app_facts(a, titles) for a in playing() if a.playing)
        return SourceFacts(AppFacts(category, (source_id,)), playing=heard_now)
    unknown = None if category is AppCategory.BROWSER else ()
    return SourceFacts(AppFacts(category, (source_id,), unknown))


def caption_archive(
    store_factory: Callable[[], _Store],
    *,
    rules: Retention,
    now: Callable[[], datetime],
    enabled: bool,
) -> CaptionArchiveSubscription | None:
    """Compose the hidden feature; off means no worker, file, or subscription."""

    if not enabled:
        return None
    recorder = sqlite_recorder(store_factory, now=now, enabled=True)
    return CaptionArchiveSubscription(recorder, now, rules)
