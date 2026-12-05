"""Selection and delayed viewport work for the Saved sentences list."""

from collections.abc import Sequence
from weakref import ref

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QScrollArea, QWidget
from shiboken6 import isValid

from polyglotic_desktop.core.learning.sentences import SavedSentence, SentenceId
from polyglotic_desktop.ui_next.list_keys import ListSelection, capture_selection


class SavedSentenceView:
    """Own list selection state and guard work queued for its current rows.

    Rows are replaced whenever search, sorting, or saving refreshes the card.
    A generation makes delayed scrolling a request for one particular view,
    rather than for whichever row happens to replace it before Qt dispatches.
    """

    def __init__(self) -> None:
        self.selection = ListSelection()
        self.pending_ids: list[SentenceId] | None = None
        self.pending_focus = False
        self._generation = 0

    def selected(self, rows: Sequence[object]) -> list[SavedSentence]:
        """Return selected sentences in display order."""
        selected: list[SavedSentence] = []
        for index in self.selection.ordered():
            if index < len(rows):
                sentence = getattr(rows[index], "sentence", None)
                if isinstance(sentence, SavedSentence):
                    selected.append(sentence)
        return selected

    def request(self, ids: list[SentenceId], focus: bool) -> None:
        """Select these identities on the next list construction."""
        self.cancel_queued_reveal()
        self.pending_ids = ids
        self.pending_focus = focus

    def snapshot(self, rows: Sequence[QWidget]):
        """Capture selection across a row replacement and consume a request."""
        self.cancel_queued_reveal()
        snap = capture_selection(
            rows,
            self.selection,
            lambda row: getattr(row, "sentence_id", ""),
            self.pending_ids,
            self.pending_focus,
        )
        self.pending_ids = None
        self.pending_focus = False
        return snap

    def cancel_queued_reveal(self) -> None:
        """Make delayed work for the previous selection harmless."""
        self._generation += 1

    def reveal_after_layout(
        self, area: QScrollArea, row: QWidget, *, centre: bool = False
    ) -> None:
        """Reveal ``row`` once wrapping/layout has settled, if still current;
        `centre`: in the middle of the view if it fits (1744)."""
        self._generation += 1
        generation = self._generation
        area_ref, row_ref = ref(area), ref(row)

        def reveal() -> None:
            current_area, current_row = area_ref(), row_ref()
            if (
                generation != self._generation
                or current_area is None
                or current_row is None
                or not isValid(current_area)
                or not isValid(current_row)
            ):
                return
            inner = current_area.widget()
            room = current_area.viewport().height()
            if centre and inner is not None and current_row.height() < room:
                middle = current_row.mapTo(inner, current_row.rect().center()).y()
                current_area.verticalScrollBar().setValue(middle - room // 2)
                return
            current_area.ensureWidgetVisible(current_row, 16, 16)

        QTimer.singleShot(0, reveal)
