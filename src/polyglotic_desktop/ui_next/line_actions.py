"""The one vocabulary of actions that can be performed on a caption line.

Surfaces choose which entries they have room for, but do not rename or
re-declare them.  Keeping the command description separate from widgets also
lets keyboard and context-menu affordances expose exactly the same state.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import StrEnum

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QMenu, QToolButton, QWidget

from polyglotic_desktop.core.shared.tunables import tunable
from polyglotic_desktop.ports.speaker import Speaker, Voice
from polyglotic_desktop.ui_next.glyphs import Glyph, icon

LINE_ACTION_ICON_PX = tunable(
    "line_action_icon_px",
    16,
    "px",
    (12, 32),
    source="933 actions-1: readable beside a sentence without increasing its row",
)


def _tr(text: str) -> str:
    return QApplication.translate("LineActions", text)


class LineActionKey(StrEnum):
    SAVE = "save"
    LISTEN = "listen"
    COPY = "copy"
    EDIT = "edit"
    SHOW_IN_TRANSCRIPT = "show_in_transcript"


@dataclass(frozen=True, slots=True)
class LineAction:
    """A command's stable identity, presentation and current availability."""

    key: LineActionKey
    icon: Glyph
    name: str
    shortcut: QKeySequence
    enabled: bool = True
    reason: str = ""
    checked: bool = False

    @property
    def tooltip(self) -> str:
        """The name and the key bound to it (0.2.0 rows 2 and 40), then why
        it is unavailable when it is."""
        key = self.shortcut.toString(QKeySequence.SequenceFormat.NativeText)
        named = (
            _tr("{name} ({key})").format(name=self.name, key=key) if key else self.name
        )
        return named if self.enabled or not self.reason else f"{named} — {self.reason}"

    def unavailable(self, reason: str) -> "LineAction":
        return replace(self, enabled=False, reason=reason)


def actions(
    *,
    saved: bool = False,
    has_line: bool = True,
    session_was_kept: bool = True,
    from_current_session: bool = True,
) -> tuple[LineAction, ...]:
    """Return the declared action set with state for one occurrence."""
    result = (
        LineAction(
            LineActionKey.SAVE,
            Glyph.SAVE_FILLED if saved else Glyph.SAVE,
            _tr("Unsave caption") if saved else _tr("Save caption"),
            QKeySequence("S"),
            checked=saved,
        ),
        LineAction(
            LineActionKey.LISTEN, Glyph.SPEAKER, _tr("Listen"), QKeySequence("L")
        ),
        LineAction(
            LineActionKey.COPY,
            Glyph.COPY,
            _tr("Copy"),
            QKeySequence(QKeySequence.StandardKey.Copy),
        ),
        LineAction(LineActionKey.EDIT, Glyph.MORE, _tr("Edit"), QKeySequence("E")),
        LineAction(
            LineActionKey.SHOW_IN_TRANSCRIPT,
            Glyph.TRANSCRIPTS,
            _tr("Show in transcript"),
            QKeySequence("T"),
        ),
    )
    if has_line:
        return result
    reason = (
        _tr("This session wasn't kept")
        if not session_was_kept
        else (
            _tr("This caption isn't in the current listening session")
            if from_current_session
            else _tr("Saved before transcripts were kept")
        )
    )
    return tuple(
        a.unavailable(reason) if a.key is LineActionKey.SHOW_IN_TRANSCRIPT else a
        for a in result
    )


def edited_mark() -> str:
    """The shared short state label for a corrected line."""
    return _tr("Edited")


def listen_action(playing: bool) -> LineAction:
    """The shared Listen command in its idle or currently-playing state."""
    action = by_key(actions(), LineActionKey.LISTEN)
    return replace(
        action,
        icon=Glyph.SPEAKING if playing else Glyph.SPEAKER,
        name=_tr("Stop") if playing else action.name,
    )


def tool_button(
    action: LineAction,
    parent: QWidget,
    invoke: Callable[[], None],
    *,
    object_prefix: str = "line_actions",
) -> QToolButton:
    """Build a surface's icon control from a declared action."""
    button = QToolButton(parent)
    button.setObjectName(f"{object_prefix}.{action.key.value}")
    colour = button.palette().color(button.foregroundRole()).name()
    button.setIcon(icon(action.icon, colour, LINE_ACTION_ICON_PX.value))
    button.setToolTip(action.tooltip)
    button.setAccessibleName(action.name)
    button.setEnabled(action.enabled)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(invoke)
    return button


def add_to_menu(
    menu: QMenu, action: LineAction, invoke: Callable[[], object]
) -> QAction:
    """Build a context-menu action from the same declaration."""
    item = menu.addAction(action.name, invoke)
    item.setEnabled(action.enabled)
    item.setToolTip(action.tooltip)
    item.setShortcut(action.shortcut)
    return item


def by_key(items: Iterable[LineAction], key: LineActionKey) -> LineAction:
    return next(item for item in items if item.key is key)


class SelectedLine:
    """Selected occurrence shared by pointer controls and keyboard actions."""

    def __init__(self) -> None:
        self.key: int | None = None

    def select(self, key: int | None) -> None:
        self.key = key

    def invoke(
        self, key: LineActionKey, handlers: dict[LineActionKey, Callable[[int], None]]
    ) -> bool:
        if self.key is None or key not in handlers:
            return False
        handlers[key](self.key)
        return True


class UndoUnsave:
    """One-level undo for an unsave; persistence is supplied by the caller."""

    def __init__(self) -> None:
        self._restore: Callable[[], None] | None = None

    def offer(self, restore: Callable[[], None]) -> None:
        self._restore = restore

    @property
    def available(self) -> bool:
        return self._restore is not None

    def undo(self) -> bool:
        restore, self._restore = self._restore, None
        if restore is None:
            return False
        restore()
        return True

    def clear(self) -> None:
        """Expire an offered undo when its surface is no longer available."""
        self._restore = None


class LineSpeaker(QObject):
    """Immediate line listening through the product's Speaker port."""

    changed = Signal()

    def __init__(
        self, speaker: Speaker, voice_for: Callable[[str], Voice | None]
    ) -> None:
        super().__init__()
        self.speaker = speaker
        self.voice_for = voice_for
        self.clip_first: (
            Callable[[str, str, str, Callable[[bool], None]], bool] | None
        ) = None
        """Plays a saved line's own recorded clip (its sentence id, the text,
        the language), True if it has one (`main`, 1128)."""

        self._playing: tuple[str, str, str | None] | None = None
        self._generation = 0

    def playing(self, text: str, language: str, sentence_id: str | None = None) -> bool:
        return self._playing == (text, language, sentence_id)

    def stop(self) -> None:
        self._generation += 1
        was_playing = self._playing is not None
        self._playing = None
        self.speaker.stop()
        if was_playing:
            self.changed.emit()

    def _ended(self, generation: int, _heard: bool) -> None:
        if generation != self._generation:
            return
        self._playing = None
        self.changed.emit()

    def listen(self, text: str, language: str, sentence_id: str | None = None) -> bool:
        """Listen: a saved line's own clip if it has one (`sentence_id`),
        else the PC's voice."""
        wanted = (text, language, sentence_id)
        if self._playing == wanted:
            self.stop()
            return False
        self.stop()
        self._generation += 1
        generation = self._generation
        ended = lambda heard: self._ended(generation, heard)
        if (
            sentence_id is not None
            and self.clip_first is not None
            and self.clip_first(sentence_id, text, language, ended)
        ):
            self._playing = wanted
            self.changed.emit()
            return True
        voice = self.voice_for(language)
        if voice is None or not text:
            return False
        self._playing = wanted
        self.changed.emit()
        self.speaker.say(text, voice, 1.0, lambda _at, _for: None, ended)
        return True
