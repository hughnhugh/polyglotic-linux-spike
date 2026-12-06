"""Caption updates onto the Qt thread and into one session record."""

import logging
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import replace

from PySide6.QtCore import QObject, Qt, Signal, Slot

from polyglotic_desktop.core.listening.captions import (
    CaptionKind,
    CaptionUpdate,
    Clause,
)
from polyglotic_desktop.core.listening.continuations import CaptionGroups
from polyglotic_desktop.core.listening.delays import (
    CAPTION_LOG,
    delay,
    line,
    milliseconds,
)
from polyglotic_desktop.core.listening.history import CaptionHistory
from polyglotic_desktop.core.listening.recheck import RecheckResult
from polyglotic_desktop.core.listening.timing import CaptionId
from polyglotic_desktop.core.shared import WordInLine
from polyglotic_desktop.perf import trace
from polyglotic_desktop.ui.learning import LearningTools

caption_log = logging.getLogger(CAPTION_LOG)

UNCOUNTED_MOST = 1000


class CaptionSessionRecord:
    """The captions and learning effects owned by one listening session.

    History is the single caption truth. Finished captions count only in their
    learned language because dictionaries recognise other languages too; joins
    and withdrawals undo effects, while ``your_sources`` identifies mic/by-you.
    At most :data:`UNCOUNTED_MOST` updates wait (minutes from two sources), with
    oldest dropped to bound a failed read. A ready drain detaches its batch first,
    so updates from exposure callbacks belong to the next batch.
    """

    def __init__(self, history: CaptionHistory, tools: LearningTools | None) -> None:
        self.history, self.tools = history, tools
        self.pending: deque[tuple[CaptionUpdate, bool]] = deque(maxlen=UNCOUNTED_MOST)
        self._draining = False

    def apply(self, update: CaptionUpdate) -> bool:
        version = self.history.version
        caption = self.history.apply(update)
        if update.times is not None:
            trace.tracer().mark(update.times.seq, "applied")
        tools = self.tools
        if tools is not None:
            if tools.ready and not self._draining:
                self._count(update, caption is not None, tools)
            else:
                self.pending.append((update, caption is not None))
        return self.history.version != version

    def count_waiting(self) -> None:
        tools = self.tools
        if tools is None:
            return
        waiting, self.pending = self.pending, deque(maxlen=UNCOUNTED_MOST)
        self._draining = True
        try:
            for update, applied in waiting:
                self._count(update, applied, tools)
        finally:
            self._draining = False

    def _count(
        self, update: CaptionUpdate, applied: bool, tools: LearningTools
    ) -> None:
        every = tools.every
        if update.kind is CaptionKind.WITHDRAWN:
            for each in every:
                each.vocabulary.caption_withdrawn(update.caption_id)
            return
        if update.kind is not CaptionKind.FINISHED or not applied:
            return
        for replaced in update.replaces:
            if replaced != update.caption_id:
                for each in every:
                    each.vocabulary.caption_withdrawn(replaced)
        ours = tools.of(update.language)
        heard = ours.learns(update.language)
        for each in every:
            if each is not ours or not heard:
                each.vocabulary.caption_withdrawn(update.caption_id)
        if not heard:
            return
        words, forms = _words_said(ours, update.clauses)
        by_you = self.history.is_yours(update.source_id)
        ours.vocabulary.caption_finished(
            update.caption_id, words, by_you, update.source_id, forms
        )


class CaptionFeed(QObject):
    refresh_requested = Signal(str)  # the later audio needs its own answer again
    received = Signal(object)  # one server update, with its own speech ID
    dropped = Signal(str)  # a finished response will not come
    changed = Signal()  # the history changed
    captioned = Signal(str)  # a source's caption finished or was withdrawn
    applied = Signal(object)
    """Each caption update once applied (a CaptionUpdate): for other views
    keeping captions of their own (the new interface's caption windows)."""
    checked = Signal(str, object)
    """A line's best-model version the learner chose (caption id,
    RecheckResult), once in the history."""
    dictionary_ready = Signal()
    """The dictionary's word-split data is read and the captions that
    arrived before it are counted: marks drawn again. On the Qt thread."""
    _received = Signal(object)  # a CaptionUpdate, from any thread
    _dropped = Signal(str)  # a caption id whose finished caption won't come

    def __init__(
        self,
        history: CaptionHistory,
        tools: LearningTools | None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.record = CaptionSessionRecord(history, tools)
        self.history = self.record.history
        self.groups = CaptionGroups(history, self.refresh_requested.emit)
        self.tools = tools
        self._received.connect(self._apply, Qt.ConnectionType.QueuedConnection)
        self._dropped.connect(self._end, Qt.ConnectionType.QueuedConnection)
        if tools is not None:
            tools.dictionary_ready.connect(
                self._count_waiting, Qt.ConnectionType.QueuedConnection
            )

    def worker_ingress(self, update: CaptionUpdate) -> None:
        """Enter one listening-worker update through the queued receiver."""
        self._received.emit(update)

    receive = worker_ingress  # compatibility for existing feed callers

    def apply(self, update: CaptionUpdate) -> None:
        """A caption update, on the Qt thread: applied now."""
        self._apply(update)

    def end(self, caption_id: CaptionId) -> None:
        """A caption's finished caption won't come - it failed on the server,
        was given up or was never sent - from any thread: on the Qt thread,
        if it's shown live it ends with what it shows, as if finished so
        (`CaptionHistory.ended`; polyglotic-hq 557, 529's B3), everywhere
        updates go. It stayed provisional for good."""
        self._dropped.emit(caption_id)

    @Slot(str)
    def _end(self, caption_id: str) -> None:
        ending = self.history.ended(CaptionId(caption_id))
        if ending is not None:
            self._apply(ending)
        self.dropped.emit(caption_id)

    def use_checked(self, caption_id: CaptionId, result: RecheckResult) -> None:
        """The best model's version of a finished line, which the learner
        said is right ("Looks wrong?"): in the history in the line's place,
        its words counted for Learning instead of the first version's."""
        if not result.clauses:
            return
        first = self.groups.separate_for_check(caption_id)
        if first is not None:
            self._show(first)
            checked = replace(
                first,
                caption_id=caption_id,
                clauses=result.clauses,
                language=result.language or first.language,
                languages_heard=result.languages_heard or first.languages_heard,
            )
            if caption_id == first.caption_id:
                self.applied.emit(checked)  # the cards also need the independent answer
            else:
                self._show(checked)
        caption = self.history.use_checked(
            caption_id, result.clauses, result.language, result.languages_heard
        )
        if caption is None:
            return
        tools = self.tools
        if tools is not None:
            ours = tools.of(caption.language)
            for other in tools.every:  # in another language now: what it counted goes
                if other is not ours or not ours.learns(caption.language):
                    other.vocabulary.caption_withdrawn(caption_id)
            if ours.learns(caption.language):
                words, forms = _words_said(ours, caption.clauses)
                ours.vocabulary.caption_finished(
                    caption_id, words, caption.by_you, caption.source_id, forms
                )
        self.changed.emit()
        self.checked.emit(caption_id, result)

    @Slot(object)
    def _apply(self, update: CaptionUpdate) -> None:
        seq = None if update.times is None else update.times.seq
        traced = trace.tracer()
        traced.mark(seq, "handed")  # the interface thread has it (perf.trace)
        self.received.emit(update)
        self.show_answer(update)
        self._log_shown(update)
        if update.kind is not CaptionKind.LIVE:
            self.captioned.emit(update.source_id)

    def show_answer(self, update: CaptionUpdate) -> None:
        """Show this answer on the Qt thread, including a standalone audio refresh."""
        for shown in self.groups.project(update):
            self._show(shown)

    def _show(self, update: CaptionUpdate) -> None:
        changed = self.record.apply(update)
        if changed:
            self.changed.emit()
        self.applied.emit(update)

    def _log_shown(self, update: CaptionUpdate) -> None:
        """The caption log's line for an update the windows now show (they
        draw it as this returns): how long since its speech started and
        ended, and how long it took here, on the interface's thread."""
        times = update.times
        found = delay(update, time.perf_counter())
        if times is None or found is None:
            return
        caption_log.info(
            line(
                "shown",
                update.caption_id,
                kind=update.kind.value,
                since_start_ms=milliseconds(found.from_start),
                since_end_ms=milliseconds(found.from_end),
                interface_ms=milliseconds(found.from_end)
                - milliseconds(times.received - times.speech_end),
            )
        )

    @Slot()
    def _count_waiting(self) -> None:
        if self.tools is None:
            return
        self.record.count_waiting()
        self.dictionary_ready.emit()

    @property
    def _uncounted(self) -> deque[tuple[CaptionUpdate, bool]]:
        """Compatibility view for the existing bounded-queue assertion."""
        return self.record.pending


def _said(clause: Clause) -> list[tuple[int, int, str]]:
    """What the clause's translations say for its linked words: each
    linked word's span and the words it is linked to."""
    found: list[tuple[int, int, str]] = []
    for target, links in clause.links.items():
        meant = clause.translations.get(target)
        if meant:
            for link in links:
                start, end = link.translation
                found.append((*link.original, meant[start:end]))
    return found


def _words_said(
    tools: LearningTools, clauses: Sequence[Clause]
) -> tuple[list[WordInLine], list[str]]:
    """A caption's dictionary words, clause by clause, and each as it was
    said (our curriculum's look-alikes, polyglotic-hq 491). A word its
    translation writes by its sound is a name (496)."""
    words: list[WordInLine] = []
    forms: list[str] = []
    for clause in clauses:
        found = tools.words_in(clause.original, said=_said(clause))
        words += found
        forms += [clause.original[w.start : w.end] for w in found]
    return words, forms
