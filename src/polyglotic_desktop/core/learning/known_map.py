"""A learner's words as they were a week ago (polyglotic-hq 489, decision
0226): what `Vocabulary.chances_as_of` needs to rebuild them. Learning's
known map, which drew them, went in 1872 (DECISIONS #301, signed
2026-12-03); these rules stay for the vocabulary.

- **This week** (`then`): each word as it was a week ago, rebuilt from what
  the learning file keeps - the histories of statuses and of the known
  line (polyglotic-hq 477), the daily counts of the last 8 weeks and when
  each lookup and save was made:
  - a word's status then is its last change up to then; a word changed
    only since had none of its own (only the line's);
  - the line then is its last move up to then; none if it has only moved
    since (the starting line);
  - the days it was heard on then are today's less the days since then
    that have a daily count, `at`'s own day included (UTC days, and the
    whole of `at`'s: near enough);
  - a lookup or a save made since didn't happen yet; one made before is
    taken as it is now.

Plain rules, no storage: `Vocabulary.chances_as_of` gathers what they
need.
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime

from polyglotic_desktop.core.learning.known_chance import (
    NO_EVIDENCE,
    Evidence,
)
from polyglotic_desktop.core.learning.levels import KnownLine
from polyglotic_desktop.core.learning.statuses import StatusRecord, StatusSource
from polyglotic_desktop.core.shared import EntryId, WordStatus
from polyglotic_desktop.ports.learning import StoredLineChange, StoredStatusChange

_SOURCES = {
    "learner": StatusSource.LEARNER,
    "server": StatusSource.LEARNER,  # the learner's, set on another PC
    "imported": StatusSource.IMPORTED,
    "estimated": StatusSource.ESTIMATED,
}


def statuses_then(
    now: Mapping[EntryId, StatusRecord],
    changes: Sequence[StoredStatusChange],
    at: datetime,
) -> Callable[[EntryId], StatusRecord | None]:
    """Each word's own status at `at`, from its status now and the history
    of changes (in order)."""
    then: dict[EntryId, StatusRecord | None] = {}
    for change in changes:
        entry_id = EntryId(change.entry_id)
        if change.at <= at:
            try:
                status = WordStatus(change.after)
            except ValueError:
                continue
            source = _SOURCES.get(change.source, StatusSource.LEARNER)
            then[entry_id] = StatusRecord(status, source, change.at)
        else:
            then.setdefault(entry_id, None)  # changed only since: none then

    def own(entry_id: EntryId) -> StatusRecord | None:
        if entry_id in then:
            return then[entry_id]
        return now.get(entry_id)

    return own


def line_then(
    now: KnownLine | None, changes: Sequence[StoredLineChange], at: datetime
) -> KnownLine | None:
    """The learner's line at `at`, from the line now and its moves."""
    before = [c for c in changes if c.at <= at]
    if before:
        last = before[-1]
        if last.scheme is None or last.midpoint is None:
            return None
        return KnownLine.stored(last.scheme, last.midpoint)
    return None if changes else now


def evidence_then(
    now: Callable[[EntryId], Evidence],
    heard_since: Mapping[EntryId, int],
    at: datetime,
    day: date,
) -> Callable[[EntryId], Evidence]:
    """What the learner had done with each word by `at` (the learner's
    `day`): `heard_since` is the days each was heard on since."""

    def then(entry_id: EntryId) -> Evidence:
        found = now(entry_id)
        if found is NO_EVIDENCE:
            return found
        days = max(0, found.days_heard - heard_since.get(entry_id, 0))
        last = found.last_heard
        if days == 0:
            last = None
        elif last is not None and last > day:
            last = day  # heard since too: on that day or before
        lookups = found.lookups
        if lookups is not None and (lookups.last is None or lookups.last > at):
            lookups = None
        saved = found.saved and (found.saved_at is None or found.saved_at <= at)
        return Evidence(days, last, lookups, saved, found.saved_at if saved else None)

    return then
